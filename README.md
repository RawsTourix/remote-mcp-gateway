# Remote MCP Gateway

**Genesis IV | single-owner acceptance candidate**. Connect remote MCP clients
to permitted local stdio and Streamable HTTP servers. The Python agent opens
an outbound WebSocket to your Cloudflare Worker. No developer service, inbound
port or subscription to this project is required. Cloudflare sees plaintext.
Account limits and client availability apply. [Review security](SECURITY.md).

## Windows quick start

Download and extract a trusted copy of this branch into a **new private local
folder**. Open ordinary PowerShell there on Windows x64 and run

```powershell
.\setup.cmd
```

1. Confirm installation. Setup detects CPython 3.12/3.13, offers per-user
   Python 3.13 via WinGet when missing, verifies locked wheels and tests local
   echo. It can download a temporary hash-pinned Node 24 for provisioning.
2. Sign in to Cloudflare in the browser. Choose the account if prompted.
   If the account has no workers.dev subdomain, review the proposed name
   before typing REGISTER. Check the Worker name and account before CREATE.
   Setup builds and deploys a new Worker, provisions verifiers and checks
   discovery, deployment identity, WSS and a synthetic MCP round trip.
3. Wait for **MCP CONNECTION SETTINGS**. Keep the console open. Add a
   private remote MCP server in ChatGPT using the displayed Server URL,
   OAuth and Client ID Metadata Document (CIMD). Never paste a device key.
   At the consent page open another private PowerShell in the checkout and run

   ```powershell
   .\gateway.cmd connect approve
   ```

   Match your browser request ID and enter the one-time proof on your Worker.
   Ask ChatGPT to call `demo__echo` with a unique phrase. Check the actual
   tool result and the local call record. [Client details](docs/chatgpt.md).
4. Stop with Ctrl+C. Repeat `.\setup.cmd` for verified reuse without
   deployment or use `.\gateway.cmd run`. Retrieve settings at any time
   with `.\gateway.cmd connect show`. Revoke client access with
   `.\gateway.cmd connect revoke`.

### Clean reinstall from an experimental version

Stop the old agent in its own window. Keep the old checkout, profiles,
credentials and Worker intact. Extract Genesis IV separately and run
`.\setup.cmd` there. The default profile is `$HOME\.remote-mcp-genesis-iv`.
If already used, choose a new directory with
`.\setup.cmd --home "$HOME\gateway-iv-new"` and use that same path with
`.\gateway.cmd connect approve --home "$HOME\gateway-iv-new"` and
`.\gateway.cmd --home "$HOME\gateway-iv-new" run`. Link the **new URL**.
Retire old access separately only after acceptance.

Only echo is initially enabled. To add servers, stop the agent and see
[reviewed import and grants](docs/operator.md#review-and-import). The default
issuer accepts ChatGPT only. Other clients can use a separate deployment
with [predefined registration](docs/deploy.md#prepare), external OAuth or
the bearer procedure below. The sessionful MCP profile requires initialize.
See [tested coverage and owner checks](docs/genesis-iv.md).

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
