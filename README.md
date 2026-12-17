# OCI tenancy limits and usage report

Read-only Python script that discovers the tenancy's READY subscribed regions,
lists every service and limit exposed by OCI's Limits API, and requests current
usage at the tenancy/root-compartment level. It does not add compartment totals,
which could double count usage.

For step-by-step setup on Cloud Shell, macOS/Linux laptops, Windows PowerShell,
and OCI Linux VMs, see **[USAGE.md](USAGE.md)**. The guide includes authentication,
IAM policies, report interpretation, command options, and troubleshooting.

## Run in OCI Cloud Shell

Upload `oci-limits-cloud-shell.zip` to Cloud Shell using its file upload option,
then run:

```sh
unzip oci-limits-cloud-shell.zip
cd oci-limits-cloud-shell
bash run_cloud_shell.sh
```

The launcher uses the `DEFAULT` profile and Cloud Shell's existing delegation
token, with four concurrent usage reads. No API keys need to be copied. The OCI
Python SDK is normally preinstalled in Cloud Shell. If your selected Python
environment lacks it, run `python3 -m pip install --user oci` first.

Two CSV reports are written, with identical columns:

1. `reports/oci_limits.csv`: all limits and usage, including unknown usage.
2. `reports/oci_limits_over_60_percent.csv`: only limits where more than 60% of
   the service limit is currently used, sorted by highest utilization first.

`reports/oci_limits.json` contains both datasets (`limits` and
`over_threshold_limits`), collection errors, and the threshold. Download the
reports using Cloud Shell's file download option. CSVs are separate reports,
not workbook tabs. A report with no matching limits contains column headers.

Exactly 60% is excluded. Filtering uses original fractional usage and the limit
value before percentage rounding; a value just over 60% may display as `60.0`.
Unknown usage and zero/negative limit values are excluded from the second report.
Its percentage uses the service limit, not the effective compartment quota.
Any collection failures are recorded in the JSON and the script's exit status;
review those before interpreting an empty filtered report.

Optional examples (all other script options can be passed to the launcher):

```sh
bash run_cloud_shell.sh --threshold 75 --output-prefix ./reports/prod_limits
bash run_cloud_shell.sh --regions us-ashburn-1 --services compute
```

You can also upload just `oci_limits_report.py` and run directly:

```sh
python3 oci_limits_report.py --auth cloud-shell --profile DEFAULT --workers 4 \
    --output-prefix ./reports/oci_limits
```

Cloud Shell mode reads the config path from `--config-file`, then
`OCI_CLI_CONFIG_FILE` / `OCI_CONFIG_FILE`, otherwise `~/.oci/config`. It reads the
delegation token from `OCI_CLI_DELEGATION_TOKEN_FILE`, the profile's
`delegation_token_file`, or `/etc/oci/delegation_token`. It never writes the token
to reports. If the session expires, reopen Cloud Shell and rerun. Your user still
needs the permissions below. The Cloud Shell network must reach OCI APIs in all
regions you select.

## Run on your computer

Requires Python 3.9+ and an OCI API-key profile in `~/.oci/config` (the same
configuration used by the OCI CLI). Use the tenancy's own credentials, or
credentials authorized for a target tenancy supplied with `--tenancy-id`.

```sh
cd oci-limits-report
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 oci_limits_report.py --output-prefix ./reports/oci_limits
```

Outputs the same two CSV reports and combined JSON described above. Existing files at
the chosen prefix are overwritten. Large tenancies can take several minutes or
longer: every reported limit requires a usage request. OCI's standard SDK retry
strategy handles transient errors and throttling.

Use `--workers 4` for up to four simultaneous usage reads (maximum eight).
The default is one. Each worker uses its own SDK client. Progress messages show
the current region/service and the number of rows collected.

Other examples:

```sh
# Named config profile
python3 oci_limits_report.py --profile PROD --output-prefix prod_limits

# Limit the scan to selected regions and/or services (OCI programmatic names)
python3 oci_limits_report.py --regions us-ashburn-1 us-phoenix-1 --services compute block-storage

# On an OCI compute instance with an authorized dynamic group
python3 oci_limits_report.py --auth instance-principal

# Optional subscription-specific scan; run separately for each subscription
python3 oci_limits_report.py --subscription-id ocid1.subscription.oc1..EXAMPLE
```

Without `--subscription-id`, the script uses the tenancy-default view returned by
OCI. For tenancies with multiple subscriptions, run separately for each relevant
subscription using distinct output prefixes; it does not discover or sum billing
subscriptions automatically. Some services aren't associated with a subscription.

## Permissions

An administrator can grant the following to the reporting group:

```text
Allow group LimitsAndUsageViewers to read resource-availability in tenancy
Allow group LimitsAndUsageViewers to inspect tenancies in tenancy
```

`read resource-availability` includes the inspect permission needed to enumerate
services and limits. `inspect tenancies` permits subscribed-region discovery.
Supplying `--regions` skips that discovery. For instance principals, use the
corresponding `Allow dynamic-group ...` policies.

## Report columns and interpretation

- `region`, `scope`, `availability_domain`: global, regional, or AD scope.
  Global limits are reported once, with the actual endpoint in `queried_region`.
  Home region is queried first during automatic discovery. With `--regions`, the
  specified order is used and the scan is restricted to those regions.
- `limit_value`, `used`, `available`: allowance, current consumption, and current
  availability. Usage is a current snapshot, not cumulative billing consumption
  or a historical peak. Units depend on the particular limit.
- `utilization_percent`: `100 * used / limit_value`; blank when usage is unknown
  or the limit is zero/negative. Zero and negative raw limit values are retained.
- `effective_quota_value`: OCI's effective quota value, when provided. Availability
  comes directly from OCI and may reflect quotas; it isn't calculated by subtraction.
- Fractional usage and availability take precedence over rounded integer fields.
- `usage_status`: `ok`, `usage_unavailable` (missing API fields),
  `usage_unavailable_404`, or `error`. Blank usage means unknown, never zero.
- `error_code`, `error_message`: returned failure details. OCI documents 404 when
  usage isn't supported; a 404 can also reflect inaccessible/missing data, so
  check the returned message and permissions if unexpected.
- `collected_at`: UTC timestamp for each row. This is a series of observations,
  not an atomic snapshot of the whole tenancy.

All rows returned by the Limits API are retained, including zero limits. Fixed
constraints or services not exposed by that API cannot be discovered by this
script. It doesn't estimate unsupported usage by counting resources.

The JSON also includes region/service collection errors and usage-status counts.
Exit codes: `0` = enumeration completed (some usage may still be unavailable),
`1` = fatal setup/output/discovery failure, `2` = partial collection, no rows,
or a usage request failed for a reason other than 404. Always review status counts.

## Verification

```sh
python3 -m unittest discover -s . -p 'test_*.py' -v
```

Tests simulate API responses; they do not access an OCI tenancy.

## Oracle references

- [Limits SDK API](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/limits/client/oci.limits.LimitsClient.html)
- [Usage and fractional values](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/limits/models/oci.limits.models.ResourceAvailability.html)
- [Service limits and IAM permissions](https://docs.oracle.com/en-us/iaas/Content/General/service-limits/overview.htm)
- [IAM tenancy permissions](https://docs.oracle.com/en-us/iaas/Content/Identity/policyreference/iampolicyreference.htm)
- [Delegation-token signing](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/signing.html)
- [Python SDK in Cloud Shell](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/pythonsdk.htm)
