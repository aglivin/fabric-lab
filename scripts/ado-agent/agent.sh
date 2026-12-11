#!/usr/bin/env bash
set -euo pipefail

AZP_POOL="${AZP_POOL:-fabric-lab-local}"
AZP_AGENT_NAME="${AZP_AGENT_NAME:-$(hostname -s)-fabric-lab}"
AZP_AGENT_DIR="${AZP_AGENT_DIR:-$HOME/.ado-agent/fabric-lab}"
AZP_AGENT_VERSION="${AZP_AGENT_VERSION:-}"

die() {
  echo "error: $*" >&2
  exit 1
}

require_env() {
  [[ -n "${AZP_URL:-}" ]] || die "set AZP_URL, e.g. https://dev.azure.com/<org>"
  [[ -n "${AZP_TOKEN:-}" ]] || die "set AZP_TOKEN (PAT with Agent Pools: Read & manage)"
}

check_platform() {
  [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]] || die "macOS arm64 only"
}

latest_version() {
  curl -fsSL https://api.github.com/repos/microsoft/azure-pipelines-agent/releases/latest |
    sed -n 's/.*"tag_name": *"v\([^"]*\)".*/\1/p'
}

download() {
  [[ -x "$AZP_AGENT_DIR/config.sh" ]] && return 0
  local version="${AZP_AGENT_VERSION:-$(latest_version)}"
  [[ -n "$version" ]] || die "cannot resolve agent version"
  local url="https://download.agent.dev.azure.com/agent/${version}/vsts-agent-osx-arm64-${version}.tar.gz"
  mkdir -p "$AZP_AGENT_DIR"
  echo "download agent ${version}"
  curl -fsSL "$url" | tar -xz -C "$AZP_AGENT_DIR"
}

with_token() {
  VSTS_AGENT_INPUT_TOKEN="$AZP_TOKEN" "$@"
}

configure() {
  require_env
  download
  [[ -f "$AZP_AGENT_DIR/.agent" ]] && { echo "agent already configured"; return 0; }
  (
    cd "$AZP_AGENT_DIR"
    with_token ./config.sh --unattended \
      --url "$AZP_URL" \
      --auth pat \
      --pool "$AZP_POOL" \
      --agent "$AZP_AGENT_NAME" \
      --work _work \
      --replace \
      --acceptTeeEula
  )
}

run_agent() {
  [[ -f "$AZP_AGENT_DIR/.agent" ]] || die "agent not configured, run: $0 configure"
  cd "$AZP_AGENT_DIR"
  exec env -u AZP_TOKEN -u VSTS_AGENT_INPUT_TOKEN ./run.sh
}

remove() {
  require_env
  [[ -f "$AZP_AGENT_DIR/.agent" ]] || { echo "agent not configured"; return 0; }
  (
    cd "$AZP_AGENT_DIR"
    with_token ./config.sh remove --unattended --auth pat
  )
}

check_platform
case "${1:-up}" in
  configure) configure ;;
  run) run_agent ;;
  up)
    configure
    unset AZP_TOKEN
    run_agent
    ;;
  remove) remove ;;
  *) die "usage: $0 [up|configure|run|remove]" ;;
esac
