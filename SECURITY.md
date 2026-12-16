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

## Genesis II review

The review followed individual requests from public routing through the
agent, approval, SDK and process boundaries. Tests use synthetic inputs.
This internal review does not replace an independent external assessment.

| Finding | Change and evidence | Remaining boundary |
| --- | --- | --- |
| A tool-name grant authorizes every argument | Optional closed, typed [contracts](docs/upstream.md) before dispatch and after startup. Negative checks in test_policy | Legacy string rules remain broad. No trust in schemas or annotations. |
| Path or executable identity can change | Optional digest, Windows local .exe, link and hardlink checks, POSIX directory descriptors in native provider. Link-swap tests in test_native | Generic upstreams reopen path strings. Require private, stable directories and installation ACLs. |
| Reuse of an operation ID across identities | Random task IDs, binding derived from device and credentials, owner switch cancels and clears, no PID fallback. Tests in test_tasks and worker.test | Compromised relay can forge the binding. Principal rotation may leave offline work running until local intervention or expiry. |
| A socket reset can lose deduplication state | Hibernation stores only an idle checkpoint. Active or malformed restoration closes the link. No request queue replay. | No exactly-once guarantee. A new request ID can repeat an effect. |
| Identity substitution via redirects, token reuse or spoofed headers | OAuth mode checks issuer, subject, client, audience, times and scope for each request. Reserved headers rejected and tokens stripped. Mock issuer and negative tests. | Trusted issuer and hosting operator see sensitive data. Token revocation cannot revoke already dispatched work. |
| Arbitrary subprocess and desktop control expose approvals | Native children run fixed Python profiles with restricted environment and owned handles. One-use interactive challenge remains mandatory on ask. | A same-desktop controller or shell can read or act on the prompt. Block those tools or isolate the console on a separate trust boundary. |
| Malicious responses and prompt injection | Bounded retained task data, numeric progress only, escaped confirmation, no automatic command extraction or result execution. | MCP content and media can contain instructions, secrets or deceptive metadata. No universal sanitization or upstream memory ceiling. |

### Windows deployment review

Use a separate non-admin service identity and restrictive ACLs on the
checkout, vault, allowed data and executables. DPAPI protects that identity's
stored key, not its active process. [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
can group descendants and impose memory, CPU and lifetime limits. A future
launcher should assign a suspended process before resuming it, forbid
breakaway where appropriate and test nested jobs and kill-on-close.
Genesis II makes no Job Object containment claim. Use a dedicated VM or
[Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/)
with networking and mapped folders reviewed for untrusted workloads.
A resource limit, ACL or directory check alone does not provide isolation.
Do not give an upstream access to the account that approves it. Explicitly
review forwarded arguments, result content and environment. The local CLI
can display arguments in a private terminal and SDK content can contain
private paths. Do not pass secrets as arguments.

## Genesis III trust boundaries

Read the [single-owner issuer model](docs/issuer.md). The holder of the
paired device key is the owner. The OAuth client secret authenticates
the registered application. Access tokens authorize requests within the
approved grant. A stolen agent key permits impersonation and owner approval.
Stop the agent and remove that device from the live verifier map immediately
if compromised. Revoke the grant and replace all exposed credentials before
restoring service. A leaked deployment login requires Cloudflare account
remediation. Local forget, uninstall and stopping the process do not revoke
remote grants. Never restore a compromised verifier from backup.

Use a private checkout, interpreter, Node installation and user account.
Offline wheels still require approved digests. The deployment CLI downloads
a locked npm toolchain that runs with your privileges. Disable recording
and inspect the issuer, client and browser before exchanging proof.
Cloudflare, browser history, backups and authorization redirects are
sensitive. Never paste a callback response, OAuth code, client secret or
diagnostic network trace in chat. Denial of service and phishing remain
possible. This limited OAuth implementation needs independent review before
enabling sensitive tools. No independent certification is claimed.

## Restricted CIMD trial

The alternative ChatGPT public-client mode has no client secret. It does not
authenticate the client application cryptographically. Only a fixed HTTPS
metadata document and exact stable callback are accepted; no generic
outbound URL fetch is introduced. Owner proof, PKCE, exact resource, token
rotation and local deny-by-default policy remain mandatory. Use only
synthetic echo until independent review and live client verification.
Metadata availability and public authorization traffic can consume quotas.

## Genesis IV operational boundary

The Windows profile uses user DPAPI for credentials and inherited private
ACLs for settings and events. Use a private user directory. The Wrangler
session is separate from the device key. Credential Manager can reuse the
same wrapping key as Wrangler's default profile. A malicious program running
as this user can access user files, including credentials. Neither pinning
an executable nor server grants provide OS isolation.

[Full inspection](docs/logging.md) is local, temporary and sensitive.
Local consent prompts can display arguments. Keep approval and inspection
out of recordings. The [identity check](docs/architecture.md) depends on
trusted TLS and control of the account, DNS and relay. A hostile relay
can observe or fabricate requests within local policy. Do not grant broad
tools. Revoke OAuth before removing a device or uninstalling locally.
