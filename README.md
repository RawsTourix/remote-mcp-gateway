# Remote MCP Gateway

**Genesis III · single-owner review build**. Connect a cloud MCP client to
local stdio and Streamable HTTP servers through a Worker in your own
Cloudflare account. Python connects outbound over WSS. No inbound port
or VPS is required. Cloudflare can see plaintext and usage limits apply.
Start with echo only. [Read the security boundaries](SECURITY.md).

## Simplified ChatGPT setup (review candidate)

From a trusted checkout with Python 3.12/3.13 x64 and Node.js 22.19+ (24 LTS
recommended), run:

```powershell
.\setup.cmd
```

This installs the locked local environment, reuses the isolated Cloudflare
login (opens a browser if absent), prepares a new echo-only profile, asks
for explicit CREATE confirmation, publishes and verifies metadata, then
starts the agent. Default profile: `$HOME\.remote-mcp-chatgpt`.
Existing profiles and Workers are never overwritten. In ChatGPT add the
printed MCP URL using OAuth and **Client ID Metadata Document (CIMD)**.
No secret, callback, manual endpoints or client registration to copy.
When a consent page appears, use a separate private terminal:
```powershell
.\gateway.cmd connect approve --home "$HOME\.remote-mcp-chatgpt"
```
Only approve your own request ID on the initiating browser. Test echo only.
See [simplified setup and limits](docs/chatgpt.md#simplified-cimd-setup).
Real ChatGPT linking remains an owner acceptance test.

## Windows quick start — legacy predefined client

Use an ordinary PowerShell terminal in a trusted checkout. Install standard
CPython 3.12 or 3.13 x64 and Node.js 24 LTS with npm. Check that your
Cloudflare account has a workers.dev subdomain. Keep the old deployment
and credentials separate. For a new ChatGPT connection run

```powershell
.\install.cmd
.\gateway.cmd deploy login
.\gateway.cmd deploy prepare --device study --home "$HOME\gateway-chat"
```

Copy the proposed URL into **ChatGPT → Plugins → Add custom MCP server**.
Choose OAuth and a predefined client. Paste the exact callback from that
form into the waiting wizard. Review the account and proposed name. The
next command publishes a new Worker only after you type CREATE.

```powershell
.\gateway.cmd deploy apply --home "$HOME\gateway-chat"
.\gateway.cmd --home "$HOME\gateway-chat" run
```

Keep the terminal open. In another private terminal in the checkout run
`.\gateway.cmd connect show --home "$HOME\gateway-chat"`. Enter the fields
in [ChatGPT](docs/chatgpt.md). At the consent screen run
`.\gateway.cmd connect approve --home "$HOME\gateway-chat"`. Match the
request ID and enter the one-time approval code in the same browser.
Test only `demo__echo`. Stop with Ctrl+C. To invalidate the grant use
`.\gateway.cmd connect revoke --home "$HOME\gateway-chat"`.

**Verified locally** with the official Python SDK and native workerd.
The sessionful MCP profile needs initialization and a session ID. Actual
ChatGPT Plus and Work linking, account permissions and live provisioning
remain owner checks. See [evidence](docs/genesis-iii.md).

[Installation and offline repair](docs/install.md) · [Deployment](docs/deploy.md) ·
[Existing Genesis II upgrade](docs/migration.md) · [Manage tools](docs/operator.md) ·
[Built-in authorization](docs/issuer.md) · [External issuer](docs/oauth.md)

## Other capabilities

* [Desktop Commander](docs/research/desktop-commander.md) · 33 remote signatures,
  [24 local tool exercises](docs/research/practical.md) on Linux through
  the SDK manager and the TLS relay. The tested upstream has open advisories.
* [Long operations](docs/tasks.md) · opt-in asynchronous tool execution,
  task polling, cancellation and rejoining with the same principal.
* [Native provider](docs/native.md) · optional scoped text, paged search
  and two fixed subprocess profiles. No added npm dependencies.
* [Argument policies](docs/upstream.md) and executable pins. [Hibernation](docs/relay.md)
  reduces eligible idle time. See [verification](docs/genesis-ii.md).

## Developer verification

Use a trusted checkout, CPython 3.12 x64 and Node.js 24 for tests.
Run from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
node --test relay/worker.test.mjs relay/oauth.test.mjs relay/issuer.test.mjs
python -m unittest discover -v
```

On glibc Linux x64 create the environment with `python3.12 -m venv .venv`
and activate it with `source .venv/bin/activate`. Use the same pip and test
commands. The default suite launches temporary loopback servers with
synthetic keys. It needs no cloud account. The workerd-only and long tests are skipped
in this mode. On Linux x64 review and run `bash tools/test-workerd.sh --benchmark`
for an additional checksum-verified native Worker test with HTTPS and WSS.
See [test evidence](docs/verification.md) and [lock details](docs/dependencies.md).

## Alternative setup for a static bearer client

1. Read [SECURITY.md](SECURITY.md). Follow the [relay guide](docs/relay.md)
   to deploy a locked Worker to your own account. Confirm the exact HTTPS
   origin. The example domain below must be replaced.
2. In the activated environment, create the echo-only profile and pair.

   ```powershell
   python -m gateway.cli init https://gateway.example.org demo --demo
   python -m gateway.cli check
   python -m gateway.cli pair
   ```

   Save the client token shown once in a private terminal. Keep agent.bin
   local. Pairing does not contact the Worker. Without --demo the initial
   server list is empty.
3. For a new single-device deployment, upload only the verifier map.
   This replaces the whole map. Then start the agent.

   ```powershell
   Push-Location relay
   Get-Content -Raw "$HOME/.remote-mcp-gateway/devices.json" | wrangler secret put DEVICES
   Pop-Location
   python -m gateway.cli run
   ```

4. In another activated terminal check the connection and echo challenge.
   Enter the client token only at the hidden prompt.

   ```powershell
   python -m gateway.cli status
   python examples/smoke.py https://gateway.example.org/v1/demo/mcp
   ```

5. Expect a PASS with text, structured data and PNG. Stop with
   `python -m gateway.cli stop`. Use `python -m gateway.cli panel` for the
   optional Tk status window. See [CLI](docs/cli.md) for rotation, revocation
   and one-time consent. Revoking locally also requires remote key removal.

## Enable additional tools deliberately

Use the [operator commands](docs/operator.md) while stopped. Use [upstream setup](docs/upstream.md)
and [Windows examples](examples/windows-servers.json) for Desktop Commander
and Windows-MCP. The gateway never installs them. Use separate reviewed
environments. Omitted tools are denied. An explicit allow grants every
argument the tool accepts. Prefer ask for sensitive actions. Run check and
restart after each change. Use a separate profile for each device.

[Architecture](docs/architecture.md) · [Codex](examples/codex.toml) ·
[VS Code](examples/vscode.mcp.json) · [Roadmap](ROADMAP.md) ·
[Contributing rules](AGENTS.md) · [License](LICENSE)
