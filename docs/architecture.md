# Architecture and protocol decisions

## Request path

1. A private operator creates separate random client and agent keys. The
   self-managed relay receives their verifiers or a pinned [OAuth principal](oauth.md) for the client. The Python agent establishes
   an outbound WSS connection to its exact paired origin and device.
2. A client POSTs an authenticated initialize message to the HTTPS Worker.
   It validates the role and device before paying for object routing. One
   SQLite-class Durable Object per device rechecks the request and assigns
   an ephemeral session. The agent negotiates capabilities and owns a fresh
   manager. Only one principal and session may use a device at a time.
3. After notifications/initialized, discovery merges permitted entries from
   upstreams. Each alias has a long-lived asyncio task owning the SDK context,
   a startup lock and a shared readiness future. This keeps AnyIO cancel
   scopes in the entering task and lets several requests use a session.
   Missing upstreams can yield a partial catalog. A direct call is checked
   against policy independently of discovery.
4. The object maps client IDs to UUIDs. The agent checks socket sequence,
   method and policy. It asks the local operator when required, then sends
   only the approved method arguments through the official SDK. Responses
   travel back by UUID. Text, structured data and base64 content stay in JSON.
   Tool descriptions and schemas are upstream data. Resource addresses use
   a reversible namespace. No agent key is sent to an upstream.
5. Cancellation maps the client request ID to the corresponding agent task
   and then to the SDK call. DELETE, session expiry or disconnect ends the
   synchronous manager. [Explicit background calls](tasks.md) use separate
   managers and a process-local store. The same principal can ask for
   retained results after reinitialization. No queue is replayed. An HTTP
   service or files may retain independent state.

## Compatibility choices

The network profile follows [2025-11-25 Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
with JSON responses and 405 for optional GET streaming. The handshake also
recognizes 2025-06-18 and 2025-03-26 for the common method subset. The
gateway offers 2025-11-25 for unknown initialize versions. Only the 2025-11-25
SDK path was exercised end to end. This is a tools/resources subset with
static or introspected authorization and optional 2025 tasks. It does not
implement server requests, subscriptions, SSE replay or the full 2026 protocol.

The [2026-07-28 changes](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
remove session IDs and initialization. The pinned [Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0)
uses the sessionful profile. Requiring that handshake binds local process
lifetimes, cancellation and deduplication to the same session. A stateless-only
client needs a separate implementation. Never silently skip the handshake.

The Worker uses native JavaScript Fetch, WebSocketPair and Durable Objects.
This avoids a Python compatibility layer at the edge and an application npm
tree. Python handles all local policy and process management. WSS frames
are a private relay envelope described in [relay.md](relay.md). Public clients
use MCP. The Worker is self-deployed on a managed platform. There is no
independent production server for a bare Linux host in this release.

## Prior art and audit decisions

[Desktop Commander](https://github.com/wonderwhy-er/DesktopCommanderMCP)
is an upstream. [Private Desktop MCP](https://github.com/KFCheems/private-desktop-mcp)
shows the outbound bridge topology. The [fork audit](https://github.com/RawsTourix/private-desktop-mcp/pull/1)
reported an inconsistent lock, audit findings, binary provenance and
credential/consent concerns. This implementation imports no fork code or
lockfiles. It uses operator-selected binaries, verified Python wheels,
per-role random keys and explicit local grants. It omits mesh discovery,
automatic installation, background updates and a default remote origin.
The [personal plugin](https://github.com/RawsTourix/chatgpt-remote-plugin)
relies on an existing connection. See [client constraints](clients.md).

## Single-owner built-in authorization

The wizard provisions a second, SQLite-backed Authorization object per
issuer device. The edge serves metadata, isolates the private check route
and forwards only validated principals to Device. Authorization serializes
state transitions after bounded form parsing. It has no access to tool
results. Device owns the WSS connection and the MCP session. A random
grant identity binds that session and agent-side task records. Refresh
preserves identity. A fresh grant resets the old session on the next
authorized call and rebinding clears the previous task set. No device
key, access token, client secret or OAuth state reaches a tool.

The [issuer decision](issuer.md) explains the constrained registration,
local approval and replay rules. The original static bearer and external
introspection branches remain independent choices per device. The
[deployment wizard](deploy.md) runs separately from the foreground agent.
The installer needs neither Cloudflare credentials nor an active endpoint.

## Independent deployment and readiness

Each installation owns one relay. The default CIMD registration contains
a pinned ChatGPT client ID, callback and issuer, with no shared client secret.
Setup closes its temporary Wrangler workspace before starting the agent.
The runtime does not load the deployment credential. Both run under the
same OS identity.

For Genesis IV CIMD, GET /v1/DEVICE/identity accepts a fresh 128-bit hex
X-Gateway-Challenge. The Worker requires both bindings and the exact origin.
The SHA-256 response covers a compact JSON array containing gateway-iv-1,
origin, device, challenge, agent verifier and ordered registration object.
The local agent compares it before sending credentials. This checks shared
configuration over authenticated TLS. It cannot attest to hostile code
running under the owner's Cloudflare account.

After WSS authentication the agent POSTs /v1/DEVICE/probe with a second
challenge and the agent credential. Device requires an idle socket and
sends a reserved RPC. The agent accepts only the one expected nonce,
runs the bundled demo in a separate SDK manager and verifies structured
echo. No user alias, tools, session or retained task can be selected through
this route. A normal MCP client cannot send gateway/ methods. Readiness
covers that round trip. OAuth client authorization and each user server
remain separate checks. See [verification](genesis-iv.md).
