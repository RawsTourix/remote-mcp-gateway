# Operating your own Cloudflare relay

The edge Worker authenticates before forwarding to the Durable Object named by
the device. That object rechecks authorization, owns the single outbound
agent socket and correlates concurrent HTTP requests with its replies. The
JavaScript module uses the runtime's native Fetch, Web Crypto, WebSocketPair
and Durable Object APIs. There is no npm application dependency, build step,
database of messages or extra hosting service. The Cloudflare account and the
deployed Worker can see both bearer credentials and message contents. Use
synthetic data first.

## Provisioning

Use the [guided deployment](deploy.md) for a new OAuth Worker and the
[migration guide](migration.md) for an existing deployment. The following
manual procedure is for static bearer devices.

1. Use an account you administer. Enable Workers and a workers.dev subdomain.
   Review Cloudflare's [Workers limits](https://developers.cloudflare.com/workers/platform/limits/)
   and [Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/).
   Use an independently verified installation of Wrangler 4 with support for
   the 2026-10-01 compatibility date or newer. Check its version, package
   provenance and dependency lock in your deployment environment. The separate wizard uses a temporary locked toolchain.
2. From the checkout, review `relay/wrangler.toml`. Set a unique Worker name
   if necessary. Keep the SQLite migration for Workers Free. In a private
   operator terminal run the following only when ready to publish.

   ```powershell
   cd relay
   wrangler --version
   wrangler login
   wrangler whoami
   wrangler deploy --dry-run
   wrangler deploy
   ```

   Check the destination account and origin. The Worker denies all access
   without valid credentials. Keep preview URLs, payload tracing, access
   logging of headers and request body capture disabled. Do not publish
   dev servers, configure forwarding redirects or use gradual deployments
   when changing keys.
3. In another terminal at the repository root, complete [local pairing](cli.md)
   using the exact HTTPS origin from deployment. For a single device, run
   this in the relay terminal with the default local profile.

   ```powershell
   Get-Content -Raw "$HOME/.remote-mcp-gateway/devices.json" | wrangler secret put DEVICES
   ```

   On POSIX use `wrangler secret put DEVICES < ~/.remote-mcp-gateway/devices.json`.
   The secret is one JSON object mapping device IDs to objects with distinct
   lowercase SHA-256 hex strings named `agent` and `client`. Replace the
   **entire** map when adding or removing devices. Unique random credentials
   are mandatory across all entries. A malformed digest or reused key disables
   the map. Keep the merged file private. Never upload plaintext keys.
4. Run the demo agent. Test with `python examples/smoke.py https://HOST/v1/lab-1/mcp`
   in the project root, replacing HOST and device ID. Check that unauthenticated
   requests fail with 401, a client bearer cannot establish an agent socket,
   stopping the agent gives 503, and restarting requires a fresh initialize.
   Only after these checks consider enabling other servers.

For emergency revocation, stop the agent locally if available and remove its
entry from the remote secret. With just one device, use
`wrangler secret delete DEVICES`. Wait for the new deployment to propagate,
verify 401 with the old credentials, revoke locally and rotate both keys.
Secret changes are deployment operations. Older versions and in-flight work
can remain active during propagation. Avoid rolling back to a version with
compromised credentials. Use a separate Worker and account for testing.

## Protocol and operational limits

* Send Bearer authorization on every request. Use HTTPS POST with
  `Content-Type: application/json` and `Accept: application/json, text/event-stream`
  at `/v1/DEVICE/mcp`. Browser Origins and URL parameters are rejected. GET
  returns 405. One JSON-RPC message per request, JSON responses and empty
  202 notification acknowledgments. No SSE event stream. Use interoperable
  JSON numbers (finite binary64, safe integers only) or encode exact data as
  strings. Duplicate JSON object keys are ambiguous and unsupported.
* Save the returned `Mcp-Session-Id` from initialize. Send it and the negotiated
  `Mcp-Protocol-Version` on subsequent requests. Send
  `notifications/initialized` before discovery. DELETE with the session
  header releases the device and tells the agent to tear down its manager.
  An idle session expires after 300 seconds. Unknown session gives 404.
  A second concurrent initialize or a repeated RPC ID gives 409. Sessions
  share one device principal. Use separate devices and OS identities for
  separate users. Credentials grant the entire configured policy.
* Limit 8 pending calls, 12 simultaneous body readers, 16,384 distinct
  request IDs per session (including initialize). On 429 reduce concurrency
  or close the session before reinitializing. The 1 MiB limit covers each
  UTF-8 envelope including JSON and base64. Oversized HTTP input gives 413.
  Allow smaller payloads for framing overhead. The hosting platform can
  buffer a WebSocket message before application validation. Apply account
  rate limits and monitor quotas.
* The agent upgrades GET `/v1/DEVICE/agent` over TLS. Each message contains
  a fresh UUID `id`, increasing integer `seq` starting at one, and `rpc`.
  The relay replaces request IDs with UUIDs, translates cancellation IDs,
  checks matching replies and restores client IDs. Timeout is 35 seconds
  (504, best-effort cancellation). Socket replacement, disconnect and
  eviction invalidate synchronous requests and session state. A lost response
  leaves the operation's outcome uncertain. Never blindly retry writes.
  Session deduplication cannot prevent fresh calls by a bearer holder or
  a malicious relay.

## Hibernation and budget

[Hibernation WebSockets](https://developers.cloudflare.com/durable-objects/best-practices/websockets/)
use ctx.acceptWebSocket. An attachment contains version, device ID, a
pairing digest, sequence number and an active bit. No payloads, bearer
tokens, OAuth identity strings, results or pending RPC IDs go into the
attachment. This Device path makes no application database writes. One socket is accepted per device.
The first send in a session marks the checkpoint active before forwarding.
The idle timer and pending response timers keep the object busy. DELETE or
five minutes idle releases the session and checkpoints after sending reset.
A restored object accepts exactly one sessionless socket with matching
device, namespace, sequence and current binding. Ambiguous, revoked or
active checkpoints disconnect. The agent must reconnect. No automatic
request retries. [Background records](tasks.md) remain on the agent only.

Using [Cloudflare pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/)
reviewed 2026-12-13, Free offers 13,000 GB-s and 100,000 object requests
per day. Compute at 128 MiB is approximately active seconds × 0.125 per
object. Continuous activity consumes 10,800 GB-s/day. A device with twelve
separate five-minute sessions, each followed by the entire five-minute
idle timeout, would account for about 900 GB-s/day plus setup and other
activity. Explicit DELETE at the end of each could reduce that to about
450. Idle eligibility matters more than the number of connected sockets.
Estimates exclude retries, other workloads and changes to pricing.

Allow one object request per HTTP call or upgrade plus roughly one per
20 incoming WebSocket data messages. Outbound messages and protocol pings
are exempt from that message count. Polling once per second all day is
86,400 HTTP calls plus roughly 4,320 reply equivalents before other work.
Workers request limits, issuer rate limits and CPU quotas apply separately.
Use slower polls and close idle sessions. No production billing was observed.
The [external issuer](oauth.md) changes the client verifier and requires
an additional Worker secret. See [Genesis III costs](genesis-iii.md) for the additional object in the built-in flow.

## What local tests cover

Run `node --test relay/worker.test.mjs relay/oauth.test.mjs relay/issuer.test.mjs` with Node 24. The Python integration
suite uses `tests/relay_fixture.py` and `relay/local.mjs` with synthetic keys,
loopback sockets and pipes to exercise the same JS authorization, session,
routing and response code. This substitutes the object directory and
WebSocket upgrade. It does not validate Cloudflare deployment, TLS, billing,
runtime scheduling, edge limits or availability. Never expose the fixture.

The additional [native workerd test](genesis-ii.md) exercises the actual
WebSocketPair, Durable Object namespace and Worker module under local TLS.
Its in-memory storage and temporary certificate are test-only.
