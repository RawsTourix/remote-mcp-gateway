# Connecting a client

Reviewed 2026-12-13. Templates use the reserved example domain. Replace the
hostname and device ID with your own paired deployment. Never send a token to
the example URL. Use the **client** credential, never the agent key or hashes.
Give each principal a separate device, gateway and upstream security context.

## First check with the official Python SDK

Run the [CLI demo](cli.md) with only the echo fixture. Close other clients.
From a private terminal in the project checkout with dependencies installed, run

```sh
python examples/smoke.py https://gateway.example.org/v1/demo/mcp
```

Verify the destination before entering the client token at the hidden prompt.
The [probe](../examples/smoke.py) disables environment proxies and redirects.
It initializes a session, requires exactly one advertised tool, sends a random
challenge, checks text, structured echo and the presence of a PNG block, then
asks the SDK to close the session. A successful check verifies that route at
that time. Run it again after rotating credentials. The old token should fail.

## Client templates

* **Local Codex CLI.** Merge [codex.toml](../examples/codex.toml) into your
  own `~/.codex/config.toml`. Inject the raw client credential into the
  Codex process as `GATEWAY_CLIENT_TOKEN` via a trusted secret manager.
  Keep it out of shell history, project files and subprocess environments.
  On current Codex, add `GATEWAY_CLIENT_TOKEN = "exclude"` under
  `[shell_environment_policy.filters]` before enabling shell tools. Review
  [the configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
  when migrating legacy filters. This limits ordinary inheritance, but a
  process running as your user may still access credentials. Start Codex,
  inspect `/mcp`, and ask it to call `demo__echo` with text `hello`.
  The template enables only that tool. Review the local gateway policy and
  client allowlist separately before adding anything else.
  [Codex MCP configuration](https://developers.openai.com/codex/mcp).
* **VS Code.** Merge [vscode.mcp.json](../examples/vscode.mcp.json) into
  the editor's user MCP configuration on a trusted machine. Use the native
  VS Code MCP integration that supports input variables. Start the server
  and enter the raw client token at the masked input prompt. Select only
  the echo tool during testing. Other harnesses may use different formats.
  [VS Code MCP reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).
* **Other clients.** Use Streamable HTTP over HTTPS with an
  `Authorization: Bearer` header on every request. The client must support
  JSON responses to POST, HTTP 202 for accepted notifications, GET returning
  405, and session IDs. Preserve `Mcp-Session-Id` from initialize and send
  the negotiated `MCP-Protocol-Version`. Send `notifications/initialized`
  before discovery. Use fresh request IDs within the session. DELETE with
  the session header releases the device. Only one session can be active
  per device. Browser requests carrying Origin are rejected.
  [MCP transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).

These are configuration examples. No live Codex, VS Code or ChatGPT account
was connected during development. If initialization conflicts, close the old
client or wait for session expiry. Reinitialize after session loss. Check the
actual outcome locally before retrying any operation with side effects.

## ChatGPT, Work and personal plugins on Plus

**Direct connection is unverified. The optional OAuth resource server requires a compatible external issuer.** The [OpenAI help article](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
lists full custom MCP connections for Business, Enterprise and Edu on the web.
It does not establish that a particular Plus account can register one.
[Plugins can run in Chat and Work](https://learn.chatgpt.com/docs/plugins).
The ability to use a personal plugin does not establish permission to register
its underlying service. [ChatGPT Remote v2](https://github.com/RawsTourix/chatgpt-remote-plugin)
contains instructions and expects a separately authorized Desktop Commander
connection. Installing that skill alone cannot add a transport or credentials.

1. On ChatGPT web, check **Plugins → + → Add custom MCP server** in the
   intended account. Check workspace permission if applicable. If absent,
   use the SDK check or a local client above.
2. Inspect authentication choices before entering credentials. The
   [custom server guide](https://developers.openai.com/api/docs/guides/custom-mcp-server)
   lists OAuth, anonymous and mixed authentication. Use only OAuth for
   this experiment. Provision [issuer and resource settings](oauth.md)
   before scanning. Do not downgrade to anonymous access. If only the
   static bearer profile is deployed, use Codex or the SDK instead.
3. Use a private echo-only device. Configure the public MCP URL, the
   authorization server and client registration per the UI. Verify the
   exact redirect URI. Use a static OAuth registration if available,
   or a provider supporting the client's metadata or registration flow.
   Pin the resulting client ID and user subject before testing. A dynamic
   registration that changes the client ID requires updating the binding.
4. Sign in, scan tools, verify only demo__echo, and create the private
   plugin if permitted. Select it separately in Chat and Work. Call echo
   with a random harmless string. Check local results and revocation.
   A scan occupying the only session may block another client until
   DELETE or expiry. Do not send tokens through chat or plugin files.
   Record client version and observed MCP protocol. Stop if the client
   requires the stateless profile or the account has no registration UI.
   [OpenAI connection tests](https://developers.openai.com/plugins/deploy/connect-chatgpt).

No copy of the vendor plugin was installed. Its workflow depends on vendor
tool names and a separately registered connector. A skill manifest cannot
provision an OAuth application or grant Plus access. General client-side
approval prompts may remain even after the local operator approves.
