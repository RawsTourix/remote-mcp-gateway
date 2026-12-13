# Genesis 0.1 historical verification • 2026-12-13

For current tests see [Genesis II](genesis-ii.md).

Linux x64, CPython 3.12.16, SDK 1.30.0, aiohttp 3.14.5, Node 24.24.0.
Run from the checkout in a new environment installed per README.

| Check | Observed locally |
| --- | --- |
| python -m pip check | Consistent installed metadata |
| python tools/audit_lock.py | 38 releases checked, no active PyPI flags |
| node --test relay/worker.test.mjs | 6 passed |
| python -m unittest discover -v | 19 passed, TLS-only case skipped with Node fixture |
| WORKERD set to verified binary, same discovery | 20 passed, including 3 integration cases |
| bash tools/test-workerd.sh --benchmark | Checksum verified, 3 integration cases passed, 800 measured calls |

The Linux helper downloads the official @cloudflare/workerd-linux-64
1.20261210.1 archive. Its SHA-512 was checked against registry integrity
during review. The script verifies pinned SHA-256 before extracting the
binary. It runs the unmodified Worker with an in-memory Durable Object,
an ephemeral loopback certificate and synthetic credentials. No live
account or public hostname is used. To repeat the entire suite with
an already verified Linux binary, set WORKERD to its absolute path.

## Coverage and fixes

* The official SDK probe initializes, lists, calls echo with a random
  challenge, checks text, structured data and a PNG block, then disconnects.
  It works again after a forced socket replacement. Other tests exercise
  resources, 8 parallel HTTP calls, 20 concurrent manager calls,
  cancellation observed in a real child, upstream exit and restart, and
  a separate local Streamable HTTP server.
* The JS suite checks invalid roles, unknown devices, rejected origins,
  malformed JSON, limits, replay, revocation in a simulated secret map,
  stale replies, reordered responses, cancellation mapping and timeouts.
  Python checks local policy bypass attempts, approvals, CLI stop/revoke,
  invalid credentials, redirect rejection and sequence replay. Windows CI
  includes a real DPAPI round trip and tamper test. Linux exercises the
  foreground CLI with a pseudo-terminal.
* Review found advisory-bearing preinstalled dependencies, SDK redirect
  handling beyond the HTTP client's settings, silent unsafe-number rounding
  and session ID reuse concerns. Updated the lock, added redirect guards,
  rejected unsafe integers and scoped deduplication to a fresh session.
  Source review covered the edge request parser, auth checks, socket
  identity, task lifetime, policy, console and vault. No independent
  penetration test or full protocol conformance assessment was performed.

## Warm loopback benchmark

One recorded run with workerd 2026-12-10, HTTPS and WSS on the same Linux
host. Small numbered echoes return text, structured data and a tiny PNG.
One warmup precedes the two 400-call batches. Latency includes HTTP,
routing, local stdio and response validation. Nearest-rank p95.

| Parallel calls | Median | p95 | Calls per second |
| ---: | ---: | ---: | ---: |
| 1 | 2.13 ms | 3.80 ms | 407.0 |
| 8 | 6.27 ms | 13.52 ms | 866.7 |

Peak RSS for the combined Python client and agent was 58,888 KiB.
Process CPU totaled 1.22 seconds through measurement, including startup.
These exclude workerd and the upstream subprocess. A second run measured
414.7 and 805.4 calls/s with p95 of 3.22 and 27.92 ms. No WAN, cold start,
large screenshot, real desktop, live client or Cloudflare edge performance
is inferred. See [remaining gates](../ROADMAP.md).
