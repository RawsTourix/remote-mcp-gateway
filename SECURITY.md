# Security and threat model

This is a review candidate for one operator per device. Start with synthetic
echo data in an isolated environment. Report issues privately via GitHub
private vulnerability reporting if enabled, or arrange a private channel
with the maintainer. Do not post credentials, raw traces or desktop captures.

| Threat | Enforced control | Residual risk |
| --- | --- | --- |
| Remote impersonation | Separate 256-bit bearer secrets, SHA-256 verifiers, HTTPS/WSS, origin binding, redirects rejected, no credentials in URLs | A stolen bearer remains usable until rotation. A device ID is public. |
| Session mix-up or replay | Device-specific object, single active session, random session ID and request UUID, per-session ID deduplication, socket sequence and fresh manager | No durable exactly-once delivery. An authorized holder or compromised relay can issue new IDs. |
| Malicious client or relay | Exact local allowlist per alias, explicit ask or allow, no inherited annotation grants, fresh confirmation challenge, denied unknown methods | Relay sees plaintext and can forge calls. Automatic grants permit all arguments. Human approval can be socially engineered. |
| Malicious MCP server | Explicit executable or loopback endpoint, limited inherited environment, no credential passthrough, restricted advertised fields, no remote schema lookup in gateway | The server runs with local OS privileges. It can lie, leak data, inject instructions, read local files or exhaust resources. Another process could own a loopback port. |
| Overload and disconnect | 1 MiB envelopes, bounded concurrency and ID sets, deadlines, reconnect jitter, no call retries | Hosting quotas, SDK input buffers and noncooperative children remain exposed. Cancellation cannot reverse side effects. |
| Local disclosure | Windows DPAPI CurrentUser, POSIX private directory and file modes, console-only pairing, suppressed SDK logs, generic errors | POSIX files contain plaintext. Same-user processes, administrators, terminal recording, crash dumps and desktop capture remain threats. |

## Operator boundary

Keep configuration, working directory, interpreter, PATH and server binaries
under exclusive control. Config edits authorize code execution. Use an
unprivileged OS user, dedicated VM or sandbox with appropriate ACLs, resource
limits and egress controls. Grant only the required data. The gateway has
no OS sandbox. It cannot enforce the semantics of an arbitrary tool. Never
give a desktop automation tool control of the approval console. A screenshot
can disclose secrets. Review tool descriptions, schemas, text, media and
embedded links as untrusted. Client-side prompt injection protections matter.

TLS terminates at Cloudflare. The relay sees bearer headers, user requests,
schemas, results and metadata, even though the application does not persist
message bodies. A server-side hash store does not hide bearer headers from
the running service. Transparent E2EE would require a cooperating client
encrypting before the Worker and authenticating the agent. Generic MCP
clients here send ordinary JSON. If the hosting operator must not see data,
do not use this transport for it.

## Incident response

Stop the process, remove the device from the deployed DEVICES map, invalidate
local pairing with `python -m gateway.cli revoke`, and verify old credentials
are rejected. Inspect local application state before any retry. Rotate both
credentials after resolving the cause. Rebuild an affected machine if the
local account is compromised. Deployment propagation and ongoing operations
can delay containment. See [relay operations](docs/relay.md) and
[dependency review](docs/dependencies.md).
