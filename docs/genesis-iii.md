# Genesis III verification • 14 December 2026

## Scope and reproduction

Linux x64, CPython 3.12.16, Node 24.24.0, pinned MCP 1.30.0 and workerd
2026-12-10. Synthetic accounts, local TLS, temporary storage. No customer
machine, hosted endpoint, production credential or ChatGPT login used.

| Check | Local result |
| --- | --- |
| Fresh locked environment, pip check | Passed |
| python -m unittest discover -v | 65 discovered, 60 passed and 5 conditional skips |
| node --test relay/*.test.mjs | 17 passed |
| bash tools/test-workerd.sh --benchmark | 10 passed including skipped cases, 86.22 s before benchmarks |
| python -m gateway.deploy check | Real Wrangler 4.173.1 dry run passed with synthetic account |
| python tools/audit_lock.py | 38 pins checked, zero flagged by PyPI |
| npm audit --prefix tools/wrangler | 149 dependencies reported, zero known advisories |
| Installer on Linux | Online and offline echo, repeated runs, partial environment, interrupted swap, damaged wheel, SDK drift, missing httpx, repair and removal |
| Cloud API and account writes | Mocked. Wrong account, prior profile, changed plan, collision, cancellation, interruption, bad metadata and login errors covered |

[First branch CI](https://github.com/RawsTourix/remote-mcp-gateway/actions/runs/49150933509)
passed on Windows 2025 x64 Python 3.12 and 3.13 and Ubuntu 24.04 Python 3.12,
including installer recovery and Worker dry run. Check the PR checks for the
final revision and matching Windows wheel artifacts. CI does not test a live
Cloudflare account, selecting among all possible launcher installations,
enterprise proxies, or a human approval in the ChatGPT browser.

## Trace and security review

* The official Python SDK OAuthClientProvider discovers the issuer from
  the 401 and protected resource metadata, creates state and PKCE, and
  exchanges the code with a preregistered client. HTTPX simulates a browser
  and the paired owner entirely on loopback. The official MCP session then
  initializes, lists the filtered catalog and verifies text, structured data
  and PNG over HTTPS, a real Worker, both Durable Objects, WSS and stdio.
  Rotation rejects the previous token. Revocation returns the client to 401.
  Concurrent refresh in workerd yielded one success and one rejection.
  Reuse invalidated the winner's grant.
* An OAuth task reports progress, survives replacement of the agent socket
  and is rejoined by the same grant. A new grant sees no old records.
  Separate regression tests exercise a 38-second task beyond the HTTP
  deadline, cancellation, large results, reconnect and external introspection.
* Node exercises wrong secrets, callback, PKCE, resource, scope, device,
  Origin and cookie, denied or absent proof, protocol downgrade, concurrent
  redemption, expiry, cleanup, owner throttling and simulated storage failure.
  The Node storage double serializes calls. Native tests cover real runtime
  scheduling with ephemeral storage. Persistent recovery and delayed alarms
  in production remain unmeasured.
* Review found an initial grant identity ordering issue when encoding
  initialize. Fixed before release and covered by the task test. Added
  separate owner capacity so invalid guesses cannot exhaust the revocation
  counter, expired-state alarms, device binding checks and a one-attempt
  deployment marker. Dependency review added five Windows binary digests to
  the Python 3.13 work from PR #4. No passing audit proves absence of defects.
  The issuer is bespoke and requires independent security review.
* The owner previously reported Genesis II static-bearer success on Windows
  3.13 and a hosted Worker. This is historical context. No hosted Genesis III
  result, ChatGPT session compatibility, Plus entitlement or billing was tested.

## Local performance

One warm loopback series of 400 validated echoes per row. Timings include
the Python client, WSS agent, local provider and workerd. No WAN latency.

| Mode | Concurrency | Median ms | p95 ms | Calls/s |
| --- | ---: | ---: | ---: | ---: |
| Static | 1 | 2.16 | 5.60 | 370.4 |
| Built-in | 1 | 2.56 | 6.67 | 299.5 |
| Static | 8 | 6.34 | 12.89 | 916.3 |
| Built-in | 8 | 8.22 | 19.13 | 689.9 |

Combined client and agent process peak RSS / CPU time across each pair
of runs was 59,156 KiB / 1.15 s static and 60,356 KiB / 1.14 s OAuth.
These process counters exclude the separate runtime and upstream. The
difference in CPU is within ordinary noise. No edge CPU or memory claim.

## Capacity estimate

[Workers Free](https://developers.cloudflare.com/workers/platform/limits/)
lists 100,000 requests/day and 10 ms CPU per invocation.
[Durable Objects Free](https://developers.cloudflare.com/durable-objects/platform/pricing/)
lists 100,000 requests/day, 13,000 GB-s/day, 5 million SQLite row reads/day,
100,000 rows written/day and 5 GB total SQL storage. Check live limits first.

An authorized built-in MCP call uses one Worker request, one Authorization
check with a storage read and one Device invocation, plus approximately
1/20 of a request for an incoming reply over WebSocket. At one call every
second that is about 177,120 object requests/day, exceeding Free. Every
five seconds would yield about 35,424 before setup, alarms, authorization
changes, retries, other deployments and unwanted traffic. Single-object
continuous billing at 128 MiB accounts for 10,800 GB-s/day. Two continuously
active objects could exceed the duration budget. Actual hibernation, usage
and CPU depend on traffic and deployment. See the [relay model](relay.md).

## Browser regression

A real Chromium test exposed a failure missed by the HTTP client model.
With no-referrer on the consent document Chromium sent a null Origin on
form POST, which correctly failed CSRF validation. The form document now
uses strict-origin to preserve the origin without including the query in
Referer. The endpoint still rejects null, missing and mismatched origins.
The redirect itself retains no-referrer. Chromium Headless Shell
156.0.8078.79 on Linux successfully followed both denial and approval to
a second loopback TLS listener. The test checked state and issuer, then
exchanged the approved code with S256. No ChatGPT endpoint participated.

Use a disposable Linux x64 CPython 3.12 environment and a trusted local
Chromium executable. The optional browser lock adds Playwright, greenlet
and pyee only to the test environment. Their Linux wheel hashes were
checked against PyPI release JSON with no active advisories reported.
The local run used Debian packages checked against the signed trixie
index. CI uses the Ubuntu runner's browser. The test trusts only the
additional ephemeral certificate pins, uses a fresh browser context,
and restricts page navigation to the local fixture. Keep browser debugging,
tracing and network recording disabled. No browser download is requested.

```sh
python -m pip install -r requirements-browser.txt
export CHROMIUM="$(command -v google-chrome)"
bash tools/test-workerd.sh --browser
```
