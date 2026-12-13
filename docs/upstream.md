# Connecting local MCP servers

Each entry under `servers` selects one upstream. Start with an empty object.
Example of one stdio entry and one loopback Streamable HTTP entry:

```json
{
  "files": {
    "command": "C:\\Tools\\MCP\\server.exe",
    "args": [],
    "tools": {"list_directory": "ask"},
    "resources": []
  },
  "lab": {
    "url": "http://127.0.0.1:8000/mcp",
    "tools": {"echo": "allow"},
    "resources": ["demo://fixture/readme"]
  }
}
```

* Replace paths and names with reviewed local values. Restart after edits.
  Use a preinstalled, verified executable with an absolute path. For scripts use
  an absolute interpreter and pass the absolute script path as the first argument.
  Avoid shells, package runners, implicit downloads, secrets in arguments, and
  network paths. The Python SDK starts a subprocess with its default limited
  environment (including PATH). Stderr goes to the null device. Protect the
  working directory, executable, imports, dependencies and PATH against changes.
* HTTP requires a literal loopback IP and explicit port. The SDK uses a client
  with redirects and environment proxies disabled. No upstream credentials,
  query strings or client auth headers are forwarded. A process that can take
  over that port may impersonate the server. Use stdio when this is a concern.
* Aliases match `[a-z][a-z0-9-]{0,30}`. Remote tools are named
  `alias__original` (up to 128 ASCII letters, digits, dots, hyphens and
  underscores in total). Only configured names are callable. `ask` requires
  fresh local approval for each invocation. `allow` delegates the entire
  tool including all accepted arguments. Reserve this for harmless tools.
  Authorization ignores upstream annotations and client metadata. Tool schemas
  and descriptions originate from the server and can contain untrusted data.
  The manager validates MCP result envelopes without fetching schema references.
* Allowing a resource grants unattended read access to its exact canonical
  URI. The gateway assigns a reversible alias-scoped URI and checks it against
  the local list before reading. The encoding offers no confidentiality.
  Resource templates, subscriptions, prompts, tasks, sampling and elicitation
  are outside this profile. Unlisted resources and tools are omitted. An
  unavailable server may be missing from a combined listing. During discovery
  at most 32 pages per server are consumed.
* Connections start on demand after a policy match. Each upstream has a
  dedicated owner task and advertises capabilities during initialization.
  Calls share one session per alias within a manager. The manager permits eight
  simultaneous dispatches with a 30 s deadline including approval and queueing.
  Initialization has a 15 s limit. Cancellation forwards a best-effort MCP
  notification to the upstream request ID. A lost connection or failed request
  can interrupt sibling calls. The next request may reconnect. Failed calls
  are never automatically retried. Cleanup may take additional time.
* Cancelling cannot undo side effects or force a noncooperative HTTP server
  to stop. The SDK closes stdio and escalates termination for a stuck child.
  Use OS isolation and resource quotas for untrusted software. A local process
  can read files or exhaust memory (including via oversized SDK input) before
  relay limits apply. HTTP service state and local files may persist across
  sessions. Do not share a device across mutually untrusted principals.

## Regression checks

Run `python -m unittest tests.test_manager -v` with the locked SDK. The fixture
tests run real stdio children and a loopback HTTP server. They check routing,
secret environment exclusion, namespace collisions, binary and structured
content, concurrent requests, cancellation observed at the upstream, reconnect
after process exit, and local policy enforcement. Recheck the private
`ClientSession._request_id` allocation order and `_receive_loop` lifecycle when
upgrading the SDK. Both are used to support cancellation and idle EOF detection.

## Windows desktop adapters

[windows-servers.json](../examples/windows-servers.json) is the **value of
`servers`** in the local gateway config. Installations are separate from
the gateway dependency lock. These are reviewed command layouts and case-sensitive
tool names from upstream sources. No Windows binary or live desktop was tested
during the Linux validation.

1. Use a non-administrator test account or disposable Windows VM with no private
   data on screen. First run the synthetic demo, then stop the gateway. Select
   one entry and remove the other. Never point either entry at an on-demand
   package runner. Inspect the installed package, package lock, publisher,
   hashes, script path, and ACLs before discovery, which can start the process.
2. For [Desktop Commander](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/main/package.json)
   the reviewed manifest reported 0.3.6 and Node >=22.12.0. Use a locally
   installed Node executable and its separate, preinstalled Commander package.
   Substitute the actual `node.exe` and `dist/index.js` absolute paths. In
   [the server's own config](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/main/src/config.ts)
   at `$HOME\.claude-server-commander\config.json` preserve existing entries,
   set `"telemetryEnabled": false` and an explicit nonempty
   `"allowedDirectories": ["C:\\GatewayLab"]` for an empty test folder.
   An empty list can permit all paths. Check those settings locally after
   launch. The server may maintain local history independently. The only
   [configured tool](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/main/src/server.ts)
   is `desktop__list_directory`. Test with
   `{"path":"C:\\GatewayLab","depth":1}` after checking the discovered schema.
3. For [Windows-MCP](https://github.com/CursorTouch/Windows-MCP/blob/main/pyproject.toml)
   the reviewed manifest reported 0.9.1 and Python >=3.14. Use an independent,
   preinstalled virtual environment with its own `Scripts\windows-mcp.exe`.
   Check `serve --help` against the
   [CLI](https://github.com/CursorTouch/Windows-MCP/blob/main/src/windows_mcp/__main__.py).
   The example also filters tools upstream, uses strict desktop control and
   exposes only [Screenshot and Snapshot](https://github.com/CursorTouch/Windows-MCP#readme).
   The gateway sets `ANONYMIZED_TELEMETRY=false` for stdio children. Verify
   third-party telemetry behavior independently. Control settings govern
   desktop ownership. They do not contain a process. After local approval,
   recent keyboard input may delay access. Retry only after checking status.
4. Save the edited gateway config, restart and inspect `tools/list`. The
   expected Windows names are `windows__Screenshot` and `windows__Snapshot`.
   Use a small blank region such as `{"region":[0,0,100,100]}` for a screenshot
   after checking the actual schema. Expect window titles and other metadata
   even with cropped pixels. A full screenshot may exceed the relay limit.
   Never approve a snapshot of credentials or private applications. Every
   listed tool prompts locally. No shell, clicks, typing, writes or configuration
   tools are delegated. Stop and remove the entry to disable it.

## SDK review

Compared the installed 1.29.0 source with
[SDK v1.30.0](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0/src/mcp).
The shared session and stdio client modules matched, including the two hooks.
Version 1.30.0 limits redirects to the same origin in its HTTP helper and
disables external schema retrieval during tool validation. The gateway adds
a response hook to refuse even same-origin redirects and uses the typed call
envelope without resolving upstream schemas. The manager suite also ran on
1.30.0, including the private hooks, HTTP exchange and redirect refusal.

## Genesis II argument policies

An optional executable sha256 field takes 64 lowercase hex characters.
It is checked before each stdio launch. It cannot pin scripts passed as
arguments, imports, a process already running or a swapped file after
validation. Keep installation directories protected. Windows stdio commands
must be absolute local drive .exe paths. Legacy string rules remain valid.

An object rule replaces a tool string. All listed arguments are required,
no extras allowed. Check the upstream schema first. For a dedicated directory
containing only releasable material, this example permits the operator to
review a constrained read. Replace the root and executable paths locally.

```json
{
  "read_file": {
    "action": "ask",
    "arguments": {
      "path": {"under": "C:\\GatewayLab"},
      "isUrl": {"values": [false]},
      "offset": {"integer": [0, 1000]},
      "length": {"integer": [1, 50]}
    }
  }
}
```

* under checks an existing absolute path and every component under an
  absolute root. pathsUnder applies that rule to each of 1–16 paths.
  Constrained paths reject aliases, reparse points, symlinks, special files,
  multiply linked regular files and nonportable components. No new targets.
* values matches exact typed strings, safe integers or booleans. integer
  uses inclusive bounds. maxBytes limits a UTF-8 string without NULs.
  There are no general nested object rules or shell parsers.
* These checks cannot constrain what an upstream does with data, paths or
  recursive descendants. Rechecking after approval and startup narrows
  the race window. Another local writer can still change the target.
  Never expose privileged wrappers via an unrestricted rule.
* Add a [background](tasks.md) list beside tools only for standalone calls.
  For narrowly scoped text or child operations consider the optional
  [native provider](native.md). Consult the [compatibility matrix](research/desktop-commander.md)
  before enabling Desktop Commander. The lab version has open advisories.
