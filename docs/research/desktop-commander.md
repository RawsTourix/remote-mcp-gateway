# Desktop Commander capability map — 2026-12-13

## Scope and evidence

This is a clean-room interoperability/requirements study, not a clone. The 33 names below were checked against the currently connected Remote Desktop Commander app tool catalog. Twenty-four are device-executed tools (all also present in the upstream local server), six are remote control/review operations and three are vendor support operations. All device tools accept optional deviceId (required if multiple devices are online). Arguments are summarized, not a normative JSON Schema. No user device, live tool history, filesystem, credentials, shell or processes were accessed. No runtime claims are made from schema inspection alone.

Public upstream snapshot: commit `7dc1199ca663159fe57770a0b8b3ca78b715c908`, package version 0.3.6 in main (not an assertion about the user's installed version).
Sources: [server](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/server.ts), [schemas](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/tools/schemas.ts), [remote README](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/README.md), [local integration](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/desktop-commander-integration.ts), [remote channel](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/remote-channel.ts), [MQTT transport](https://github.com/wonderwhy-er/DesktopCommanderMCP/blob/7dc1199ca663159fe57770a0b8b3ca78b715c908/src/remote-device/mqtt/mqtt-transport.ts).

## Catalog

### Configuration (2)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `get_config` | none | Inspect configuration, client history, OS and version; sensitive metadata | Upstream passthrough; deny by default |
| `set_config_value` | key, value | Change shell, allowedDirectories, blockedCommands, read/write line limits, telemetry; empty allowedDirectories means unrestricted | Do not expose policy mutation to remote client |

### Filesystem and documents (9)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `read_file` | path; isUrl, offset, length, options, sheet, range | Line pagination including negative tail; URL fetch; Excel ranges; PDF page/text/images; DOCX outline/XML; image content | Passthrough; file read and URL fetch need distinct policies |
| `read_multiple_files` | paths[] | Parallel text/image reads; individual failures isolated | Passthrough; check every path |
| `write_file` | path, content; mode | Rewrite/append; text, Excel JSON, new DOCX from Markdown | Passthrough; ask, bounded size |
| `write_pdf` | path, content; outputPath, options | Markdown PDF creation; page insert/delete operations; HTML/CSS/SVG; local image paths | Optional specialist upstream; ask |
| `create_directory` | path | Recursive directory creation | Passthrough; ask |
| `list_directory` | path; depth | Recursive listing, default depth 2; nested directories limited to 100 entries | Passthrough; scoped read |
| `move_file` | source, destination | Move/rename within authorized directories | Passthrough; ask for both paths |
| `get_file_info` | path | Metadata, line positions, worksheet dimensions | Passthrough; scoped read |
| `edit_block` | file_path; old_string, new_string, expected_replacements, range, content, options | Exact text replacement, DOCX XML edits, Excel ranges; expected count default 1 | Passthrough; ask |

### Search sessions (4)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `start_search` | path, pattern; searchType, filePattern, ignoreCase, literalSearch, contextLines, maxResults, includeHidden, earlyTermination, timeout_ms | Streaming file or content search; regex/literal; remote wait capped 3 s | Passthrough; scope and quotas |
| `get_more_search_results` | sessionId; offset, length | Paged results including tail | Bind search handle to authenticated principal/session |
| `stop_search` | sessionId | Stop own search; final results retained temporarily | Bind handle; cancel own search |
| `list_searches` | none | Active searches, patterns and runtime | Only own sessions |

### Terminal and process sessions (7)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `start_process` | command; shell, timeout_ms, verbose_timing | Shell/REPL, prompt detection, timing, PID, 3 s remote wait; process may continue | Ask; OS containment; never infer safety from cwd |
| `read_process_output` | pid; offset, length, timeout_ms, verbose_timing | Incremental output or absolute/tail lines; bounded wait | Own handle only; output may contain secrets |
| `interact_with_process` | pid, input; timeout_ms, wait_for_prompt, verbose_timing | Interactive stdin/REPL; bounded wait | Ask; same ownership as start |
| `force_terminate` | pid | End a terminal session | Own handle only |
| `list_sessions` | none | List terminal sessions and blocked/runtime state | Only own sessions |
| `list_processes` | none | OS process list and resource metadata | Sensitive read; ask |
| `kill_process` | pid | Terminate arbitrary OS process | Deny by default; separate explicit policy |

### Local diagnostics (2)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `get_usage_stats` | none | Tool success/failure and timing | Prefer local aggregate diagnostics |
| `get_recent_tool_calls` | maxResults, since, toolName | Local history with arguments/outputs; max 1000; outputs over 4 KiB omitted | Do not export raw history by default |

### Cloud control plane (6)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `list_devices` | none | Account device inventory/online state | Gateway-level feature, not upstream tool |
| `who_am_i` | none | Identity and monthly usage percentage | Local operator/authorized principal status, no artificial billing dependency |
| `get_tool_result` | call_id | Poll long-running remote call | P0: durable bounded result lifecycle; no automatic duplicate execution |
| `list_remote_tool_calls` | limit | Recent asynchronous calls, 1–50 | P0: own calls only |
| `shutdown` | deviceId | Stop remote agent, not OS | Explicit owner action only |
| `review_device_call` | tool_name, arguments, summary, likely_reason, client_error | AI-app block or local confirmation review panel; review itself does not run | P0: one-use local approval; do not bypass AI-client blocks |

### Vendor support (3)

| Tool | Key arguments | Observed/documented semantics | Gateway decision |
| --- | --- | --- | --- |
| `search_remote_support` | kind, query, support_case_id | Official help center search | Out of scope |
| `read_remote_support_article` | article_id, support_case_id | Help center article | Out of scope |
| `report_remote_support_outcome` | outcome, resolution, support_case_id; detail, attempted articles | Support case outcome reporting | Out of scope |

## Remote architecture observations

- Public client README describes OAuth device authorization, browser verification code, persistent local session bound to approved backend endpoints, redirect refusal, and explicit logout/revoke.
- The remote client source implements Supabase Realtime and MQTT delivery, plus reconnect recovery. MQTT requires mqtts and separates device-specific call notification and result topics. The transport implementation alone does not reveal the full hosted service or prove how a specific account is routed.
- Local integration creates an MCP client over stdio and supervises close/error events. The upstream tool handler list includes local feedback and UI events/review flows beyond the 33 app tools.
- The remote app exposes a separate asynchronous call ID from terminal PID or search session ID. Long-running operations must not be blindly retried after a timeout.
- Source README states POSIX 0600 credential files; Windows uses profile ACLs without a custom owner-only ACL. Our DPAPI vault is an independent design.
- CLI documented flags: --logout, --no-persist-session, --disable-no-sleep, --debug, --help. Logout and disconnect/revocation differ; user intent must be preserved.

## Genesis compatibility and gaps

Genesis already discovers and routes namespaced upstream tool schemas using the SDK and explicit local policies. This is not equivalent to 24/24 actual Desktop Commander compatibility: actual upstream tests are outstanding. Avoid importing hundreds of npm dependencies into gateway core; keep the upstream optional and separately isolated.

P0 acceptance gates:
1. Verify actual ChatGPT registration and OAuth profile before designing around the existing connector. No impersonation of the vendor, reuse of its credentials, or bypass of its quotas.
2. Test all 24 upstream tools on synthetic files in a disposable Windows VM with a pinned version; do not use account history or real documents. Record per-tool schema, output shape, timings, errors, approval and cancellation behavior.
3. Add bounded asynchronous call state with explicit pending/running/completed/failed/cancelled/unknown outcomes, owned by authenticated principal and device. Correlate remote call ID separately from process/search handles; never rerun uncertain side effects. Define retention, quota, revocation, restart recovery and terminal outcomes. Preserve standard MCP semantics; custom polling tools only where needed.
4. Test approval challenges, session ownership and upstream process lifetimes; prevent a desktop automation tool from interacting with its own approval interface. Do not implement configuration mutation as a way to change local permissions remotely.
5. Test text, image, structured, PDF/DOCX/Excel, large payloads and progressive output with current 1 MiB envelope; evaluate chunking/streaming only where justified.

P1: multi-device routing (per-principal authorization), quota-free self-hosted diagnostics, explicit device revocation and shutdown, standard OAuth, stateless protocol compatibility and Worker idle cost. P2: optional Python-native file/search/process server only if removing Desktop Commander dependencies or gaining stronger containment justifies it. WindowsMCP remains an independent GUI automation provider.

No implementation or live compatibility is claimed by this inventory. The closed cloud backend, production network behavior, actual client-side review UI and installed version remain unverified. The support search did not return a complete technical catalog; the connected app definitions and pinned public source are the basis of this study.
