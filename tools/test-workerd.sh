#!/usr/bin/env bash
# Run from the checkout on x86-64 Linux, inside the verified Python venv.
set -euo pipefail
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
url="https://registry.npmjs.org/@cloudflare/workerd-linux-64/-/workerd-linux-64-1.20261210.1.tgz"
curl --proto '=https' --fail --silent --show-error --max-time 120 "$url" -o "$tmp/runtime.tgz"
echo "2941646806a551d9ed229976bb417f2ba963ca6f3a1a0c09f94b3de7575bcaa0  $tmp/runtime.tgz" | sha256sum -c -
tar -C "$tmp" -xzf "$tmp/runtime.tgz" package/bin/workerd
export WORKERD="$tmp/package/bin/workerd"
"$WORKERD" --version
LONG_TEST=1 python -m unittest tests.test_e2e tests.test_tasks.Network -v
if [[ "${1:-}" == "--benchmark" ]]; then
  python -m tests.benchmark
  python -m tests.benchmark --oauth
fi
if [[ "${1:-}" == "--browser" ]]; then
  python -m tests.browser_consent
fi
