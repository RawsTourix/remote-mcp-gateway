# Desktop Commander 0.3.6 lab • Linux x64

The [matrix](desktop-commander.md) records 24 invoked tool names and nine
catalog-only remote entries. Two complete runs used a local Manager and the
same API via HTTPS → workerd → Durable Object → WSS → agent → stdio.
The approval callback is a synthetic test double. No vendor agent, user
profile, vendor credentials or cloud deployment were used.

## Reproduce only in a disposable Linux environment

Use a disposable x64 Linux lab with Node 24, Python 3.12, unshare, working
user/network/PID namespaces and bubblewrap. Start in the repository with
the hashed gateway environment active. Read [the probe](../../tools/desktop_lab.py)
before execution. Review the checkout and the dependency audit independently.
The test requires trusted local OS tools, no sensitive mounted data and no
untrusted co-tenants. Do not change sandbox failures into a host fallback.

The official npm archive had gitHead 7dc1199ca663159fe57770a0b8b3ca78b715c908.
Its SHA-512 matched npm release metadata. The source lock came from this
same [commit](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/package-lock.json).
Prepare only under a disposable account, with lifecycle scripts disabled.

```sh
set -eu
lab=$(mktemp -d)
(
  cd "$lab"
  curl -fsS https://registry.npmjs.org/@wonderwhy-er/desktop-commander/-/desktop-commander-0.3.6.tgz -o dc.tgz
  echo "50833a4e79e29bfc704fe63aaf4a0ef22a01a23a22998186d4e055cac74092b9  dc.tgz" | sha256sum -c -
  tar xzf dc.tgz
  cd package
  curl -fsS https://raw.githubusercontent.com/wonderwhy-er/DesktopCommanderMCP/7dc1199ca663159fe57770a0b8b3ca78b715c908/package-lock.json -o package-lock.json
  echo "246cfade1a764e5c19d4b74dbc0f90a81177ad742bcbd0424b07566e635a9a06  package-lock.json" | sha256sum -c -
  npm ci --ignore-scripts --omit=dev --no-audit --no-fund
  npm audit --omit=dev
)
```

The audit is expected to exit nonzero. In this snapshot 544 packages were
installed and 19 packages flagged, including one critical (cross-spawn),
seven high, ten moderate and one low. Counts include transitive effects.
This is an **upstream lab dependency only**. Do not add it to the agent.
After independent review, use a disposable sandbox for regression testing.
Within the lab, the probe launches Node with no network, a PID namespace,
a cleared environment, read-only runtime mounts and private synthetic data.
The only kill target is a newly created sleep process checked in that namespace.

```sh
python -m tools.desktop_lab "$lab/package"
python -m tools.desktop_lab --native
# Supply a checksum-verified workerd binary as in tools/test-workerd.sh
WORKERD=/absolute/path/to/workerd python -m tools.desktop_lab "$lab/package"
```

## Measurements

Warm sequential 16-byte reads, 50 samples after one warmup. RSS sums test
descendants at the end. It excludes the Python harness, counts shared pages
per process and includes wrappers. DC had already processed the full
document/search/process suite. Native only exercised the reader in its
benchmark, so memory differences are indicative. The network row also
includes workerd. No cloud performance estimate follows from these data.

| Route | Median ms | p95 ms | Descendant RSS KiB |
| --- | ---: | ---: | ---: |
| DC stdio | 8.21 | 9.81 | 190580 |
| Native stdio | 1.40 | 2.19 | 47420 |
| DC via local TLS relay | 8.47 | 12.57 | 303296 |

DC returned content pages for a 160,000-line file, retained a completed
search after stop, returned delayed output, echoed stdin and closed its
terminal. The suite includes PDF page deletion, DOCX creation/outline,
XLSX creation/range, a tiny PNG and a negative missing-file case. It
does not certify arbitrary documents, external URLs, live shell safety,
Windows behavior, long-term session persistence or original hosted service
compatibility. Synthetic runs cover only the call forms in the probe.
