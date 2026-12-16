# Genesis IV engineering checkpoint

Base b12c9ba. Selected setup and issuer changes from PR 7 at 6927f9d and
the single-owner acceptance requirements from PR 8 at ec37133. The
[quick start](../README.md) is the current Windows operating procedure.

## Verification on 2026-12-16

| Environment | Observed evidence |
| --- | --- |
| Windows x64, CPython 3.13.2, Node 22.19 | 79 discovered tests, 71 passed and 8 conditional skips. The skipped cases require the Unix terminal, POSIX links, native TLS or long mode. All 19 Node tests passed. |
| Disposable install | Verified online pins and local wheels, clean install, repeated install, interrupted rename, rejected corruption, dependency repair and scoped uninstall. Separate temporary Node archive verified and executed as v24.24.0 with npm 11.21.3. |
| Dependency and build checks | pip check passed, 38 Python pins checked and none flagged, npm audit reported zero findings. Wrangler 4.173.1 dry run and Windows keyring module load passed. Point-in-time results only. |
| [CI at e8608a9](https://github.com/RawsTourix/remote-mcp-gateway/actions/runs/49753839980) | Windows Server 2025 Python 3.12 and 3.13, Ubuntu 24.04 Python 3.12. Linux workerd 2026-12-10 passed 12 loopback TLS tests, including public CIMD through the SDK with mocked client metadata, owner approval, echo, revocation and background operations. Chromium consent check passed. See PR checks for later revisions. |
| Synthetic load | 211 tool calls in reference proportions plus a denied call, overlapping completions, structured error, 59 disconnects and 91 simulated status failures. Tested masking, terminal refusal, truncation, rotation and disk error. |

## Deployment boundary

Per account, the wizard reserves a new Worker and uses SQLite migrations
for Device and Authorization. The first-party client flow is restricted
to the [published ChatGPT metadata](https://chatgpt.com/oauth/client.json)
and [documented issuer identification](https://developers.openai.com/plugins/build/auth).
No provider account was accessed for these tests. Provider writes are test
doubles. The default path uses one setup command and a separate local
approval during client consent. WinGet installation on a Python-free desktop,
a real Wrangler login and live propagation still require owner acceptance.

The [Free limits](https://developers.cloudflare.com/workers/platform/limits/)
include 100,000 Worker requests per day and 10 ms CPU per HTTP request.
A successful setup verification uses two discovery reads, one identity
read, one socket upgrade and one probe before the first client exchange.
Each reconnect repeats identity, upgrade and probe. An authorized built-in
MCP request reaches the issuer and device objects. Active sessions retain
timers. Sessionless sockets can hibernate. [Durable Object quotas](https://developers.cloudflare.com/durable-objects/platform/pricing/)
are separate. These are request-path counts, not measured billing or CPU.
The installer never changes the account plan.

## Owner acceptance

1. Follow the Windows quick start from a new directory. Record prompts,
   confirm the intended account and inspect the two bindings and migrations.
2. Verify echo through the actual ChatGPT UI, refresh, disconnect and
   revoke. Exercise a separate supported client in its intended auth mode.
3. Check sleep and Wi-Fi recovery on hardware, cold wake latency, quota
   counters and Windows profile ACLs. Verify restart uses the same URL.
4. Before wider release, independently review OAuth and local permissions.
   Keep live testing echo-only until the owner accepts those boundaries.

The supported upgrade for Worker changes is side by side. Automatic
adoption of an unpaired deployment, in-place cloud mutation, arbitrary
shell access, a signed binary distribution and a stateless-only MCP
transport remain outside this candidate.
