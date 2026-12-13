# Local operator guide

Run the gateway under a dedicated unprivileged account, from a trusted checkout
and its activated Python environment. Use a private terminal without recording
or screen sharing. Files live in `~/.remote-mcp-gateway`. To use a different
profile, put `--home PATH` **before** each subcommand. Keep the directory on a
private local volume, outside repositories, sync folders and upstream workspaces.

## First pairing

1. Choose your own HTTPS Worker origin with no trailing slash, path, credentials
   or query. Use a non-sensitive device ID of 1–48 lowercase ASCII letters,
   digits or hyphens. It appears in URLs. The only plaintext exception is
   `http://127.0.0.1:PORT` for local synthetic tests.
2. Run the following commands, replacing the example host and ID.

   ```powershell
   python -m gateway.cli init https://gateway.example.org lab-1 --demo
   python -m gateway.cli pair
   ```

   With `--demo` the generated config grants automatic access to just
   `demo__echo` on the bundled synthetic server. Omit it for an empty server
   map. Inspect `config.json` before running the agent.

3. Transfer the single-use **display** of the client bearer to your client's
   secret store. The bearer remains valid until revoked at the relay. Pairing
   refuses redirected stdout. Clear your terminal scrollback. Never pass the
   bearer in arguments, paste it into chat or commit it. Pairing is local and
   makes no network calls.
4. Follow [relay provisioning](relay.md). Supply the JSON content of
   `devices.json` as the Worker's `DEVICES` secret. This file contains just
   the SHA-256 verifiers of two independent 256-bit random tokens. Preserve
   the other device entries when changing this map. Never upload `agent.bin`.
5. Start `python -m gateway.cli run` and leave this terminal open. Point a
   bearer-capable MCP client to `https://gateway.example.org/v1/lab-1/mcp`.
   Discover `demo__echo`, then call it with `{"text":"hello"}`.

## Control and policy

Run `python -m gateway.cli status` in a second terminal. This checks the OS
process lock, last reported socket state, server count and local credential
binding. It does not check remote client permissions or individual tool health.
`python -m gateway.cli panel` opens an optional Tkinter status and stop window.
It requires Tcl/Tk and a desktop. Closing this window leaves the agent running.

Use Ctrl+C in the foreground or `python -m gateway.cli stop` from another
terminal, then wait for stopped status. The agent polls the stop marker and
credential file every 250 ms, subject to event loop scheduling. Stopping
cannot undo an operation already dispatched.

Edit the `servers` object in `config.json` while stopped and restart to apply
changes. See [upstreams](upstream.md). An `allow` rule grants unattended
execution with **any** arguments the tool accepts. Use `ask` for sensitive
tools. Omit all unnecessary tools and resources. For example, to exercise
approval, replace `"echo": "allow"` with `"echo": "ask"` in the demo.
The terminal shows escaped, untrusted arguments and a fresh code. Verify the
entire action before typing the code and pressing Enter. On Windows the code
is hidden while typing. A missing console, concurrent prompt, request display
over 4096 characters, wrong response or 20-second approval timeout denies
the call. Cancellation discards the code. Anyone controlling keyboard input
or the desktop could approve actions. Keep unrestricted desktop automation
away from this console.

## Rotation and failures

* Run `python -m gateway.cli revoke` to request local shutdown and remove
  `agent.bin` and `devices.json` even if the config is broken. **Also remove
  the device from the relay's DEVICES map.** If the computer is lost,
  revoke remotely first. Verify rejection before trusting a replacement.
  Wait for the old process to stop. Pair again and provision fresh verifiers
  and a fresh client bearer. A lost client secret requires rotation.
* Initialization and pairing never overwrite existing files. After interrupted
  pairing, revoke before retrying. Changing the origin or device requires
  pairing again. If the checkout or interpreter moves, update the absolute
  paths under `servers`.
* Windows uses user-scoped [CryptProtectData](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
  and [CryptUnprotectData](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptunprotectdata)
  with UI forbidden. Keep inherited ACLs private. Windows ACLs are not
  independently verified. On POSIX use mode 0700 for the directory, 0600 for
  files. POSIX protects plaintext by user permissions only. Neither protects
  against a process with the same account, an administrator or memory access.
  Use separate OS identities or isolation for untrusted upstream servers.
* Error text deliberately omits raw exception details. Check permissions,
  active profile, syntax, existing files and console availability first.

Run `python -m gateway.cli check` before starting. It validates the profile,
checks configured executable access, reports grant counts and checks the
local credential binding when paired. It does not launch programs, inspect
script arguments, verify publisher signatures or probe network services.
