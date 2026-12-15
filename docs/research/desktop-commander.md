# Desktop Commander capability map — 2026-12-13

## Scope and evidence

Adapted from [PR 2](https://github.com/RawsTourix/remote-mcp-gateway/pull/2) and independently checked against the app schema and pinned public source. The 33 names below were checked against the currently connected Remote Desktop Commander app tool catalog. Twenty-four are device-executed tools (all also present in the upstream local server), six are remote control/review operations and three are vendor support operations. All device tools accept optional deviceId (required if multiple devices are online). Arguments are summarized, not a normative JSON Schema. No user device, live tool history, filesystem, credentials, shell or processes were accessed. The [remote signatures](remote-signatures.json) are normalized from connected tool descriptions. A question mark marks an optional input. The Linux outcomes below are from our own [reproducible lab](practical.md), including the real gateway route. They do not establish behavior of the vendor cloud or Windows.

Public upstream snapshot: commit `7dc1199ca663159fe57770a0b8b3ca78b715c908`, package version 0.3.6 in main (not an assertion about the user's installed version).
Sources: [server](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/server.ts), [schemas](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/tools/schemas.ts), [remote README](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/README.md), [local integration](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/desktop-commander-integration.ts), [remote channel](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/remote-channel.ts), [MQTT transport](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/mqtt/mqtt-transport.ts).

## Catalog

### Configuration (2)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `get_config` | none | Inspect configuration, client history, OS and version; sensitive metadata | Upstream passthrough; deny by default | DC config / host metadata | PASS structured config + text |
| `set_config_value` | key, value | Change shell, allowedDirectories, blockedCommands, read/write line limits, telemetry; empty allowedDirectories means unrestricted | Do not expose policy mutation to remote client | DC writable test profile / expands authority | PASS temporary line limit 300 |

### Filesystem and documents (9)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `read_file` | path; isUrl, offset, length, options, sheet, range | Line pagination including negative tail; URL fetch; Excel ranges; PDF page/text/images; DOCX outline/XML; image content | Passthrough; file read and URL fetch need distinct policies | DC parsers / secret and URL exposure | PASS text, tail, PNG, PDF, DOCX, XLSX and missing-file error |
| `read_multiple_files` | paths[] | Parallel text/image reads; individual failures isolated | Passthrough; check every path | DC paths / batch scope | PASS two text blocks, partial failure |
| `write_file` | path, content; mode | Rewrite/append; text, Excel JSON, new DOCX from Markdown | Passthrough; ask, bounded size | DC converters / overwrite | PASS text, DOCX and XLSX creation |
| `write_pdf` | path, content; outputPath, options | Markdown PDF creation; page insert/delete operations; HTML/CSS/SVG; local image paths | Optional specialist upstream; ask | DC PDF library / local references | PASS delete one page and reread. Rendering untested |
| `create_directory` | path | Recursive directory creation | Passthrough; ask | DC filesystem / directory mutation | PASS created subdirectory |
| `list_directory` | path; depth | Recursive listing, default depth 2; nested directories limited to 100 entries | Passthrough; scoped read | DC filesystem / name leakage | PASS nested file visible |
| `move_file` | source, destination | Move/rename within authorized directories | Passthrough; ask for both paths | DC filesystem / both roots | PASS moved file and read destination |
| `get_file_info` | path | Metadata, line positions, worksheet dimensions | Passthrough; scoped read | DC filesystem / metadata disclosure | PASS 16 bytes, 3 lines |
| `edit_block` | file_path; old_string, new_string, expected_replacements, range, content, options | Exact text replacement, DOCX XML edits, Excel ranges; expected count default 1 | Passthrough; ask | DC filesystem / destructive substitution | PASS one text replacement. Office editing untested |

### Search sessions (4)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `start_search` | path, pattern; searchType, filePattern, ignoreCase, literalSearch, contextLines, maxResults, includeHidden, earlyTermination, timeout_ms | Streaming file or content search; regex/literal; remote wait capped 3 s | Passthrough; scope and quotas | DC search backend / traversal and workload | PASS returned search handle |
| `get_more_search_results` | sessionId; offset, length | Paged results including tail | Bind search handle to authenticated principal/session | Live search / handle ownership | PASS offsets 0 and 2 |
| `stop_search` | sessionId | Stop own search; final results retained temporarily | Bind handle; cancel own search | Search state / cancellation race | PASS stop acknowledged. Search already complete |
| `list_searches` | none | Active searches, patterns and runtime | Only own sessions | Search state / patterns visible | PASS running and completed snapshots |

### Terminal and process sessions (7)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `start_process` | command; shell, timeout_ms, verbose_timing | Shell/REPL, prompt detection, timing, PID, 3 s remote wait; process may continue | Ask; OS containment; never infer safety from cwd | DC shell / arbitrary code authority | PASS delayed stdout and live stdin |
| `read_process_output` | pid; offset, length, timeout_ms, verbose_timing | Incremental output or absolute/tail lines; bounded wait | Own handle only; output may contain secrets | Live child / PID reuse | PASS READY and LATER |
| `interact_with_process` | pid, input; timeout_ms, wait_for_prompt, verbose_timing | Interactive stdin/REPL; bounded wait | Ask; same ownership as start | Live child / arbitrary input | PASS marker round trip |
| `force_terminate` | pid | End a terminal session | Own handle only | Live child / termination authority | PASS no active session afterward |
| `list_sessions` | none | List terminal sessions and blocked/runtime state | Only own sessions | DC terminal registry / process metadata | PASS active and empty |
| `list_processes` | none | OS process list and resource metadata | Sensitive read; ask | OS process API / global visibility | PASS disposable PID namespace only |
| `kill_process` | pid | Terminate arbitrary OS process | Deny by default; separate explicit policy | OS process API / arbitrary termination | PASS own identified sleep fixture only |

### Local diagnostics (2)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `get_usage_stats` | none | Tool success/failure and timing | Prefer local aggregate diagnostics | DC counters / behavior disclosure | PASS aggregate text |
| `get_recent_tool_calls` | maxResults, since, toolName | Local history with arguments/outputs; max 1000; outputs over 4 KiB omitted | Do not export raw history by default | DC history / raw arguments and results | PASS one synthetic record |

### Cloud control plane (6)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `list_devices` | none | Account device inventory/online state | Gateway-level feature, not upstream tool | Hosted identity / device enumeration | Catalog only. No shared directory |
| `who_am_i` | none | Identity and monthly usage percentage | Local operator/authorized principal status, no artificial billing dependency | Hosted account / billing data | Catalog only. Local status differs |
| `get_tool_result` | call_id | Poll long-running remote call | P0: durable bounded result lifecycle; no automatic duplicate execution | Hosted queue / result disclosure | Analog tested via tasks/result |
| `list_remote_tool_calls` | limit | Recent asynchronous calls, 1–50 | P0: own calls only | Hosted queue / history leakage | Analog tested via tasks/list |
| `shutdown` | deviceId | Stop remote agent, not OS | Explicit owner action only | Hosted control / denial of service | Local stop and revoke tested. No remote stop |
| `review_device_call` | tool_name, arguments, summary, likely_reason, client_error | AI-app block or local confirmation review panel; review itself does not run | P0: one-use local approval; do not bypass AI-client blocks | Hosted UI / social engineering | Local nonce tested. No hosted review |

### Vendor support (3)

| Tool | Key arguments | Observed/documented semantics | Gateway decision | Dependency and trust boundary | Actual result |
| --- | --- | --- | --- | --- | --- |
| `search_remote_support` | kind, query, support_case_id | Official help center search | Out of scope | Vendor database / query privacy | Catalog only |
| `read_remote_support_article` | article_id, support_case_id | Help center article | Out of scope | Vendor database / untrusted content | Catalog only |
| `report_remote_support_outcome` | outcome, resolution, support_case_id; detail, attempted articles | Support case outcome reporting | Out of scope | Vendor ticket system / external write | Catalog only |

## Remote architecture observations

- Public client README describes OAuth device authorization, browser verification code, persistent local session bound to approved backend endpoints, redirect refusal, and explicit logout/revoke.
- The remote client source implements Supabase Realtime and MQTT delivery, plus reconnect recovery. MQTT requires mqtts and separates device-specific call notification and result topics. The transport implementation alone does not reveal the full hosted service or prove how a specific account is routed.
- Local integration creates an MCP client over stdio and supervises close/error events. The upstream tool handler list includes local feedback and UI events/review flows beyond the 33 app tools.
- The remote app exposes a separate asynchronous call ID from terminal PID or search session ID. Long-running operations must not be blindly retried after a timeout.
- Source README states POSIX 0600 credential files; Windows uses profile ACLs without a custom owner-only ACL. Our DPAPI vault is an independent design.
- CLI documented flags: --logout, --no-persist-session, --disable-no-sleep, --debug, --help. Logout and disconnect/revocation differ; user intent must be preserved.

## Independent verification and design implications

The installed 0.3.6 npm release points to the same gitHead as the source
above. Compared all local input keys against the connected app definitions.
After accounting for remote deviceId and local origin, the 24 names and
property sets matched. **start_process requires timeout_ms locally** even
though the remote signature marks it optional. Never synthesize origin or
forward deviceId as a tool argument. Discovery used the actual 24 schemas,
checked under JSON Schema 2020-12. The harness validates each fixture payload
before sending. This is no guarantee of equivalent ranges, defaults, hidden
fields, original cloud timeouts or presentation.

* The local server emits tool-specific text blocks, optional structured data
  and image blocks. A multi-read can succeed with a per-path error embedded
  in text. A single missing file yielded isError. Preserve both results.
* The [integration adapter](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/desktop-commander-integration.ts)
  owns a long-lived stdio client, a separate recovery loop and a 30 minute
  plus 30 second tool-call timeout. Short remote waits do not bound the
  underlying process lifetime. Immediate RPC, delayed result, terminal PID
  and search session have different meanings.
* The [channel](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/remote-channel.ts)
  treats Supabase broadcast, MQTT and recovery as call signals. The source
  includes a private subscription, retry delays from 1 to 120 seconds,
  recovery in batches of 100 and a conditional pending-to-executing claim.
  Ambiguous claims can require reading current state. MQTT uses an exact
  device topic, TLS and QoS 1, checks subscription acknowledgement and
  rejects retained notifications. Feature flags affect execution. The
  presence of this code cannot establish production routing, retention,
  delivery guarantees, entitlement enforcement or server-side access rules.
* The public device flow pairs a machine using browser approval. Client
  authorization at the MCP URL is a different trust decision. Gateway uses
  an operator-provisioned agent verifier and a separate bearer or [OAuth
  principal](../oauth.md). There is no shared vendor database or billing API.
  The Worker never persists tool results. A broken link requires client
  reinitialization. Only explicitly enabled [tasks](../tasks.md) can outlive it.
* The connected app describes a review UI that does not itself execute.
  No live review, account history, vendor support or device operation was
  requested. [ChatGPT Remote](https://github.com/RawsTourix/chatgpt-remote-plugin)
  supplies workflow instructions for a separately authorized connector.
  Local approvals here are generated from the exact tool and arguments.
  Neither client blocks nor previous approvals are reusable permissions.
* Gateway does not track the ownership of raw Desktop Commander PIDs.
  Restrict the provider to a single purpose-built OS environment. Never
  export kill_process, unrestricted commands or policy mutation on a
  workstation. The [native alternative](../native.md) uses process-local
  random handles and fixed profiles. No client-supplied PID is accepted.

## Additional lifecycle and diagnostics evidence

Reviewed 2026-12-15, public pinned client source plus published release
notes and help articles. No vendor runtime or workstation was accessed.
The source revision matches the earlier 0.3.6 inventory; the help and
release pages are mutable, and historical notes do not establish current
production behavior.

| Source | Observation | Gateway decision |
| --- | --- | --- |
| [Launcher README](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/scripts/remote/README.md), [Windows launcher](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/scripts/remote/remote-windows.ps1) | Reuses compatible Node, checks downloaded runtime hash, requests approval when missing, refreshes PATH, distinguishes Ctrl+C and errors; normal agent runs without elevation | Reuse runtime detection and recovery principles, not execution of a mutable main-branch script or latest dependency |
| [Device log](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/diagnostics/device-log.ts) | Console interception strips tool payloads from persistent logs; weekday-based rotation, 1 MiB per file and three files per weekday, bounded line sizes and write failures | Independent allowlisted log events, bounded local storage, explicit full console debug only |
| [Diagnostic report](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/diagnostics/report.ts), [redaction](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/diagnostics/redact.ts) | Checks versions, network stages, WebSocket/heartbeat, server time and process state; masks common identifiers and credentials | Minimal local health report with DNS/TLS/transport/clock checks and safe export; no arbitrary process inventory or automatic upload |
| [Remote CLI](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/main/src/npm-scripts/remote.ts) | Report mode offers local-only option; persisted sessions, logout and sleep flags | Keep report local by default, no extra logging flags; logout/revoke distinct from stopping |
| [Historical releases](https://github.com/wonderwhy-er/DesktopCommanderMCP/releases) | Documented half-open socket recovery (#520, #528), output buffer bound (#503), parallel-load stalls (#535), explicit overwrite mode (#546), history size cap (#441); indexed later notes mention refresh-token rotation persistence (#710) and concurrent configuration writes (#679) | Regression tests for suspend/resume, parallel calls, bounded output, atomic configuration/token updates, write intent and log rotation; do not infer current defects |
| [Help: offline](https://desktopcommander.app/help/troubleshooting/remote-cant-find-computer), [issue #661](https://github.com/wonderwhy-er/DesktopCommanderMCP/issues/661) | Availability depends on active agent; a reported online device had failing tool calls | End-to-end synthetic echo and distinct transport/upstream readiness; issue is a user report, not established root cause |
| [Launcher FAQ](https://desktopcommander.app/help/devices/launcher-faq) | Public help mentions background launcher, ordinary signed-in Windows user and sleep/resume checks | Optional tray/autostart later only if justified; no mandatory GUI or OS power setting modification |
| [Help: safety checks](https://desktopcommander.app/help/troubleshooting/tool-call-blocked-by-safety-checks), [command denied](https://desktopcommander.app/help/troubleshooting/command-not-allowed) | Client refusal differs from local policy and OS failure | Keep layers distinct; never claim a missing local event proves a client block; never bypass client restrictions |

The installer/diagnostic source files above were inspected at the pinned
revision; some help pages and newer release details were available only
through indexed excerpts. Hosted backend implementation, current server
policies, production delivery guarantees and actual quota accounting are
not established by these public materials. Do not copy vendor telemetry,
billing, hosted support, shared account directories or proprietary service
protocols. Focus on reliable independent self-hosting.
