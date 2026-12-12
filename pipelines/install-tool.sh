#!/usr/bin/env bash
set -euo pipefail

tool=$1
tools_dir=$2
pipelines_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
version=$(awk -v tool="$tool" '$1 == tool {print $2}' "$pipelines_dir/../.tool-versions")

system=$(uname -s | tr '[:upper:]' '[:lower:]')
case "$(uname -m)" in
  x86_64) rust_arch=x86_64 go_arch=amd64 gitleaks_arch=x64 ;;
  aarch64 | arm64) rust_arch=aarch64 go_arch=arm64 gitleaks_arch=arm64 ;;
  *) echo "unsupported architecture $(uname -m)" >&2; exit 1 ;;
esac
case "$system" in
  linux) rust_system=unknown-linux-gnu ;;
  darwin) rust_system=apple-darwin ;;
  *) echo "unsupported system $system" >&2; exit 1 ;;
esac

case "$tool" in
  uv) url="https://github.com/astral-sh/uv/releases/download/$version/uv-$rust_arch-$rust_system.tar.gz" ;;
  terraform) url="https://releases.hashicorp.com/terraform/$version/terraform_${version}_${system}_$go_arch.zip" ;;
  gitleaks) url="https://github.com/gitleaks/gitleaks/releases/download/v$version/gitleaks_${version}_${system}_$gitleaks_arch.tar.gz" ;;
  *) echo "unknown tool $tool" >&2; exit 1 ;;
esac

target="$tools_dir/$tool/$version"
if [ ! -x "$target/$tool" ]; then
  download=$(mktemp -d)
  trap 'rm -rf "$download"' EXIT
  archive=$(basename "$url")
  curl -fsSLo "$download/$archive" "$url"
  awk -v archive="$archive" '$2 == archive' "$pipelines_dir/checksums.txt" > "$download/expected"
  (cd "$download" && shasum -a 256 -c expected)
  mkdir "$download/unpacked"
  case "$archive" in
    *.zip) unzip -q "$download/$archive" -d "$download/unpacked" ;;
    *) tar -xzf "$download/$archive" -C "$download/unpacked" ;;
  esac
  mkdir -p "$target"
  find "$download/unpacked" -type f -name "$tool*" -perm -u+x -exec mv {} "$target/" \;
fi
test -x "$target/$tool"
echo "##vso[task.prependpath]$target"
