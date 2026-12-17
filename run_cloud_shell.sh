#!/usr/bin/env bash
# Run inside OCI Cloud Shell using its existing delegated user credentials.
set -euo pipefail

oci_limits_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
oci_limits_python=${OCI_LIMITS_PYTHON:-python3}
if ! "$oci_limits_python" -c 'import oci' >/dev/null 2>&1; then
    echo 'OCI Python SDK is missing from this Python environment.' >&2
    echo 'Install with: python3 -m pip install --user oci' >&2
    echo 'Then rerun: bash run_cloud_shell.sh' >&2
    exit 1
fi

exec "$oci_limits_python" "$oci_limits_dir/oci_limits_report.py" \
    --auth cloud-shell --profile DEFAULT --workers 4 \
    --output-prefix ./reports/oci_limits "$@"
