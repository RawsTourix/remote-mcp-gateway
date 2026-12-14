# External OAuth resource server

This guide applies only to external introspection. For the self-contained
issuer used in the wizard, see [built-in OAuth](issuer.md).

Use this instead of a static client bearer for a device whose client
supports OAuth. The agent still pairs locally, independently of client
login. The Worker is a [protected resource](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).
It relies on an external standards-based authorization server for login,
consent, code issuance, PKCE S256, refresh and revocation. It implements
[RFC 9728 metadata](https://www.rfc-editor.org/rfc/rfc9728) and
[RFC 7662 token introspection](https://www.rfc-editor.org/rfc/rfc7662).
No gateway-issued access tokens, proprietary signatures or public client
registration endpoints are included in this mode.

## Provision one operator

1. Start on a dedicated deployment with echo only. Select an issuer with
   HTTPS authorization-server metadata, authorization code and PKCE.
   Register the exact callback shown by the client. If the client supports
   pre-registration, configure its assigned client ID and secret in the
   client. Configure an independent confidential resource-server identity
   for introspection via client_secret_basic. Never share this identity
   with ChatGPT. Use an introspection endpoint on the issuer's origin.
2. Configure the issuer to grant gateway:access only to the intended user,
   for the exact resource https://gateway.example.org/v1/demo/mcp (replace
   host and device). Require the resource indicator. Confirm the issuer
   returns active=true, the exact iss, sub, client_id, token_type Bearer,
   exp in Unix seconds, space-separated scope and aud equal to the resource
   or a singleton array. Optional iat and nbf must be current or past.
   Sender-constrained tokens and multi-audience tokens are rejected.
   Provider defaults may need custom claim mapping. Use a provider that
   distinguishes access tokens from refresh tokens at introspection.
3. Using a private secret manager, provision the **OAUTH** Worker secret
   with this shape. Replace every placeholder. Use the exact origin without
   a trailing slash. Keep credentials out of files in the checkout and
   shell arguments. Use Wrangler secret put from the relay directory with
   hidden input or secure stdin.

   ```json
   {
     "origin": "https://gateway.example.org",
     "issuer": "https://issuer.example.org",
     "endpoint": "https://issuer.example.org/introspect",
     "rsId": "RESOURCE_SERVER_ID",
     "secret": "RESOURCE_SERVER_SECRET"
   }
   ```

4. Pair using the CLI. Keep only the agent verifier from devices.json for
   this device. Replace the client verifier with oauth in the deployed
   **DEVICES** secret. Preserve other device entries. The locally generated
   client token is unused in this mode. Do not provide both client and oauth.

   ```json
   {"demo": {"agent": "AGENT_SHA256_HEX", "oauth": {"subject": "USER_SUB", "clientId": "MCP_CLIENT_ID"}}}
   ```

5. Start the agent. GET /.well-known/oauth-protected-resource/v1/demo/mcp
   on that origin should publish only the intended resource, issuer,
   scope and bearer method. POST without a token should give 401 and a
   WWW-Authenticate challenge. Use the client's OAuth login. Confirm
   discovery and echo, then revoke at the issuer. An inactive token must
   give 401 immediately after issuer enforcement. Also test wrong audience,
   wrong account, missing scope and blocked introspection. Remove the
   device and stop locally for incident containment.

The Worker introspects every authenticated request. No token cache.
A four-second timeout, non-200 status, redirect, malformed JSON or response
above 32 KiB fails closed. Only the configured issuer sees the client
token beyond the Worker. OAuth client headers are stripped before internal
routing. Use no body logging at the issuer. Additional network latency and
issuer availability matter. Issuer configuration changes rotate task
ownership. The relay can still read requests and forge actions.

## Evidence

Node negative tests exercise invalid authorities, reserved credentials,
audience, scope, principal, time, revocation, invalid responses and redirects.
Native workerd uses a local mock issuer as globalOutbound and a temporary
certificate. The official MCP SDK completed echo over TLS with introspection
and a revoked token was rejected. An actual browser login, code exchange,
real issuer configuration, refresh and ChatGPT plugin registration remain
untested. See [client setup](clients.md).
