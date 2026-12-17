import csv
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import Mock, patch

import oci_limits_report as report


def limit(name="cores", scope="REGION", ad=None, value=10):
    return NS(name=name, scope_type=scope, availability_domain=ad, value=value)


class ReportTests(unittest.TestCase):
    def test_threshold_is_strict_and_uses_unrounded_values(self):
        rows = []
        for name, used, value in [("below", 59.99, 100), ("equal", 60, 100),
                                  ("just_above", 60.0001, 100), ("above", 75, 100),
                                  ("unknown", None, 100), ("zero_limit", 1, 0),
                                  ("negative_limit", 1, -1), ("zero_usage", 0, 100)]:
            row = dict.fromkeys(report.FIELDS)
            row.update(limit_name=name, used=used, limit_value=value,
                       utilization_percent=round(used, 2) if used is not None else None)
            rows.append(row)
        with tempfile.TemporaryDirectory() as folder:
            all_path, filtered_path, json_path = report.write_reports(
                {"limits": rows}, Path(folder) / "report")
            with all_path.open(newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 8)
            with filtered_path.open(newline="") as stream:
                self.assertEqual([r["limit_name"] for r in csv.DictReader(stream)],
                                 ["above", "just_above"])
            self.assertEqual(len(json.loads(json_path.read_text())["over_threshold_limits"]), 2)

    def test_empty_threshold_report_still_has_headers(self):
        with tempfile.TemporaryDirectory() as folder:
            _, filtered, _ = report.write_reports({"limits": []}, Path(folder) / "report", 55)
            self.assertEqual(filtered.name, "report_over_55_percent.csv")
            with filtered.open(newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames, report.FIELDS)
                self.assertEqual(list(reader), [])

    def test_cloud_shell_uses_delegation_token_and_profile(self):
        sdk = Mock()
        sdk.config.from_file.return_value = {"tenancy": "t", "region": "r"}
        args = NS(auth="cloud-shell", config_file="/config", profile="DEFAULT")
        with tempfile.TemporaryDirectory() as folder:
            token = Path(folder) / "token"
            token.write_text("test-token\n")
            with patch.object(report, "oci", sdk), patch.dict(
                os.environ, {"OCI_CLI_DELEGATION_TOKEN_FILE": str(token)}):
                config, signer = report.load_auth(args)
        sdk.config.from_file.assert_called_once_with("/config", "DEFAULT")
        sdk.auth.signers.InstancePrincipalsDelegationTokenSigner.assert_called_once_with(
            delegation_token="test-token")
        self.assertEqual(config, {"tenancy": "t", "region": "r"})
        self.assertIs(signer, sdk.auth.signers.InstancePrincipalsDelegationTokenSigner.return_value)

    def test_cloud_shell_config_token_path_and_missing_token(self):
        sdk = Mock()
        args = NS(auth="cloud-shell", config_file="/config", profile="DEFAULT")
        with tempfile.TemporaryDirectory() as folder:
            token = Path(folder) / "token"
            sdk.config.from_file.return_value = {"delegation_token_file": str(token)}
            with patch.object(report, "oci", sdk), patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "delegation token not found"):
                    report.load_auth(args)
                token.write_text("token-from-config")
                config, signer = report.load_auth(args)
            self.assertEqual(config["region"], signer.region)
            self.assertEqual(config["tenancy"], signer.tenancy_id)

    def test_invalid_thresholds_are_rejected(self):
        for value in ["nan", "inf", "-1", "101"]:
            with self.subTest(value=value), self.assertRaises(SystemExit) as result:
                report.main(["--threshold", value])
            self.assertEqual(result.exception.code, 2)

    def test_parallel_reads_retain_results_and_region(self):
        sdk = Mock()
        values = [limit("a"), limit("b"), limit("c")]
        def fake_usage(client, tenancy, subscription, region, service, item):
            return {"limit_name": item.name, "region": region}
        with patch.object(report, "oci", sdk), patch.object(report, "usage_row", side_effect=fake_usage):
            rows = report.service_usage_rows({"region": "original"}, {}, Mock(),
                                              "t", None, "target", "s", values, 4)
        self.assertEqual([row["limit_name"] for row in rows], ["a", "b", "c"])
        self.assertTrue(all(row["region"] == "target" for row in rows))
        for call in sdk.limits.LimitsClient.call_args_list:
            self.assertEqual(call.args[0]["region"], "target")

    def test_fractional_usage_and_ad_parameter(self):
        client = Mock()
        client.get_resource_availability.return_value.data = NS(
            fractional_usage=0.5, used=1, fractional_availability=9.5,
            available=9, effective_quota_value=10)
        row = report.usage_row(client, "tenancy", "sub", "r1", "compute",
                               limit(scope="AD", ad="ad1"))
        self.assertEqual((row["used"], row["available"], row["utilization_percent"]),
                         (0.5, 9.5, 5.0))
        client.get_resource_availability.assert_called_once_with(
            "compute", "cores", "tenancy", subscription_id="sub", availability_domain="ad1")

    def test_zero_usage_and_limit_no_ad_argument(self):
        client = Mock()
        client.get_resource_availability.return_value.data = NS(
            fractional_usage=0, used=1, fractional_availability=0, available=1)
        row = report.usage_row(client, "t", None, "r", "s", limit(value=0))
        self.assertEqual(row["used"], 0)
        self.assertIsNone(row["utilization_percent"])
        client.get_resource_availability.assert_called_once_with("s", "cores", "t")

    def test_unavailable_and_denied_are_not_zero(self):
        for status, expected in [(404, "usage_unavailable_404"), (403, "error")]:
            client = Mock()
            exc = Exception("No access")
            exc.status, exc.code = status, "NotAuthorizedOrNotFound"
            client.get_resource_availability.side_effect = exc
            row = report.usage_row(client, "t", None, "r", "s", limit())
            self.assertEqual(row["usage_status"], expected)
            self.assertIsNone(row["used"])
            self.assertIsNone(row["available"])

    @patch.object(report, "all_items")
    def test_global_dedup_ad_preservation_and_region_failure(self, all_items):
        sdk = Mock()
        def items(operation, *args, **kwargs):
            if operation == sdk.identity.IdentityClient.return_value.list_region_subscriptions:
                return [NS(region_name="r2", is_home_region=False, status="READY"),
                        NS(region_name="r1", is_home_region=True, status="READY"),
                        NS(region_name="r3", is_home_region=False, status="READY")]
            if args == ("t",):
                return [NS(name="compute")]
            return [limit("global", "GLOBAL"), limit("ad", "AD", "ad1"),
                    limit("ad", "AD", "ad2"), limit("regional")]
        all_items.side_effect = items
        client = Mock()
        client.get_resource_availability.return_value.data = NS(used=2, available=8)
        sdk.limits.LimitsClient.side_effect = [client, client, RuntimeError("endpoint unavailable")]
        with patch.object(report, "oci", sdk):
            rows, errors, regions = report.collect({"region": "r2"}, None, "t")
        self.assertEqual(regions, ["r1", "r2", "r3"])
        self.assertEqual(len(rows), 7)
        self.assertEqual(sum(r["scope"] == "GLOBAL" for r in rows), 1)
        self.assertEqual(next(r for r in rows if r["scope"] == "GLOBAL")["queried_region"], "r1")
        self.assertEqual(errors[0]["region"], "r3")

    def test_pagination_uses_all_pages(self):
        sdk = Mock()
        sdk.pagination.list_call_get_all_results.return_value.data = ["page1", "page2"]
        operation = Mock()
        with patch.object(report, "oci", sdk):
            self.assertEqual(report.all_items(operation, "t", service_name="s"), ["page1", "page2"])
        sdk.pagination.list_call_get_all_results.assert_called_once_with(operation, "t", service_name="s")

    def test_global_usage_retries_in_another_region(self):
        sdk = Mock()
        client = sdk.limits.LimitsClient.return_value
        failed = dict.fromkeys(report.FIELDS)
        failed.update(scope="GLOBAL", region="GLOBAL", service="s", limit_name="g",
                      usage_status="error")
        success = dict(failed, queried_region="r2", usage_status="ok", used=3)
        with patch.object(report, "oci", sdk), patch.object(
            report, "all_items", side_effect=[[NS(name="s")], [limit("g", "GLOBAL")],
                                              [NS(name="s")], [limit("g", "GLOBAL")]]
        ), patch.object(report, "usage_row", side_effect=[failed, success]):
            rows, errors, _ = report.collect({"region": "r1"}, None, "t", ["r1", "r2"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["queried_region"], "r2")
        self.assertEqual(rows[0]["used"], 3)
        self.assertEqual(errors, [])

    @unittest.skipIf(report.oci is None, "OCI SDK not installed")
    def test_sdk_models_and_actual_pagination(self):
        sdk = report.oci
        client = Mock()
        client.get_resource_availability.return_value = sdk.response.Response(
            200, {}, sdk.limits.models.ResourceAvailability(
                used=1, fractional_usage=0.25, available=9, fractional_availability=9.75), None)
        value = sdk.limits.models.LimitValueSummary(
            name="cores", value=10, scope_type="REGION")
        row = report.usage_row(client, "t", None, "r", "s", value)
        self.assertEqual(row["used"], 0.25)
        operation = Mock(side_effect=[
            sdk.response.Response(200, {"opc-next-page": "next"}, [value], None),
            sdk.response.Response(200, {}, [value], None)])
        operation.__name__ = "list_limit_values"
        self.assertEqual(len(report.all_items(operation, "t")), 2)
        self.assertEqual(operation.call_args.kwargs["page"], "next")

    def test_outputs_and_partial_exit(self):
        row = dict.fromkeys(report.FIELDS)
        row.update(usage_status="error", service="compute")
        sdk = Mock()
        sdk.config.from_file.return_value = {"tenancy": "t", "region": "r"}
        with tempfile.TemporaryDirectory() as folder:
            prefix = str(Path(folder) / "report")
            with patch.object(report, "oci", sdk), patch.object(
                report, "collect", return_value=([row], [], ["r"])):
                self.assertEqual(report.main(["--output-prefix", prefix]), 2)
            data = json.loads(Path(prefix + ".json").read_text())
            self.assertEqual(data["collection_status"], "partial")
            with open(prefix + ".csv", newline="") as stream:
                self.assertEqual(list(csv.DictReader(stream))[0]["used"], "")


if __name__ == "__main__":
    unittest.main()
