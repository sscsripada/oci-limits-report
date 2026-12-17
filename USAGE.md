# OCI service limits and usage: user guide

This read-only tool reports the service limits and current usage exposed by
OCI's Limits API. By default, it scans all READY subscribed regions and queries
usage at the tenancy/root-compartment level. It writes two CSV reports and a
combined JSON file. The second CSV contains limits **strictly above 60% used**.

## Choose how to run

| Environment | Command or launcher | Authentication |
| --- | --- | --- |
| OCI Cloud Shell | `bash run_cloud_shell.sh` | Existing Cloud Shell login and delegation token |
| macOS/Linux laptop | `python3 oci_limits_report.py --profile DEFAULT` | API-key profile in `~/.oci/config` |
| Windows laptop | `python oci_limits_report.py --profile DEFAULT` | API-key profile in `%USERPROFILE%\.oci\config` |
| OCI Linux VM | `python3 oci_limits_report.py --auth instance-principal` | Instance identity authorized through a dynamic group |
| Linux VM with a user API key | Same command as a Linux laptop | API-key profile in `~/.oci/config` |

The Python script calls the OCI SDK directly. The OCI CLI is optional; if you
already use the CLI with API-key authentication, the script can reuse its config
and private key. A browser sign-in or CLI session-token profile alone is not
supported by this script's `api-key` mode. Supported authentication modes are
`api-key`, `cloud-shell`, and `instance-principal`.

## 1. Download the code

Clone the private repository using your normal GitHub authentication:

```bash
git clone https://github.com/sscsripada/oci-limits-report.git
cd oci-limits-report
```

Alternatively, open the repository on GitHub, choose **Code → Download ZIP**,
extract it, and open a terminal in the extracted folder. Downloading a private
repository requires a GitHub account with access. GitHub authentication and OCI
authentication are separate.

The repository includes:

| File | Purpose |
| --- | --- |
| `oci_limits_report.py` | Main script for all supported environments |
| `run_cloud_shell.sh` | Cloud Shell launcher; selects delegated authentication and four workers |
| `requirements.txt` | OCI Python SDK dependency |
| `README.md` | Overview and quick reference |
| `USAGE.md` | This guide |
| `test_oci_limits_report.py` | Tests using simulated API responses |
| `.gitignore` | Excludes standard report paths, local environments, and credential files |

## 2. Required access and connectivity

An OCI administrator can grant the following policies to a reporting user group.
Replace `LimitsAndUsageViewers` with the intended group; for identity domains,
use the group qualification appropriate to your tenancy.

```text
Allow group LimitsAndUsageViewers to read resource-availability in tenancy
Allow group LimitsAndUsageViewers to inspect tenancies in tenancy
```

The first statement permits listing services/limits and reading usage at tenancy
scope. The second permits subscribed-region discovery. If you provide explicit
`--regions`, the script skips region discovery.

The computer or VM must resolve OCI service names and reach the Identity and
Limits API endpoints over HTTPS. An OCI VM using instance principals must also
reach the instance metadata service. For a VM in a private subnet, arrange
appropriate routing to the required OCI endpoints through the network setup
approved for that subnet.

## 3. Run in OCI Cloud Shell

1. Sign in to the OCI Console for the tenancy you want to inspect and open
   **Cloud Shell**.
2. Clone the repository as shown above, or upload the source files from the
   downloaded repository ZIP into a folder in Cloud Shell. Keep the Python
   script and launcher together.
3. From that folder, run:

```bash
python3 --version
bash run_cloud_shell.sh
```

Use Python 3.9 or later. The SDK is normally preconfigured in Cloud Shell. If
the launcher reports that the SDK is missing, install it in your user environment:

```bash
python3 -m pip install --user -r requirements.txt
bash run_cloud_shell.sh
```

The launcher uses the `DEFAULT` config profile, Cloud Shell's delegation token,
four concurrent usage reads, and `./reports/oci_limits` as the output prefix.
There is no need to upload an API private key to Cloud Shell. The permissions
of your signed-in OCI user still apply.

To invoke the Python script directly with the same settings:

```bash
python3 oci_limits_report.py --auth cloud-shell --profile DEFAULT --workers 4 \
  --output-prefix ./reports/oci_limits
```

You can pass other options to the launcher:

```bash
bash run_cloud_shell.sh --threshold 75 --output-prefix ./reports/production
bash run_cloud_shell.sh --regions us-ashburn-1 us-chicago-1 --services compute
```

After completion, download the three report files using Cloud Shell's file
download option. Paths are relative to the directory from which you launched
the command. If using the separately provided `oci-limits-cloud-shell.zip`
package, extract it and run the launcher from its `oci-limits-cloud-shell` folder.

## 4. Run on a macOS or Linux laptop

### Set up Python

With Python 3.9 or later installed, open a terminal in the repository folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Keep this environment active for the following commands. On Linux systems
without the `venv` module, install the Python virtual-environment package for
your distribution first. If `python3` points to an older version, use an installed
version such as `python3.11` when creating the environment.

### Set up the OCI API-key profile

If the OCI CLI already works using an API key in the intended profile, reuse that
profile. Otherwise, install the CLI following Oracle's
[CLI quickstart](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliinstall.htm)
and configure an API key:

```bash
oci setup config
```

Complete the CLI prompts and register the generated public key for the OCI user
as directed. The private key remains on your computer. An example config shape
is shown below; every value is a placeholder to replace, not a working credential:

```ini
[DEFAULT]
user=<user-OCID>
fingerprint=<API-key-fingerprint>
tenancy=<tenancy-OCID>
region=us-ashburn-1
key_file=/absolute/path/to/your/private-key.pem
```

Use the region appropriate to your tenancy. If the private key is encrypted,
the SDK must receive the corresponding `pass_phrase` through its configuration;
the script does not display an interactive passphrase prompt. Protect config and
key files with appropriate local permissions. Do not commit either file.

### Generate both reports

```bash
python oci_limits_report.py --profile DEFAULT --workers 4 \
  --output-prefix ./reports/oci_limits
```

For a different profile or config file:

```bash
python oci_limits_report.py --profile PROD --workers 4 \
  --output-prefix ./reports/prod_limits

python oci_limits_report.py --config-file /path/to/oci/config --profile PROD \
  --output-prefix ./reports/prod_limits
```

An optional CLI access check, if the CLI is installed:

```bash
oci limits service list --compartment-id <tenancy-OCID> --profile DEFAULT --all
```

Replace `<tenancy-OCID>` before running that command. The Python script obtains
the tenancy OCID from the selected profile automatically.

## 5. Run on a Windows laptop using PowerShell

Install Python 3.9 or later, download the repository, then open PowerShell in
the repository folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\oci_limits_report.py --profile DEFAULT --workers 4 --output-prefix .\reports\oci_limits
```

These commands use the virtual environment's Python directly, so activation is
not required. Set up the OCI API-key profile as described in the laptop section;
its default location is `%USERPROFILE%\.oci\config`. Use Windows paths in its
`key_file` field. The Bash launcher is intended for Cloud Shell; use the Python
script directly in PowerShell.

## 6. Run on an OCI Linux VM with instance principals

Instance principals allow the VM's identity to authenticate without a user API
key or `~/.oci/config` file.

### Configure the VM's OCI access

Have an administrator create a dynamic group, for example
`LimitsReportInstances`, with a rule selecting the intended instance:

```text
instance.id = '<instance-OCID>'
```

Replace the placeholder with the VM's actual instance OCID. Grant that dynamic
group the reporting permissions:

```text
Allow dynamic-group LimitsReportInstances to read resource-availability in tenancy
Allow dynamic-group LimitsReportInstances to inspect tenancies in tenancy
```

Allow time for dynamic-group and IAM changes to take effect. Anyone able to run
code on that VM can exercise the permissions granted to its instance identity.

### Install and run

SSH into the VM, download the repository, and install the SDK in an environment
using Python 3.9 or later:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python oci_limits_report.py --auth instance-principal --workers 4 \
  --output-prefix ./reports/oci_limits
```

On older Oracle Linux images, `python3` may be older than 3.9; use an appropriate
installed interpreter when creating `.venv`. Authentication mode is spelled
`instance-principal` in this script (the OCI CLI uses `instance_principal`).

To use a user API-key profile on the VM instead, follow the Linux laptop steps
and run with `--profile DEFAULT`, omitting `--auth instance-principal`.

## 7. Select regions, services, subscriptions, and thresholds

Examples below assume the laptop/VM virtual environment is active. In Cloud
Shell, use `bash run_cloud_shell.sh` with the same additional arguments, or add
`--auth cloud-shell` when calling Python directly.

```bash
# The default threshold is strictly greater than 60%.
python oci_limits_report.py --workers 4 --output-prefix ./reports/all_regions

# Select regions, skipping subscribed-region discovery.
python oci_limits_report.py --regions us-ashburn-1 us-chicago-1 --workers 4 \
  --output-prefix ./reports/two_regions

# Select services using their OCI programmatic names.
python oci_limits_report.py --services compute block-storage --workers 4 \
  --output-prefix ./reports/compute_and_storage

# Change the filtered report to strictly greater than 75%.
python oci_limits_report.py --threshold 75 --workers 4 \
  --output-prefix ./reports/over_75

# Select an OCI billing subscription; replace the placeholder OCID.
python oci_limits_report.py --subscription-id <subscription-OCID> --workers 4 \
  --output-prefix ./reports/subscription_a

# Show all command options without contacting OCI.
python oci_limits_report.py --help
```

`--regions` and `--services` narrow the scan; they do not generate a complete
all-region/all-service report. Invalid service names can yield no rows. Without
`--subscription-id`, OCI returns its tenancy-default view. For multiple billing
subscriptions, run once per relevant subscription using different output
prefixes; the script does not discover or add billing subscriptions together.

`--tenancy-id` overrides the tenancy being queried, but does not grant access to
another tenancy. Use it only where your authenticated identity already has the
required authorization.

## 8. Read the reports

With `--output-prefix ./reports/oci_limits` and the default threshold:

| Output | Contents |
| --- | --- |
| `reports/oci_limits.csv` | Every returned limit, including zero limits and unknown usage |
| `reports/oci_limits_over_60_percent.csv` | Known usage strictly above 60%, highest utilization first |
| `reports/oci_limits.json` | Both datasets, collection metadata, usage-status counts, and collection errors |

The CSVs are two separate reports with the same columns, rather than tabs in an
Excel workbook. Open them separately in a spreadsheet application, or import
them as two sheets if desired. Reusing a prefix overwrites the matching output
files. Changing thresholds creates a new filtered filename; earlier filtered
files may still exist in the directory.

### Percentage calculation

```text
utilization_percent = 100 × used / limit_value
```

For a limit of 100 and usage of 60, the row appears only in the full report.
Usage of 60.1 appears in both reports. Filtering uses original usage and limit
values before rounding the displayed percentage to two decimals. An actual value
just above 60% may display as `60.0` in the filtered report.

Unknown usage and zero/negative limit values are excluded from the percentage
filter. Fractional usage and availability, when returned by OCI, take precedence
over rounded integers. Available capacity is returned by OCI and may reflect
quotas; it is not calculated as `limit_value - used` by this script. The percentage
uses the service limit, not the effective compartment quota.

### Key columns

| Column | Meaning |
| --- | --- |
| `service`, `limit_name` | OCI programmatic names; units depend on the limit |
| `region`, `scope`, `availability_domain` | Regional, availability-domain, or global scope |
| `queried_region` | Endpoint used; especially useful for global limits |
| `limit_value`, `used`, `available` | Service limit, current usage, and reported availability |
| `utilization_percent` | Rounded percentage of the service limit used |
| `effective_quota_value` | Effective quota when returned by OCI |
| `usage_status` | Whether usage was available or a request failed |
| `error_code`, `error_message` | API or collection failure details for that row |
| `collected_at` | UTC timestamp of the row's collection attempt |

Global limits are consolidated to one row per service/limit. Regional and AD
limits remain separate; do not sum them into one percentage. A full scan is a
series of current observations, not a single atomic snapshot or historical
billing report. Services or fixed constraints absent from the Limits API cannot
be discovered by this tool.

### Unknown usage and failures

| `usage_status` | Interpretation |
| --- | --- |
| `ok` | Usage and availability were returned |
| `usage_unavailable` | One or both fields were empty; a known usage value may still be present |
| `usage_unavailable_404` | OCI returned 404; check the message, since unsupported usage and inaccessible/missing data can both appear this way |
| `error` | Usage could not be read due to another request or scope error |

A blank cell is unknown, not zero. A header-only filtered CSV means no returned
rows with a known positive limit exceeded the threshold. Check collection errors
and unknown usage before interpreting that as complete coverage.

### JSON and exit codes

The JSON includes `limits`, `over_threshold_limits`,
`utilization_threshold_percent`, `collection_status`, `usage_status_counts`, and
`errors`. Collection-level failures such as a service-list error appear in
`errors`, even if there is no corresponding CSV row.

| Exit code | Meaning |
| --- | --- |
| `0` | Collection completed; some usage can still be unavailable |
| `1` | Fatal setup, discovery, authentication, or output failure |
| `2` | Partial collection, no rows returned, or a usage error other than 404 |

In Bash, run `echo $?` immediately after the script to view its exit code. In
PowerShell, use `$LASTEXITCODE` immediately after the command. A report with
`collection_status: complete` can still contain unknown usage.

## 9. Troubleshooting

| Symptom | What to check |
| --- | --- |
| `No module named oci` / SDK required | Install `requirements.txt` with the same Python interpreter that will run the script; activate the correct virtual environment |
| Python is older than 3.9 | Use an installed Python 3.9+ interpreter to create the environment |
| Config file or `DEFAULT` profile not found | Use `--config-file` and `--profile` for the intended API-key configuration |
| Cloud Shell delegation token missing or expired | Run the launcher inside OCI Cloud Shell; reopen the Cloud Shell session if necessary |
| `401` authentication failure | Check the selected user/profile, API-key registration, key path, fingerprint, passphrase, and system clock |
| `403` or unexpected `404` | Check tenancy-level policies, target tenancy, region/service availability, and the returned error details |
| Instance principal initialization fails | Run on an OCI Compute instance; check metadata access, dynamic-group matching, IAM policy propagation, and network access |
| Region discovery denied | Grant `inspect tenancies`, or pass explicit subscribed region names with `--regions` |
| Slow scan or throttling | Each limit requires a usage request; start with `--workers 4`, reduce to `1` if throttled, or narrow regions/services |
| DNS, TLS, or connection errors | Check routing, proxies, trusted certificates, and connectivity to the relevant regional OCI APIs |
| Filtered CSV is empty | Check whether any known usage is strictly above 60%, then review unknown usage and collection errors |
| No rows at all | Check service-name spelling, selected regions/subscription, permissions, and JSON collection errors |
| OCI CLI works but the script fails | Confirm the CLI uses an API-key profile; CLI browser/session-token authentication is a different mode |

`--config-file` takes precedence over `OCI_CLI_CONFIG_FILE`, then
`OCI_CONFIG_FILE`, then the default `~/.oci/config`. Cloud Shell selects its
delegation token from `OCI_CLI_DELEGATION_TOKEN_FILE`, the profile's
`delegation_token_file`, or `/etc/oci/delegation_token`, in that order.

Reports contain tenancy identifiers and usage data. Keep them in the ignored
`reports/` folder. Custom output locations outside that folder should also be
excluded from Git before adding files to a repository.

## 10. Verify the scripts locally

With dependencies installed in the active Python environment:

```bash
python -m unittest discover -s . -p 'test_*.py' -v
bash -n run_cloud_shell.sh
```

Tests use simulated API responses and temporary report files. They do not scan
your tenancy. A previous version of the collection logic was run successfully
from a laptop against a tenancy; Cloud Shell and VM authentication paths have
automated tests but have not been verified end-to-end in those environments.

## Oracle documentation

- [Python SDK and Cloud Shell availability](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/pythonsdk.htm)
- [CLI installation and API-key configuration](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliinstall.htm)
- [SDK and CLI configuration file](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/sdkconfig.htm)
- [Service limits and required IAM permissions](https://docs.oracle.com/en-us/iaas/Content/General/service-limits/overview.htm)
- [Limits API operations](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/limits/client/oci.limits.LimitsClient.html)
- [Resource availability and fractional usage](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/limits/models/oci.limits.models.ResourceAvailability.html)
- [Instance principals and dynamic groups](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/callingservicesfrominstances.htm)
- [SDK signing and delegation tokens](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/signing.html)
- [IAM tenancy permissions](https://docs.oracle.com/en-us/iaas/Content/Identity/policyreference/iampolicyreference.htm)
