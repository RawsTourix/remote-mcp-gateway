# Manage a local gateway

Run these examples from the trusted checkout after [installation](install.md).
On Linux or with a prepared virtual environment, replace `.\gateway.cmd` with
`python -m gateway.cli` and `.\gateway.cmd connect` with `python -m gateway.connect`.
Keep each profile in a private, local directory outside the checkout. The managed launcher defaults to `~/.remote-mcp-genesis-iv`. Direct Python module commands retain the legacy default, so specify the profile explicitly. Put `--home PATH` before CLI subcommands, for example
`.\gateway.cmd --home C:\Private\Gateway status`. Use the same profile for every
step. Keep terminal recording and screen sharing off.

## Choose a profile

* **New Cloudflare installation** — [prepare and apply](deploy.md) creates and
  pairs the profile. Skip manual init and pair. Follow the [ChatGPT setup](chatgpt.md).
* **Existing installation** — stop the old agent, run the new installation from
  the same OS account and keep the same profile. Run `.\gateway.cmd migrate`
  and `.\gateway.cmd check`. Migration validates the existing configuration,
  policy and agent binding in place. A compatible profile needs no rewrite,
  credential rotation or new pairing. If the standard demo has moved, run
  `.\gateway.cmd migrate --refresh-demo` from a trusted checkout. This repoints
  the unpinned demo to this Python and fixture, preserving its tool grants.
  Custom executable locations need explicit review. Migration leaves relay
  authentication and published deployments unchanged.
* **Manual installation** — choose an HTTPS origin you control and a public
  device ID of 1–48 lowercase ASCII letters, digits or hyphens. The optional
  private display name may use spaces and Unicode. Omit `--demo` for no tools.

  ```powershell
  .\gateway.cmd init https://gateway.example.org office-pc --name "Office PC" --demo
  .\gateway.cmd pair --oauth-only
  ```

  This creates a bound agent key and an agent verifier locally. Complete the
  OAuth registration with `.\gateway.cmd connect export` and follow
  [relay provisioning](relay.md) before running. Publish the OAuth entry
  from `oauth-devices.json`, preserving other devices. The initial agent-only
  verifier file does not register an OAuth client. For a separate
  static bearer deployment use plain `pair` **instead** and follow the
  [bearer guide](cli.md). This prints a sensitive client key once.

Before pairing, `.\gateway.cmd configure --origin https://gateway.example.org --device office-pc`
updates the relay and public ID. After pairing, use a separate profile for a
different identity. `.\gateway.cmd configure --name "Study PC"` renames the
local display without changing URLs or credentials. Older CLI releases reject
the optional name field. The name is visible in local status and shell history,
so choose a non-secret label.

## Start, inspect and stop

```powershell
.\gateway.cmd check
.\gateway.cmd run
```

Leave that console open. In a second terminal use the following commands.

| Command after `.\gateway.cmd` | Effect |
| --- | --- |
| `status` | Process lock, last known relay state, local pairing and server count |
| `servers` | Configured aliases, transports, upstream session state and grant names |
| `panel` | Optional Tk window with status and stop button |
| `diagnose` | Local JSON health report for support |
| `stop` | Ask the foreground agent to stop. Wait for stopped status before editing |

A session becomes **connected** after upstream MCP initialization. **Idle**
means no observed open session, including lazy servers yet to be used. The
local snapshot samples sessions every 250 ms, so short jobs may be missed.
No server starts just to populate this view. The status lock can briefly
indicate activity while another command edits the profile.

## Manage access

Stop the agent before editing. Register only verified software. Use a
non-sensitive alias starting with a lowercase letter, followed by up to 30
lowercase letters, digits or hyphens. A new server starts with no grants.

```powershell
.\gateway.cmd add windows --command "C:\Tools\WindowsMCP\Scripts\windows-mcp.exe" --arg=serve --arg=--transport --arg=stdio --arg=--tools --arg=Screenshot,Snapshot --arg=--control-policy --arg=strict
.\gateway.cmd grant windows Snapshot
.\gateway.cmd add local --url http://127.0.0.1:8123/mcp
.\gateway.cmd servers
.\gateway.cmd check
```

Adapt paths to the verified installation. Repeat `--arg=VALUE` for each
non-secret argument. Never put tokens or passwords on the command line,
in URLs or in profile arguments. Supply `--sha256` with a trusted lowercase
executable digest to check it against a known release. Otherwise add pins the current binary. This covers only the executable, excluding scripts
and dependencies. HTTP servers must use a literal loopback address and port.
Registration validates the configuration without launching or contacting a server.

Use the exact upstream tool name, without its gateway prefix. For example
`grant windows Snapshot` makes `windows__Snapshot` available with per-call
confirmation. Inspect the escaped request and all arguments in the foreground
console. Enter the fresh code within 20 seconds to approve once, or press
Enter without the code to deny. Windows hides input. A missing console,
concurrent prompt, oversized display or wrong code denies the call.

```powershell
.\gateway.cmd grant demo echo --allow
.\gateway.cmd deny windows Snapshot
.\gateway.cmd remove local
```

Use `--allow` only for reviewed unattended operations. It accepts any arguments
the upstream supports unless a local argument contract already applies.
Changing the mode of a constrained grant preserves its contract. `deny`
deletes the entire grant, including its constraints and background permission.
A later new grant starts without constraints. `remove` deletes a server's local
configuration and all grants. Recheck and restart after edits. Advanced
contracts, background execution and resource access are documented in
[upstreams](upstream.md). The policy provides no OS sandbox.

## Revoke and diagnose

Use `.\gateway.cmd connect revoke` to revoke the built-in OAuth client's
access. Use `.\gateway.cmd connect revoke --home C:\Private\Gateway` for
a custom profile. Verify that a subsequent request fails. Use
`.\gateway.cmd forget` (alias `revoke`) only to remove local agent pairing,
current and previous OAuth credentials and verifier files and request shutdown.
This includes the in-profile rotation archive `previous-oauth.bin`. Also revoke the
device at the relay by removing its verifier entry. Local shutdown cannot
undo prior operations or invalidate a stolen remote credential.

`diagnose` reports platform, Python architecture and version, selected package
versions, local status, pairing binding, server count and executable checks.
It omits device labels, URLs, paths, alias and tool names, arguments,
credentials and raw exceptions. Only share the reviewed JSON from this
command. It starts no server and sends no requests. A nonzero exit means
a local check failed. Re-run the installer for missing dependencies or an
incompatible SDK, check private profile permissions for invalid state and
use `check` to locate a missing executable. A healthy local report does
not verify the relay, client or account.

## Review and import

Stop the agent first. Use a private terminal. Examples for separate aliases

```powershell
.\gateway.cmd add local
.\gateway.cmd add notes --native C:\GatewayLab
.\gateway.cmd grant notes list_files
.\gateway.cmd add example --import-from C:\Private\mcp.json
.\gateway.cmd servers
.\gateway.cmd check
.\gateway.cmd run
```

Interactive add accepts an absolute executable and one non-secret argument
per line, or a literal loopback Streamable HTTP URL. Import selects only
the specified alias from mcpServers, rejects env, headers and unexpected
keys, and ignores unrelated entries. Never import secret-bearing arguments.
Review the escaped data and binary digest before typing ADD. The digest
pins the executable only. Review scripts and dependencies separately.
No install, process launch, HTTP connection or grant occurs during import.
Grant individual upstream names after review. A server can execute arbitrary
code at discovery once granted. Do not register mutable package launchers.
