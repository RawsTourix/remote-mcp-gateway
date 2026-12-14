# Built-in authorization for a private gateway

Use the [ChatGPT guide](chatgpt.md) for setup. This implementation targets
one owner and one predefined confidential client on one HTTPS origin.
One device has exactly one mode. A second owner needs a separate Worker,
profile and upstream security context. No OIDC user directory, social login,
DCR, CIMD, implicit flow, anonymous fallback, wildcard callback or JWT.
The operator trusts the Worker, its host, the OAuth client and the local
account. This is a constrained OAuth profile pending independent review.

## Protocol

1. A 401 Bearer challenge points to path-specific
   [protected resource metadata](https://www.rfc-editor.org/rfc/rfc9728).
   The issuer is the exact configured HTTPS origin. Its
   [authorization metadata](https://www.rfc-editor.org/rfc/rfc8414)
   advertises the endpoints, S256 and client_secret_basic.
2. GET /authorize requires response_type=code, the configured client_id,
   exact redirect_uri, state, scope gateway:access, S256 code challenge
   and the full MCP URL as [resource](https://www.rfc-editor.org/rfc/rfc8707).
   Errors stay local before approval. Only canonical HTTPS callbacks
   with a path and no userinfo, fragment, wildcard, dot segments or
   response parameter collisions are provisioned by the CLI.
3. The consent page has no scripts or third-party content. A Secure,
   HttpOnly, SameSite=Strict host cookie and hidden CSRF token bind the
   browser transaction. The owner checks the origin, client, device and
   requested powers. The paired console obtains a single 128-bit proof
   for that request ID via POST /owner/code with the independent agent
   key. POST /consent requires the issuer Origin, cookie and CSRF token.
   Explicit approval consumes the proof. Denial returns access_denied.
   Both responses include state and [iss](https://www.rfc-editor.org/rfc/rfc9207).
   Never type a request ID from another person or enter proof on another site.
4. POST /token requires form encoding and Basic authentication. The client
   secret, code and verifier must match. Both authorization and code exchange
   require the same resource. The verifier uses [PKCE S256](https://www.rfc-editor.org/rfc/rfc7636).
   The access token is opaque, randomly generated and accepted only by the
   exact registration, origin and resource that issued it. The Worker calls
   the private Authorization binding on every authenticated MCP request.
   The public router never exposes /check. Internal headers are reserved.
5. Refresh exchanges rotate both tokens, retaining grant identity. Without a
   resource parameter refresh remains bound to the original resource.
   An explicit resource or scope must match. The previous access token
   stops working immediately. Code or refresh replay against the active
   grant invalidates it. Clients must serialize refresh and relink after
   ambiguous exchanges. No grace period. A successful new code exchange
   replaces the sole active grant.
6. Use authenticated POST /revoke with a current token
   ([RFC 7009](https://www.rfc-editor.org/rfc/rfc7009)) or
   `gateway.cmd connect revoke --home DIR` to clear the grant, pending
   approvals and outstanding code using the paired agent key. The latter
   works with the agent stopped. Disconnecting the client alone may not
   revoke credentials. Stop local work separately. A request already
   authorized may finish, and side effects cannot be recalled.

## Storage and abuse limits

* SHA-256 verifiers for independent 256-bit random agent and client secrets
  live in the DEVICES secret. The client ID is public. Access, refresh and
  authorization codes each use 256 random bits. Web Crypto supplies the
  CSPRNG and SHA-256. Server-side state includes digests, PKCE challenges,
  opaque client state for redirection, deadlines, counters and grant identity.
  No tool data. Keep secrets and personal information out of OAuth state.
* One bounded record per issuer, keyed internally by the pairing and
  registration fingerprint. Up to 24 pending transactions (five minutes),
  one code (60 seconds), one grant (seven days, at most 1,000 rotations)
  and one access token (at most 15 minutes). Expiry is checked on use.
  A Durable Object alarm prunes expired records. Delivery delays, platform
  backups and recovery can extend physical retention. Never roll back
  authorization storage to resurrect old credentials.
* One object serializes transitions using blockConcurrencyWhile and
  persists the complete change before returning. Network bodies are parsed
  outside this section. Form input is limited to 8 KiB and five seconds.
  Duplicate fields fail closed. Fixed one-minute windows allow 12
  authorization requests and 30 per other form endpoint, with separate
  capacity for authenticated owner actions. The access check is read-only.
  These controls do not prevent distributed quota exhaustion. Monitor
  the edge and add account-level protections appropriate to the plan.
* The agent key proves control of a paired profile, not human presence or
  a verified ChatGPT account identity. No biometric or second-factor claim.
  A browser-only code would lack this trust anchor. Cloudflare Access can
  introduce a second identity provider and interactive redirects ahead of
  machine endpoints. Local pairing keeps this flow independent of that layer.

## Library decision

Reviewed [Cloudflare workers-oauth-provider](https://github.com/cloudflare/workers-oauth-provider)
1.4.2 from npm. The tarball matched the published SHA-512, MIT license,
no runtime dependencies and zero advisories reported by npm audit for the
isolated candidate lock at review. The distribution provides standard OAuth
parsing, helper-managed clients and grants. Its default OAUTH_KV backend
uses separate reads and writes. [Workers KV](https://developers.cloudflare.com/kv/concepts/how-kv-works/)
is eventually consistent. The reviewed code also recognizes
previousRefreshTokenId during exchange. This conflicts with the required
strict single-use and concurrent replay behavior of this profile. A KV
emulator would need to reproduce TTL, listing, grant and revocation
semantics inside another transaction layer and override refresh behavior.

We retained the existing external issuer option for operators preferring
an independent provider. The built-in choice uses a small, purpose-specific
state machine on SQLite Durable Objects and platform primitives. The tradeoff
is responsibility for protocol correctness and security maintenance. Revisit
upstream support for strict rotation and transactional storage before expanding
the profile. Review against [OAuth security BCP](https://www.rfc-editor.org/rfc/rfc9700),
[MCP authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
and [OpenAI authentication](https://developers.openai.com/plugins/build/auth).
No general conformance or third-party audit is claimed.

## Restricted ChatGPT CIMD candidate

A separate opt-in built-in registration supports only the documented stable
`https://chatgpt.com/oauth/client.json` client and exact
`https://chatgpt.com/connector_platform_oauth_redirect` callback.
No DCR, user-supplied URL resolution, redirects, JWT assertions or secret
distribution. The fixed HTTPS metadata document is fetched with a four-second
deadline and 32 KiB bound, validated for identity, redirect and support for
`none`, and coalesced/cached for at most 60 seconds (failures for 10 seconds).
No stale-on-error and no access-token validation cache. The document is
not fetched for a different client ID or callback. The code and refresh
requests must identify the same client without Basic or assertion
credentials. PKCE, paired owner proof, exact resource, scope, deadlines,
rotation, revocation and local policy remain mandatory. The public client
ID is not proof that a caller is OpenAI; authorization is still based on
the user's approval and token possession. See
[OpenAI CIMD documentation](https://developers.openai.com/plugins/build/auth).
No production document fetch or live ChatGPT exchange has been verified
by the isolated regression tests. Echo-only trial pending review.
