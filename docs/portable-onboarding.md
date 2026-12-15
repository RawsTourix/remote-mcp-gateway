# Genesis IV — portable deployment and enrollment requirements

Status: proposed architecture and release acceptance criteria, not implemented.
Motivation: an existing operator should be able to invite another user, and
a new GitHub visitor should be able to self-host without depending on the
original operator's account, service, domain or credentials.

## Required user journeys

| Journey | Target interactive entry point | Operator action |
| --- | --- | --- |
| Self-host | `remote-mcp-gateway setup` | Authenticate to own Cloudflare account, review deployment and confirm |
| Join existing infrastructure | `remote-mcp-gateway connect --relay https://gateway.example.org` | Accept enrollment invitation in the private prompt or browser |
| Resume paired device | `remote-mcp-gateway run` | None beyond normal local authorization policy |
| Add local MCP server | `remote-mcp-gateway add` | Review executable/HTTP endpoint, configuration and per-tool grants |

These are proposed interfaces, not working commands or a published package.
The installer should support a reviewed release and a trusted GitHub
checkout; evaluate a pinned Python distribution with a single Windows
entry point (optionally uvx after package publication). No implicit installs
of unreviewed servers, mutable scripts or network-origin packages.

A joining user must not need a Cloudflare account, npm, Wrangler, Cloudflare
API token, administrator credentials, manual verifier-map changes, or a new
Worker. A self-hosting operator will still need appropriate Cloudflare
account permissions and explicit approval of infrastructure creation.
Reuse existing deployment login where possible, without exporting it to
the enrollment agent. Provider tooling belongs only to the provisioning
path. No default RawsTourix relay and no dependence on its availability.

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

## Separate control and data planes

Reuse the Python local agent, policy engine, upstream SDK, transport and
per-device request routing where tests permit. Add a distinct enrollment
and lifecycle control plane, not another network protocol for MCP.

Proposed records (identifiers are server-generated and opaque):
- Host operator: admission and resource policy, invite management and abuse
  response. Its admin credential is separate from every device and client.
- Device owner: explicit enrollment, per-device authorization and revocation.
- Device: unique identity, owner binding, separate agent-key verifier,
  lifecycle and bounded resource budget.
- Invitation: issuer, purpose, expiry, intended permissions and one-time
  consumption. The invitation is not a tool-access credential.
- Client grant: bound owner/device, authorized client, resource, scope,
  expiry and revocation state.

The data plane must authorize and route by validated identity, never by an
untrusted device name or a client annotation. Select a per-device MCP
endpoint for the initial multi-user release rather than implementing a
cross-device tool aggregator. Preserve one principal per device session
and task isolation. Multiple users and devices coexist on a host without
sharing credentials or each other's catalog or data.

Use durable atomic state transitions for invitation consumption,
registration, revocation and uniqueness. Default to closed enrollment;
an operator may issue a short-lived, single-use invitation with a bounded
device allocation. Open public enrollment is out of scope until dedicated
abuse controls and resource accounting are independently reviewed.
Authenticate administrative issuance, expire/reject replayed invitations,
and keep invitation secrets out of process arguments, URLs, logs and
diagnostics. Prompt privately or use a reviewed browser flow. The local
agent generates its own pairing credential and retains it in the OS-bound
vault. Enrolling a device must never implicitly authorize tool calls.
Recovery and revocation must be scoped and must not affect other tenants.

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

The shared host operator and Cloudflare can see plaintext in the current
transport. Logical tenant isolation is not end-to-end encryption and
does not protect against a malicious hosting operator. Disclose this
before enrollment; users needing independence or stronger trust
boundaries should self-host. Do not present shared hosting as guaranteed
free or unlimited. Apply per-owner/device quotas, admission budgets and
host-level emergency controls. No desktop or shell permissions by default.

## Operator observability

The [logging and diagnostics requirements](logging.md) apply throughout
installation, enrollment, normal operation and recovery. Default console
output must be actionable and safe; no payloads or secrets at any level.
Include logging acceptance tests in the release gates.

## Release gates

1. Verify the single-owner simplified setup and live ChatGPT echo before
   expanding its authorization boundary. PR #7 is a candidate, not an
   acceptance result.
2. Implement a local mocked multi-user registry and authenticated enrollment
   with isolated test data, atomic invite redemption and scoped revocation.
   Independently review the threat model and migration design.
3. Demonstrate two owners and at least two devices on one isolated native
   Worker. Cross-owner catalog, calls, task results, sessions, credential
   reuse, stale grants and forged routing must fail. Exercise races,
   expiry, storage failure, retries, quotas and reconnect.
4. Install a clean Windows client without Node/npm or Cloudflare login,
   enroll it with an invitation, link a local synthetic MCP server, restart
   without reenrollment, revoke one device and verify the other stays
   connected. Count commands and human interactions. Test Linux where
   supported, with no production account or real credentials in CI.
5. Demonstrate self-hosting in a separate owner-approved test Cloudflare
   account, custom origin and compatible existing Worker; verify that a
   wrong origin/version or existing unrelated Worker fails safely.
6. Verify live ChatGPT and at least one independent supported MCP client
   using only synthetic tools. Publish reproducible, reviewed release
   artifacts and a short public quick start only after these gates pass.

Do not claim one-command shared enrollment, multi-user support, a public
package or production readiness before acceptance evidence exists.
