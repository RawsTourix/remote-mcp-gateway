# Connect a private ChatGPT plugin

Start with [CIMD setup](#simplified-cimd-setup). The predefined flow below is optional. This walkthrough uses the built-in OAuth service,
one owner, one registered ChatGPT client and one device. Keep your existing
Bearer deployment intact while testing. No OpenAI API key is needed for this
web flow.

**Evidence boundary.** The owner saw the custom MCP form, advanced OAuth
settings and plugin creation on a Plus account. The owner also verified
Genesis II through the Python SDK with a static bearer. An actual Plus OAuth
exchange, plugin installation and tool call still need verification. The
[Help Center](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
documents full support on Business, Enterprise and Edu web, with workspace
permissions. It doesn't guarantee the same access for every Plus account.

## Predefined client only - register the exact callback

1. Use a trusted, private terminal after [installation](install.md). Start
   [deployment preparation](deploy.md) for a **new** profile. Keep the
   printed MCP URL handy. Pause at the callback prompt. These PowerShell
   examples use a separate profile, leaving the default directory alone.

   ```powershell
   .\gateway.cmd deploy login
   .\gateway.cmd deploy prepare --device study --home "$HOME\gateway-chat"
   ```
2. On ChatGPT web, confirm the correct account and workspace. Open
   **Plugins → + → Add custom MCP server**. Choose personal visibility. If
   adding a server or restricting it to yourself is unavailable, stop.
   An installed skill alone cannot enable a custom MCP endpoint.
3. Name it **Remote MCP Gateway**. Under **Connection**, select the public
   server URL option and paste the complete HTTPS MCP URL. Select **OAuth**.
   Under advanced settings choose the user-provided (predefined) OAuth
   client. Do not choose mixed or anonymous access.
4. Copy the exact **Callback URL** from that form to the waiting local
   wizard. Check the destination belongs to the intended ChatGPT service.
   Preserve the entire string, including case, path and trailing slash.
   Never use a sample callback, a wildcard, the Worker URL or a URL from
   another registration. Keep this form open. Discovery can fail before
   the new Worker exists.
5. Review your Cloudflare account, generated Worker and device. When ready
   to publish this separate deployment, follow [apply and verify](deploy.md).
   Start the echo-only agent and keep its console open.

   ```powershell
   .\gateway.cmd deploy apply --home "$HOME\gateway-chat"
   .\gateway.cmd deploy verify --home "$HOME\gateway-chat"
   .\gateway.cmd --home "$HOME\gateway-chat" run
   ```

   In another private terminal in the project directory, run
   `.\gateway.cmd connect show --home "$HOME\gateway-chat"`.
   Keep the displayed secret out of chat, plugins, shell commands, screenshots
   and logs. Use it only in ChatGPT's OAuth client secret field.

## Check the connection fields

Retry metadata discovery after publication. Check every populated value
against the local display. In this table `ORIGIN` denotes your exact Worker
HTTPS origin without a trailing slash and `DEVICE` denotes your public
device ID. Paste actual values from the wizard.

| Form field | Value |
| --- | --- |
| Server URL / MCP URL | `ORIGIN/v1/DEVICE/mcp` |
| Authentication | OAuth only |
| Registration | Predefined client, credentials provided by you |
| Client ID | Generated OAuth client ID from `connect show` |
| Client Secret | Generated OAuth client secret from `connect show` |
| Token endpoint authentication | `client_secret_basic` (HTTP Basic) |
| Authorization Server URL / issuer | `ORIGIN` |
| Authorization URL | `ORIGIN/authorize` |
| Token URL | `ORIGIN/token` |
| Resource | Exact full MCP URL above |
| Default scopes | `gateway:access` only |
| PKCE | Enabled, `S256` |
| Response / grant, if shown | `code` / `authorization_code` |
| Revocation URL, if shown | `ORIGIN/revoke` |

A 401 challenge points to
`ORIGIN/.well-known/oauth-protected-resource/v1/DEVICE/mcp`. That document
identifies the issuer. `ORIGIN/.well-known/oauth-authorization-server`
describes endpoints and supported methods. The agent credential, a static
bearer and verifier hashes have no place in this form.

**Check the callback again after discovery.** OpenAI can select a different
callback when it detects RFC 9207 issuer identification. If the URL changed,
stop the agent with Ctrl+C before linking. Use
`.\gateway.cmd connect export --home "$HOME\gateway-chat"`,
supply the final callback and update the Worker's registration following
the [migration instructions](migration.md). Restart the agent and compare the fields again. Ignore published
example redirects. If the form never exposes the real callback, do not guess.

OpenAI supports predefined credentials. Dynamic client registration (DCR)
creates clients on demand. Client ID Metadata Documents (CIMD) let the issuer
resolve client metadata over HTTPS. Neither mechanism is enabled here. A
single predefined client avoids open enrollment and remote client metadata
fetching. See [OpenAI authentication](https://developers.openai.com/plugins/build/auth)
and [MCP authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization).

## Link, install and verify

1. Review the risk warning, acknowledge only if appropriate and choose
   **Create as a plugin**. Open your personal plugins and install it. Complete
   the following linking step whenever prompted during creation or use.
2. Verify the consent page origin, device, requesting client and scope.
   Only for a request you initiated, run
   `.\gateway.cmd connect approve --home "$HOME\gateway-chat"`
   in the private local terminal. Enter the request identifier shown in
   that browser window. Type the resulting single-use code on the same
   Worker consent page and explicitly approve. Never approve someone
   else's request ID. Reject unexpected prompts.
3. Review the discovered tools. For the demo expect only `demo__echo`.
   Open a new Chat, select the installed plugin with `@` and ask
   “Call demo__echo once with text green-728 and return the exact text.”
   Inspect the tool invocation and returned value. A text answer alone
   proves nothing. Repeat separately in Work if available, after closing
   the previous session. Keep the plugin private.
4. Change grants locally only after the echo check. Restart the agent,
   refresh tools on the plugin's details page and verify the resulting
   catalog. A stale entry cannot grant local access. Client-side action
   confirmations may still appear.
5. Test revocation using `.\gateway.cmd connect revoke --home "$HOME\gateway-chat"` and confirm the
   next call cannot proceed without a fresh link. Disconnect and reconnect
   in ChatGPT if the grant expired, refresh failed or the registration
   changed. Repeat local approval for a new grant. Stop the local agent
   as well to contain already dispatched work.

The [custom MCP guide](https://developers.openai.com/api/docs/guides/custom-mcp-server)
covers plugin creation, installation and refresh. [Chat and Work](https://learn.chatgpt.com/docs/plugins)
can use installed plugins subject to policy. An optional skill can describe
workflows after the connection works. The earlier
[ChatGPT Remote](https://github.com/RawsTourix/chatgpt-remote-plugin) skill
expects another tool catalog. Copying those instructions cannot bind the
gateway, configure OAuth or grant permissions.

## Compatibility checks and failures

* **Transport.** The [agent](../gateway/agent.py) negotiates `2025-11-25`,
  `2025-06-18` or `2025-03-26`. It uses [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
  with JSON POST replies, 202 notifications, an initialization handshake
  and a required session ID. GET SSE is unsupported. OpenAI documents
  streaming HTTP but gives no per-account version guarantee. The
  [2026-07-28 profile](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
  removes the handshake and protocol session. A client requiring only
  that stateless profile cannot use this endpoint. Do not fake its
  version or remove authentication to work around a failed scan.
* **Session.** Only one MCP session per device. On 409 after a scan, close
  other clients or wait up to five idle minutes. A stale session returning
  404 needs a fresh initialize. On 503 check agent status and connectivity.
  On 401 retry discovery, verify issuer, resource and Basic credentials,
  then relink. Stop on unexpected hosts or persistent errors. Never send
  an OAuth callback query, Authorization header or session ID to support.
* **Results.** The [SDK probe](../examples/smoke.py) checks text, structured
  echo and a PNG content block at protocol level. Image rendering, tool
  selection and access to structured fields in ChatGPT need separate
  observation. Avoid sensitive inputs. Cloudflare and the AI client see
  cleartext content at their respective TLS endpoints.
* **Long calls.** A normal agent call has a 31-second deadline. For
  explicitly enabled tools a compatible client can use experimental
  [tasks](tasks.md), poll for progress/results and cancel. ChatGPT support
  for this dialect, automatic recovery or forwarding a UI stop action to
  MCP cancellation is unverified. After a disconnect check local effects
  before retrying. Cancellation cannot undo writes.
* **Record evidence** separately for Chat and Work. Keep the test date,
  platform, negotiated version if visible, discovery result, tool name,
  successful harmless echo, refresh and revocation outcomes. Distinguish
  missing UI, failed OAuth, failed initialization and unavailable tools.
  [OpenAI's test guide](https://developers.openai.com/plugins/deploy/connect-chatgpt)
  also covers separate server and installed plugin evaluation.

## Simplified CIMD setup

Use `.\setup.cmd` in the trusted Windows
checkout. Existing manual setup is retained for other clients. The default
new profile is `$HOME\.remote-mcp-genesis-iv`. Override it with
`.\setup.cmd --home "C:\path\to\new-profile" --device my-pc`.
The command installs, prepares, requests explicit CREATE confirmation,
publishes, checks discovery and starts the echo-only agent. It reuses the
isolated provider session when valid and opens a browser when needed.
Do not overwrite an old profile. If interrupted after preparation, review
the local plan and repeat setup. After publication starts this only verifies the deployment.

In ChatGPT, add the printed full MCP URL, select OAuth and CIMD. Retry
discovery once if necessary. The stable client document and callback are
defined in the [OpenAI authentication guide](https://developers.openai.com/plugins/build/auth#redirect-url).
The new mode advertises issuer identification and CIMD with public-client
token exchange (`none`). No Client Secret or callback input is required.
If the client does not offer CIMD or selects a different callback, stop.
Do not use anonymous mode. For a new authorization, use
`.\gateway.cmd connect approve --home "$HOME\.remote-mcp-genesis-iv"`
in another private terminal, match the browser request ID and enter the
one-time proof. Verify the tool invocation, not merely the chat response.
Restart later with `.\gateway.cmd --home "$HOME\.remote-mcp-genesis-iv" run`.

Public-client mode does not cryptographically authenticate ChatGPT itself;
owner proof, exact callback, S256, token lifetime, revocation and local
policy still apply. This is not multi-user enrollment. Keep the trial
echo-only pending independent security review and a successful live link.
