# Remote MCP Gateway

A Python gateway that connects a bearer-capable MCP client to preinstalled
local tools through your own Cloudflare Worker. The agent initiates the
connection. No inbound desktop port, public home IP or VPS is required.
Cloudflare quotas apply. Start with a single operator and a disposable demo.

**Genesis II · 0.2 review candidate.** Supports the sessionful MCP 2025-11-25
tools/resources profile over Streamable HTTP. A stateless-only 2026 client
is incompatible. The relay sees plaintext. Choose static bearer or an [OAuth resource server](docs/oauth.md) with an external issuer.
ChatGPT Plus and Work are unverified. See [clients](docs/clients.md).

## New in Genesis II

* [Desktop Commander](docs/research/desktop-commander.md) · 33 remote signatures,
  [24 local tool exercises](docs/research/practical.md) on Linux through
  the SDK manager and the TLS relay. The tested upstream has open advisories.
* [Long operations](docs/tasks.md) · opt-in asynchronous tool execution,
  task polling, cancellation and rejoining with the same principal.
* [Native provider](docs/native.md) · optional scoped text, paged search
  and two fixed subprocess profiles. No added npm dependencies.
* [Argument policies](docs/upstream.md) and executable pins. [Hibernation](docs/relay.md)
  reduces eligible idle time. See [verification](docs/genesis-ii.md).

## Run locally first

Use a trusted checkout, CPython 3.12 x64 and Node.js 24 for tests.
Run from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
node --test relay/worker.test.mjs relay/oauth.test.mjs
python -m unittest discover -v
```

On glibc Linux x64 create the environment with `python3.12 -m venv .venv`
and activate it with `source .venv/bin/activate`. Use the same pip and test
commands. The default suite launches temporary loopback servers with
synthetic keys. It needs no cloud account. The workerd-only and long tests are skipped
in this mode. On Linux x64 review and run `bash tools/test-workerd.sh --benchmark`
for an additional checksum-verified native Worker test with HTTPS and WSS.
See [test evidence](docs/verification.md) and [lock details](docs/dependencies.md).

## First self-hosted connection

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

Edit the servers object while stopped. Use [upstream setup](docs/upstream.md)
and [Windows examples](examples/windows-servers.json) for Desktop Commander
and Windows-MCP. The gateway never installs them. Use separate reviewed
environments. Omitted tools are denied. An explicit allow grants every
argument the tool accepts. Prefer ask for sensitive actions. Run check and
restart after each change. Use a separate profile for each device.

[Architecture](docs/architecture.md) · [Codex](examples/codex.toml) ·
[VS Code](examples/vscode.mcp.json) · [Roadmap](ROADMAP.md) ·
[Contributing rules](AGENTS.md) · [License](LICENSE)
