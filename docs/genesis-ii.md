# Genesis II verification • 2026-12-13

Base [Genesis 0.1](verification.md) was merged in PR 1. This branch
incorporates and revises the study in PR 2 without merging that PR.
Tests ran with the existing hash lock on Linux x64 and synthetic data.

| Check | Evidence |
| --- | --- |
| Python default discovery | 36 passed, 3 skipped (native TLS, mock issuer, opt-in long duration) |
| LONG_TEST=1 and verified workerd path, full discovery | 39 passed in 79.5 seconds |
| Node relay and OAuth suites | 11 passed |
| Native workerd helper with trace | 8 integration tests passed, including re-created object with one attached socket |
| [Original Desktop Commander](research/practical.md) | 24 local tool names exercised via direct manager and again over HTTPS/WSS, 33 app signatures reviewed |
| [Native provider](native.md) | 13 discoverable with both flags, seven by default. Single-identity read, editing, search and child lifetime tests |
| Supply chain | pip check passed. All 38 Python pins verified against PyPI, no active flags. The optional test-only DC lock has 19 npm findings |

In a disposable environment after installing requirements, run the README
checks. On Linux x64 the following also exercise actual TLS and WSS.

```sh
TRACE_HIBERNATION=1 bash tools/test-workerd.sh --benchmark
# Alternatively with a separately verified runtime
LONG_TEST=1 WORKERD=/absolute/path/to/workerd python -m unittest discover -v
```

The opt-in trace modifies only the temporary Worker copy to print the
number of recovered sockets at construction. In the 38-second fixture,
the client obtained a task ID, deleted the MCP session, waited 40 seconds,
reinitialized and fetched the expected result. Constructor observations
were 0 then 1, with no intervening agent reconnect. The uninstrumented
suite separately verified the same task flow. A different test replaced
the live agent socket during execution and recovered progress and output
using a fresh MCP session. A 1,250,000-character fixture was retrieved
in chunks and the reassembled digest verified. The official SDK's experimental
task client returned structured echo and an image. Unknown upstream state,
retention, task caps, cancellation, stale handles, altered identities and
invalid grants are covered in [tests](../tests/test_tasks.py).

During integration the runtime rejected the redirect mode used by the
first introspection implementation. It now requests manual handling and
rejects every non-200 response. Native tools initially lacked structured
responses because the SDK needed parameterized result annotations. Both
regressions were corrected and exercised. See [OAuth evidence](oauth.md)
and the [review](../SECURITY.md).

## Warm TLS loopback

The same 400-call batches as Genesis 0.1, using an uninstrumented Worker
and the synthetic echo server. One warmup, then concurrency 1 and 8.
Median/p95 reflect client-observed round trip. Peak client plus agent
RSS was 59,052 KiB and process CPU time 1.31 s. Separate child processes
are excluded. The traced helper measured 401 and 943 calls/s, illustrating
run variability. No production performance claim is intended.

| Parallel | Median ms | p95 ms | Calls/s |
| ---: | ---: | ---: | ---: |
| 1 | 2.48 | 6.50 | 305.2 |
| 8 | 6.87 | 11.00 | 845.2 |

Windows/Linux Actions run the default suite with OS-specific checks.
Only Linux runs the native runtime helper. The optional DC exercise is
manual and Linux-only. No real workstation, public deployment, live OAuth
provider, licensed account, original hosted agent or Windows desktop test
was involved.
