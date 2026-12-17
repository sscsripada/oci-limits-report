#!/usr/bin/env python3
"""Read OCI Limits APIs and export tenancy-wide current limits/usage."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import sys
import threading

try:
    import oci
except ImportError:
    oci = None


FIELDS = [
    "tenancy_id", "subscription_id", "region", "queried_region", "service",
    "limit_name", "scope", "availability_domain", "limit_value", "used",
    "available", "utilization_percent", "effective_quota_value", "usage_status",
    "error_code", "error_message", "collected_at",
]


def all_items(operation, *args, **kwargs):
    return oci.pagination.list_call_get_all_results(operation, *args, **kwargs).data


def error_detail(exc):
    return {
        "http_status": getattr(exc, "status", None),
        "error_code": getattr(exc, "code", type(exc).__name__),
        "error_message": getattr(exc, "message", str(exc)),
    }


def preferred_value(obj, fractional, integer):
    value = getattr(obj, fractional, None)
    return value if value is not None else getattr(obj, integer, None)


def usage_row(client, tenancy, subscription, region, service, limit):
    row = dict.fromkeys(FIELDS)
    row.update(
        tenancy_id=tenancy, subscription_id=subscription,
        region="GLOBAL" if limit.scope_type == "GLOBAL" else region,
        queried_region=region, service=service, limit_name=limit.name,
        scope=limit.scope_type, availability_domain=limit.availability_domain,
        limit_value=limit.value,
        collected_at=datetime.now(timezone.utc).isoformat(),
    )
    kwargs = {"subscription_id": subscription} if subscription else {}
    if limit.scope_type == "AD":
        if not limit.availability_domain:
            row.update(usage_status="error", error_code="MissingAvailabilityDomain",
                       error_message="AD-scoped limit has no availability domain")
            return row
        kwargs["availability_domain"] = limit.availability_domain
    elif limit.scope_type not in ("REGION", "GLOBAL"):
        row.update(usage_status="error", error_code="UnknownScope",
                   error_message=f"Unknown scope: {limit.scope_type}")
        return row
    try:
        data = client.get_resource_availability(service, limit.name, tenancy, **kwargs).data
        used = preferred_value(data, "fractional_usage", "used")
        available = preferred_value(data, "fractional_availability", "available")
        row.update(used=used, available=available,
                   effective_quota_value=getattr(data, "effective_quota_value", None),
                   usage_status="ok" if used is not None and available is not None
                   else "usage_unavailable")
        if used is not None and limit.value is not None and limit.value > 0:
            row["utilization_percent"] = round(100 * used / limit.value, 2)
    except Exception as exc:
        detail = error_detail(exc)
        # OCI documents 404 for limits without usage support. Preserve the code
        # and message because 404 can also mean inaccessible/not found.
        row.update(usage_status="usage_unavailable_404"
                   if detail["http_status"] == 404 else "error",
                   error_code=detail["error_code"], error_message=detail["error_message"])
    return row


def service_usage_rows(config, options, client, tenancy, subscription, region,
                       service, limits, workers):
    if workers == 1:
        return [usage_row(client, tenancy, subscription, region, service, item)
                for item in limits]
    state = threading.local()

    def fetch(item):
        # SDK clients and their HTTP sessions are private to each worker.
        if not hasattr(state, "client"):
            state.client = oci.limits.LimitsClient(dict(config, region=region), **options)
        return usage_row(state.client, tenancy, subscription, region, service, item)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fetch, limits))


def collect(config, signer, tenancy, regions=None, services=None, subscription=None, workers=1):
    options = {"retry_strategy": oci.retry.DEFAULT_RETRY_STRATEGY,
               "timeout": (10, 60)}
    if signer is not None:
        options["signer"] = signer
    errors, rows, global_seen = [], [], set()
    if regions is None:
        identity = oci.identity.IdentityClient(config, **options)
        subscriptions = all_items(identity.list_region_subscriptions, tenancy)
        # Query home first so global limits normally come from the home region.
        regions = [r.region_name for r in sorted(
            subscriptions, key=lambda r: (not r.is_home_region, r.region_name))
            if r.status == "READY"]
        skipped = [r.region_name for r in subscriptions if r.status != "READY"]
        for region in skipped:
            errors.append({"operation": "region_discovery", "region": region,
                           "error_code": "RegionNotReady",
                           "error_message": "Subscribed region is not READY; skipped"})
    regions = list(dict.fromkeys(regions))
    if not regions:
        raise RuntimeError("No regions to scan")
    kwargs = {"subscription_id": subscription} if subscription else {}
    for region in regions:
        print(f"Scanning {region} ...", file=sys.stderr, flush=True)
        try:
            client = oci.limits.LimitsClient(dict(config, region=region), **options)
            service_names = [s.name for s in all_items(client.list_services, tenancy, **kwargs)]
        except Exception as exc:
            errors.append(dict(operation="list_services", region=region, **error_detail(exc)))
            continue
        if services:
            service_names = [s for s in service_names if s in services]
        service_names = sorted(set(service_names))
        for service_index, service in enumerate(service_names, 1):
            print(f"  {region}: service {service_index}/{len(service_names)}: {service}",
                  file=sys.stderr, flush=True)
            try:
                limits = all_items(client.list_limit_values, tenancy, service, **kwargs)
            except Exception as exc:
                errors.append(dict(operation="list_limit_values", region=region,
                                   service=service, **error_detail(exc)))
                continue
            limits = [item for item in limits if item.scope_type != "GLOBAL"
                      or (service, item.name) not in global_seen]
            for row in service_usage_rows(config, options, client, tenancy, subscription,
                                          region, service, limits, workers):
                rows.append(row)
                # Retry global usage from later regions if this endpoint failed.
                if row["scope"] == "GLOBAL" and row["usage_status"] == "ok":
                    global_seen.add((service, row["limit_name"]))
            print(f"    {len(limits)} limits checked; {len(rows)} rows collected so far",
                  file=sys.stderr, flush=True)
    # Keep the best response for global limits; keep errors in failed rows if
    # no endpoint succeeds. Regional/AD rows must never be merged.
    global_rows, result = {}, []
    for row in rows:
        if row["scope"] != "GLOBAL":
            result.append(row)
            continue
        key = (row["service"], row["limit_name"])
        old = global_rows.get(key)
        rank = {"ok": 3, "usage_unavailable": 2, "usage_unavailable_404": 1, "error": 0}
        if old is None or rank[row["usage_status"]] > rank[old["usage_status"]]:
            global_rows[key] = row
    result.extend(global_rows.values())
    result.sort(key=lambda r: (r["region"], r["service"], r["limit_name"],
                               r["availability_domain"] or ""))
    return result, errors, regions


def load_auth(args):
    if args.auth == "instance-principal":
        signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
        return {"region": signer.region, "tenancy": signer.tenancy_id}, signer
    config = oci.config.from_file(str(Path(args.config_file).expanduser()), args.profile)
    if args.auth == "cloud-shell":
        token_path = (os.environ.get("OCI_CLI_DELEGATION_TOKEN_FILE")
                      or config.get("delegation_token_file") or "/etc/oci/delegation_token")
        token_file = Path(token_path).expanduser()
        if not token_file.is_file():
            raise RuntimeError("Cloud Shell delegation token not found. Run this command in "
                               "OCI Cloud Shell, or use --auth api-key on your own computer.")
        token = token_file.read_text(encoding="utf-8").strip()
        if not token:
            raise RuntimeError("Cloud Shell delegation token is empty; reopen Cloud Shell.")
        signer = oci.auth.signers.InstancePrincipalsDelegationTokenSigner(delegation_token=token)
        config.setdefault("region", signer.region)
        config.setdefault("tenancy", signer.tenancy_id)
        return config, signer
    return config, None


def utilization_ratio(row):
    used, value = row.get("used"), row.get("limit_value")
    if used is None or value is None or value <= 0:
        return None
    # Compare original values, not the rounded percentage shown in the CSV.
    return Decimal(str(used)) * 100 / Decimal(str(value))


def write_reports(report, prefix, threshold=60):
    rows = report["limits"]
    selected = [row for row in rows if utilization_ratio(row) is not None
                and utilization_ratio(row) > Decimal(str(threshold))]
    selected.sort(key=utilization_ratio, reverse=True)
    prefix = Path(prefix).expanduser()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    threshold_label = format(threshold, "g").replace(".", "_")
    csv_path = Path(str(prefix) + ".csv")
    filtered_path = Path(str(prefix) + f"_over_{threshold_label}_percent.csv")
    json_path = Path(str(prefix) + ".json")
    for path, data in [(csv_path, rows), (filtered_path, selected)]:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(data)
    report.update(utilization_threshold_percent=threshold,
                  threshold_comparison="strictly_greater_than",
                  over_threshold_limits=selected)
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"All limits: {len(rows)} rows -> {csv_path}", file=sys.stderr)
    print(f"More than {threshold:g}% used: {len(selected)} rows -> {filtered_path}", file=sys.stderr)
    if not selected:
        print("No limits with known usage exceeded the threshold; filtered CSV contains headers only.",
              file=sys.stderr)
    print(f"JSON (both reports and collection status): {json_path}", file=sys.stderr)
    return csv_path, filtered_path, json_path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-file", default=os.environ.get("OCI_CLI_CONFIG_FILE")
                        or os.environ.get("OCI_CONFIG_FILE") or "~/.oci/config")
    parser.add_argument("--profile", default="DEFAULT")
    parser.add_argument("--auth", choices=["api-key", "instance-principal", "cloud-shell"],
                        default="api-key")
    parser.add_argument("--tenancy-id", help="Defaults to the authenticated tenancy")
    parser.add_argument("--regions", nargs="+", help="Override subscribed-region discovery")
    parser.add_argument("--services", nargs="+", help="Optional programmatic service names")
    parser.add_argument("--subscription-id", help="Optional OCI subscription OCID")
    parser.add_argument("--output-prefix", default="oci_limits")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=1,
                        metavar="1-8", help="Concurrent usage reads (default: 1)")
    parser.add_argument("--threshold", type=float, default=60,
                        help="Report limits with usage strictly above this percent (default: 60)")
    args = parser.parse_args(argv)
    if not math.isfinite(args.threshold) or not 0 <= args.threshold <= 100:
        parser.error("--threshold must be a finite number between 0 and 100")
    if oci is None:
        parser.error("OCI SDK is required: python3 -m pip install oci")
    try:
        config, signer = load_auth(args)
        tenancy = args.tenancy_id or config["tenancy"]
        rows, errors, regions = collect(config, signer, tenancy, args.regions,
                                       args.services, args.subscription_id, args.workers)
        counts = dict(Counter(row["usage_status"] for row in rows))
        # 404/unavailable usage is normal for some limits; other failures make
        # the collection incomplete and return a distinct process exit code.
        partial = bool(errors) or bool(counts.get("error")) or not rows
        report = {"tenancy_id": tenancy, "subscription_id": args.subscription_id,
                  "regions_requested": regions, "services_filter": args.services,
                  "generated_at": datetime.now(timezone.utc).isoformat(),
                  "collection_status": "partial" if partial else "complete",
                  "usage_status_counts": counts, "errors": errors, "limits": rows}
        write_reports(report, args.output_prefix, args.threshold)
        print(f"Usage status: {counts}; collection errors: {len(errors)}", file=sys.stderr)
        if partial:
            print("Collection incomplete: inspect JSON errors and CSV usage_status.", file=sys.stderr)
        return 2 if partial else 0
    except Exception as exc:
        print(f"Failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
