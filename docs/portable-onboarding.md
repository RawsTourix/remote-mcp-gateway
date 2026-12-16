# Genesis IV — portable deployment and enrollment requirements

This document records design targets and owner acceptance gates.
See [current commands and measured coverage](genesis-iv.md).
Owner decision: distribute the software, not a hosted service. Each user
deploys and controls their own Worker in their own Cloudflare account.
No default relay, public enrollment, cross-owner hosting or shared tenancy.
The project's maintainer does not provision infrastructure for other users.

## Required user journeys

| Journey | Target interactive entry point | Operator action |
| --- | --- | --- |
| First installation | `.\setup.cmd` | Authenticate to own Cloudflare account, review deployment and confirm |
| Reuse own compatible Worker | Setup/select existing deployment | Verify account, ownership, compatibility and intended changes |
| Resume paired device | `.\gateway.cmd run` | None beyond normal local authorization policy |
| Add local MCP server | `.\gateway.cmd add ALIAS` | Review executable/HTTP endpoint, configuration and per-tool grants |

The commands above use the Windows checkout. No package publication is implied.
Support a reviewed release and trusted GitHub checkout; evaluate a pinned
Python distribution and single Windows entry point (optionally uvx after
publication). No implicit installs of unreviewed servers, mutable scripts
or network-origin packages. Provider tooling is internal to provisioning,
not required on subsequent starts. Use the isolated provider login when
appropriate, never exporting it to the runtime agent.

## Self-hosting installer experience

One user-facing installation command should drive the full first-run
workflow, including the provider adapter. The target interface is a
reviewed release entry point, not a currently published command.

1. Detect supported OS/runtime and install verified dependencies in an
   isolated environment. Stage pinned Wrangler only in self-host mode.
2. Check an existing isolated deployment login. If required, initiate
   Wrangler's official Cloudflare OAuth flow in the browser. Do not ask
   for passwords or manually copied access tokens. Evaluate device-flow
   login as a fallback only with a verified supported Wrangler version.
3. Discover authorized accounts and workers.dev availability. Select an
   account only when ambiguous; show the proposed Worker name, origin,
   resources and expected changes before the owner confirms deployment.
4. Deploy the compatible relay with required Durable Object bindings,
   secure settings and authorization metadata. Generate distinct device
   credentials locally, store them in the OS-bound vault and enroll the
   first device. Keep provider credentials separate from the runtime agent.
5. Verify discovery, authenticated outbound transport and device readiness.
   Initially expose only synthetic echo. Show truthful progress, safe
   errors and explicit recovery instructions for interrupted phases.
6. Print the exact remote MCP URL, suggested display name, authentication
   mode and concise client-specific linking instructions. Offer automatic
   OAuth discovery and CIMD for compatible ChatGPT clients. Never print
   device keys or provider tokens. Require explicit local authorization
   of client access; do not claim automatic ChatGPT app creation.

A successful first run should require no separate manually issued npm,
Wrangler, JSON, verifier-map or OAuth secret commands in the supported
happy path. Browser/account consent and the client's required connection
and authorization UI remain user actions. A failed step must not leave
the user guessing what to do next, and an ambiguous cloud write must
not be blindly retried. Reuse the installed environment and the paired
profile on subsequent starts without redeploying.

The infrastructure belongs exclusively to its deploying user. The initial
device is registered within that deployment. Additional devices owned by
the same user may be considered later, if useful, without introducing a
public enrollment service or another user's account. Local MCP server
configuration and permissions remain separate; pairing does not authorize
arbitrary local tools.

References: [Wrangler general commands](https://developers.cloudflare.com/workers/wrangler/commands/general/),
[Worker deployment](https://developers.cloudflare.com/workers/wrangler/commands/workers/),
[ChatGPT MCP authentication](https://developers.openai.com/plugins/build/auth).
Live provider and client compatibility must be verified before release.

## Portability and infrastructure contract

Accept any explicitly chosen HTTPS origin running a compatible Remote MCP
Gateway relay, including workers.dev and an operator-configured custom
domain. An unrelated Worker cannot implement the gateway merely by being
named in configuration. Define and test an authenticated/versioned
enrollment contract and bounded, non-sensitive discovery of relay features.
Do not send a credential to an unverified origin, follow redirects, or
silently choose another relay. Unsupported versions or missing capability
must fail clearly without modifying the existing profile.

Deploy into arbitrary authorized Cloudflare accounts and operator-chosen
Worker names; do not overwrite existing unrelated code or bindings.
An existing compatible deployment can be selected rather than recreated.
Preserve explicit checks of account, origin, code version, bindings,
ownership, deployment plan and ambiguous-write recovery. In-place upgrades
require a reviewed migration and operator approval. No automatic deletion
of existing Workers or replacement of account secrets.

## Minimal single-owner architecture

Reuse the existing Python agent, policy engine, SDK, outbound WSS transport,
per-device routing and single-owner authorization where tests permit.
Review rather than rewrite components unnecessarily. Separate provisioning
from normal runtime and upstream permissions. No centralized account
directory, invitations, multi-tenant control plane, public registration
or shared quota accounting is required for Genesis IV.

Keep distinct deployment credentials, agent credentials and MCP client
grants. Bind each to its intended origin and role. Each installation uses
an independent verifier map and local vault. Registration and revocation
must be atomic where state is shared, and local policy remains deny by
default. Preserve request/session/task isolation, explicit consent and
recovery after connection loss. Support more than one local upstream
without requiring a new Worker. Multi-device ownership and multi-client
access are separate optional enhancements; do not assume either is needed
for the initial release.

## Client and upstream integration

After enrollment print the exact MCP endpoint and provide the shortest
supported client setup. Prefer verified automatic OAuth discovery and
client registration where the client supports it. ChatGPT CIMD candidate
is specific to ChatGPT; preserve bearer and external OAuth modes for
other clients as appropriate. Do not assume every client supports CIMD
or identical callbacks. Browser/consent steps and manual connector
creation remain where the client requires them. Never disable authentication
or weaken callback/PKCE/owner checks to simplify setup.

Expose a simple local interactive add flow for stdio and supported HTTP
upstreams. Offer explicit, reviewed import from an existing MCP config.
Resolve executable identity and pin it, show arguments and origin, keep
secrets in the appropriate local storage, and deny tools by default.
Import must not start a process, install an arbitrary package, export an
environment or grant tools. Enable only selected tools after local review.
Retain the distinction between a local MCP server, the relay origin and
the remote MCP endpoint.

## Trust and cost

Target Cloudflare Workers Free with SQLite-backed Durable Objects, no
mandatory subscription or maintainer-hosted service. Free is subject to
account-wide request, CPU, Durable Object compute and storage quotas;
exceeding quotas can interrupt service. Do not automatically enable a
paid plan. Verify idle WebSocket hibernation, realistic tool call traffic,
reconnection and authorization overhead; report measured consumption and
limits rather than promising unlimited free usage. See
[Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/)
and [Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/).

Cloudflare can see plaintext in the current transport. Self-hosting avoids
trusting a separate gateway operator, but does not provide end-to-end
encryption. No desktop or shell permissions by default.

## Operator observability

The [logging and diagnostics requirements](logging.md) apply throughout
installation, enrollment, normal operation and recovery. Default console
output must be actionable and safe. Only explicit local `--debug-full`
may display tool arguments and results; normal logs, diagnostic exports
and relay logs exclude payloads, and gateway credentials are never logged.
Include logging acceptance tests in the release gates.

## Additional lifecycle regression cases

Exercise stale PATH after runtime installation, missing/incompatible runtime,
download or integrity-check failure, interrupted setup, locked dependency
cache, and concurrent launches. Keep installer changes isolated, avoid
elevating the normal agent, and reuse a verified environment without a
network dependency on routine startup.

Check suspend/resume, Wi-Fi loss, half-open connections and authentication
rotation during shutdown. Do not change OS sleep settings automatically;
explain that the computer and agent must be available for remote calls.
Verify a harmless end-to-end tool round trip rather than equating a
heartbeat with readiness. Bound output buffers, validate explicit write
intent for native modifications and keep operational errors distinct from
local policy denials and client-side restrictions. Use the current
single-owner architecture; these are regression cases, not new services.
See [Desktop Commander lifecycle evidence](research/desktop-commander.md#additional-lifecycle-and-diagnostics-evidence).

## Release gates

1. Review the single-owner implementation and candidate PR #7, verify
   automatic discovery, live ChatGPT echo, and refresh/revocation.
2. Demonstrate a clean Windows first run with one installation command,
   automatic dependency handling, official Cloudflare browser login,
   explicit deployment consent and a verified ready MCP endpoint.
   Count manual actions. Test recoverable failures and safe ambiguous-write
   handling. No real credentials in CI.
3. Demonstrate independent deployments in two authorized test accounts or
   equivalent isolated fixtures; verify that keys, grants and requests
   cannot cross deployments. Verify arbitrary compatible origins, and
   refuse wrong account, incompatible version and unrelated existing Worker.
4. Exercise adding a synthetic stdio/HTTP upstream, denied and allowed
   tools, restart without redeployment, repair, upgrade and explicit
   revocation/uninstall. Include logging and secret-canary acceptance tests.
5. Measure operation against Free plan quotas and verify no paid resources
   are enabled without explicit user action. Test idle hibernation,
   reconnect, deadlines and large results.
6. Verify actual ChatGPT and an independent supported MCP client, complete
   security review and publish reproducible distribution and short public
   quick start only after acceptance evidence exists.

No public hosted service or multi-owner enrollment is a release goal.
Do not claim one-command setup, unlimited free usage or production
readiness before acceptance evidence exists.
