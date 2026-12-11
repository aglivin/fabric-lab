#!/usr/bin/env bash
set -euo pipefail

export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure-fabric-lab}"
stack_dir="$(cd "$(dirname "$0")/.." && pwd)"
workspace_id="$(terraform -chdir="$stack_dir" output -raw fabric_workspace_id)"
mirrored_db_id="$(terraform -chdir="$stack_dir" output -raw mirrored_database_id)"
base="https://api.fabric.microsoft.com/v1/workspaces/${workspace_id}/mirroredDatabases/${mirrored_db_id}"

fabric_post() {
  az rest --method post --resource https://api.fabric.microsoft.com --url "$1"
}

case "${1:-start}" in
  start) fabric_post "${base}/startMirroring" ;;
  stop) fabric_post "${base}/stopMirroring" ;;
  status)
    fabric_post "${base}/getMirroringStatus"
    fabric_post "${base}/getTablesMirroringStatus"
    ;;
  *) echo "usage: $0 [start|stop|status]" >&2; exit 2 ;;
esac
