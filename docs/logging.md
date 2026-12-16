# Genesis IV — operator logging and diagnostics

## Current implementation

Use `.\gateway.cmd run` for normal operation. Append `--debug` for
protocol and result sizes or `--debug-full` for private inspection.
The latter requires interactive streams and typing INSPECT. Payloads are
escaped, masked and capped at 4096 displayed characters. Never use this
on a recorded terminal. Third-party secrets may be present.

Agent events use local console time and UTC JSON Lines in the private
profile. Keep at most five 2 MiB files including the active file.
With the agent stopped, the owner can archive or remove only events.jsonl
and its numbered backups. Run `.\gateway.cmd diagnose` for a separate
local JSON report including safe recent link states and counts from the
active file. Review it before sharing. No telemetry or automatic upload.
The installer reports fixed console stages separately. The relay adds no
application log storage. Programmatic thresholds, fleet reporting and
configurable retention are outside the current CLI.

The following sections preserve the underlying requirements and examples.
See [evidence and limitations](genesis-iv.md).

## User experience

Default output is a readable local console with local time (including date
on rollover), severity, component, short event and actionable explanation.
Use English stable event identifiers, optionally localized presentation.
Color and Unicode are optional, with plain-text fallback for redirected
output and older Windows terminals. Do not rely on icons or color alone.

Connection lifecycle must distinguish starting, connecting, authenticated,
ready, degraded, offline, backing off, reconnecting and stopped. A connected
socket is not evidence of a usable MCP session or healthy upstreams.
Distinguish transport health, enrollment/authentication state, upstream
availability and tool execution. Show retry attempt, actual next retry
delay, elapsed outage and recovery summary. Use the transport's real state
and existing backoff; never log an invented successful recovery. Surface
normal shutdown separately from errors. Repeated identical failure events
are aggregated with a count and periodic summary, not silently lost.

Provide explicit stage start/end/failure and progress heartbeats for long
installation and deployment steps. Distinguish dependency, DNS, TLS,
WebSocket, authorization, quota, version, policy and upstream failures using
stable error categories where determinable. Unknown causes remain unknown.
Show a safe suggested corrective action instead of unfiltered exceptions.

## Structured events

Use a central Python standard-library logging interface, with typed event
fields and separate formatting/handlers; evaluate a compatible minimal
structured interface on the JS relay. Prefer an allowlist of safe fields
over regex-only redaction of arbitrary strings. Example fields: UTC timestamp,
severity, event name, component, local correlation ID, connection attempt,
duration_ms, bounded numeric size/count, close code, error category, outcome.
Use monotonic time for durations. Unknown fields are dropped, not serialized.
Escape control characters and limit text lengths. Names originating from
upstreams are untrusted; use validated local alias or optional sanitized
tool name. Session IDs and credentials are not correlation IDs.

INFO shows lifecycle, important warnings and tool call outcomes. Support
WARNING and ERROR filtering and a plain console mode. Every request event
includes the validated local upstream alias, operation type (e.g. process
start, process output, file read, file write, directory list), and tool
name where safely available, in addition to its correlation ID. For generic
upstreams, use the actual MCP method and tool name, not a guessed semantic
category derived from tool descriptions or command text. A correlation ID
alone is not a useful explanation of what happened. Log tool start, permission
decision, completion/error/cancellation, duration and optional byte counts;
distinguish gateway policy rejection, user denial and upstream error.
Long tasks should show start, coarse progress (throttled), cancellation,
completion and result retrieval without logging payloads. Match events with
a locally generated noncredential correlation ID. Concurrent operations
must not corrupt event attribution. No implicit retries of tool calls.

## Operator-selected detail levels

Keep the public CLI to two additional logging flags:

| Option | Console behavior |
| --- | --- |
| Default | Safe lifecycle and call summaries |
| `--debug` | Safe technical details and diagnostic categories |
| `--debug-full` | Debug plus explicit local inspection of tool arguments and results |

Keep detailed payload inspection separate from the normal event pipeline.
Before enabling it, warn that tool payloads can contain personal files,
command text, credentials and other confidential information; require
explicit acknowledgement. Default to a private interactive console, not
redirected output, automatic file logging, relay logging or telemetry.
Persistent payload capture is out of scope for the initial release.
Exclude payload inspection from diagnostic export. Escape terminal control characters and enforce
bounded rendering; label truncation and offer reviewed local inspection
rather than silently claiming complete display of oversized/binary results.

## Privacy and storage

Never log gateway-controlled credentials, API keys, approval codes, auth
headers, OAuth codes/state/refresh tokens or raw authentication traffic,
regardless of level. Never dump process environment, provider credentials
or raw infrastructure exceptions. Normal events, DEBUG and diagnostic
exports exclude command text, full paths, tool arguments/results, file
contents, screenshots and subprocess streams. Explicit payload inspection
is the narrow local exception for arguments/results; arbitrary tool
content can itself contain secrets and cannot be reliably sanitized.
Prevent known gateway secret values from appearing in any sink, but do
not promise that arbitrary user secrets are detectable. Do not use
payload capture with sensitive workloads or a shared/recorded console.
Sensitive data can remain valid long after an event. Prefer minimized
diagnostics when sharing logs.

Default to local-only logs. No telemetry upload, cloud log forwarding or
automatic support submission. Keep any optional file logs in the private
profile with appropriate OS permissions. Use bounded rotating storage
(evaluate 5 files of 2 MiB each as a starting point), configurable retention,
and deletion/export controls. Logging failure (disk full, permission denied)
must not compromise authorization or prevent emergency stop; emit a safe
bounded warning without recursive failure. Relay logging is limited to
operational events/aggregate counts; no cross-deployment event access or
payload persistence. Respect hosting quotas.

Provide a diagnostic export command generating a separate allowlisted,
redacted report with version, runtime, protocol, recent state transitions,
safe failure counts and test results. Preview locally before explicit
sharing. Omit identity, hostname, account, address and paths by default.
No network upload by the command itself.

## Native MCP operation outcomes

The native provider must return structured outcome fields for operations
whose semantics it owns. Preserve MCP compatibility: use standard
`isError` for actual tool execution errors, and declare output schemas
where supported. Distinguish request completion from job lifecycle.
For a process-like operation, report an opaque job handle, state
(running/succeeded/failed/cancelled/timed_out/unknown as applicable),
exit code only after a known exit, and measured duration. A successful
start returning a running job is not a successful process exit.
A successful status query may report a failed job; keep the query
outcome separate from the observed job outcome. Use monotonic timing,
owned handles and terminal state transitions. A lost connection does not
establish that a job failed or stopped; preserve unknown when necessary.
Do not infer exit codes from output text.

The gateway must forward third-party MCP results faithfully and cannot
guarantee the underlying semantics of arbitrary upstreams. Respect
structured errors and known schema contracts; otherwise report response
received, underlying outcome unknown. No automatic arbitrary shell
capability or expansion of native grants is implied by logging changes.

Illustrative console:

```text
[12:00:01] INFO  process.start #0042 native/start_process
[12:00:01] INFO  process.start #0042 returned job #007 | running | 240 ms
[12:00:04] INFO  process.poll  #0043 native/read_process_output | job #007
[12:00:04] INFO  process.poll  #0043 returned | job running | 2.4 KiB
[12:00:09] INFO  process.poll  #0044 native/read_process_output | job #007
[12:00:09] INFO  process.poll  #0044 returned | job succeeded | exit=0
[12:00:09] INFO  process.exit  job #007 | runtime 8.2 s
```

These labels and names illustrate a future provider contract, not existing
native tool signatures or a measured trace.

## Workload evidence and derived requirements

A privately supplied, UUID-pseudonymized Desktop Commander Remote 0.3.6
journal was analyzed locally as a reference workload. Only aggregate
measurements and synthetic examples are retained here; the source log,
commands, paths, identifiers and results are not repository artifacts.
This is an observational sample, not a benchmark of this gateway.

| Observed metric | Count |
| --- | ---: |
| UTF-8 file bytes | 963956 |
| Timestamped lines | 1036 |
| Tool calls / completion headers / result records | 211 / 211 / 211 |
| start_process | 124 |
| read_process_output | 58 |
| write_file | 14 |
| read_file | 10 |
| list_directory | 5 |
| Serialized arguments (bytes) | 320113 |
| Serialized result records (bytes) | 484104 |
| Serialized dispatch metadata (bytes) | 90681 |
| Process-still-running messages | 37 |
| Result text containing a Python traceback | 4 |
| Channel recreation attempts | 59 |
| Abnormal socket close 1006 reports | 20 |
| Subscription timeout reports | 16 |
| Expired-token reports | 7 |
| Failed offline-status update reports | 91 |

Arguments plus result records account for about 83.4% of the file.
These are serialized local-log bytes, not network traffic or Cloudflare
request counts. The sample has second-resolution time-of-day timestamps
without dates; do not infer precise request latency or outage durations.
All completion headers say completed, but some result bodies describe a
running process or a traceback. No top-level isError field is present in
the parsed sample. Do not infer operation success from a completion marker.
Concurrent requests of the same tool have overlapping lifetimes; completion
headers omit the request identifier, so exact pairing is ambiguous.

Derived requirements:
- Carry a noncredential local correlation identifier on every call event,
  including completion, denial, timeout, cancellation and error.
- Distinguish transport delivery, MCP result (including isError when
  provided), and actual underlying job/process state. Use an explicit
  unknown outcome if the provider cannot report it structurally. Never
  infer exit code from arbitrary output text or classify arbitrary result
  text as a trusted status message.
- Distinguish a tool returning a process handle from process completion.
  For supported jobs, track local job IDs separately from request IDs.
  Attribute polling and terminal states to the correct job.
- Render bounded call summaries (tool alias, safe request/job correlation,
  monotonic duration, outcome and numeric payload sizes) instead of
  persisting payloads by default. Optional call details belong to explicitly
  enabled local inspection as described above, not exported diagnostics.
- Record client/protocol/version once at session start or on change;
  avoid repeating unchanged dispatch metadata on each call.
- Reconnect independently of presence/status reporting. Distinguish
  authentication, socket, session and status update failures. Aggregate
  repeat errors; cancel obsolete backoff when the link has already healed.
  Do not retry a dispatched tool call merely because transport recovered.

Add synthetic fixtures covering at least 211 calls in the observed
proportions, concurrent same-name calls completed out of order, a
process-start/poll/exit sequence, a tool reporting a structured failure,
a response with unknown underlying outcome, and a reconnect storm with
at least 59 attempts and 91 status-update failures. Preserve bounded log
storage and verify that no synthetic secret or private payload reaches
normal logs or diagnostic exports. Test explicit inspection independently. This fixture is a regression workload, not a production
rate estimate or an assertion that our gateway needs the same presence
protocol as Desktop Commander.

## Acceptance tests

- Simulate connection loss, close code 1006, timeout, refused auth, degraded
  upstream, successful recovery, repeated failures and normal shutdown.
  Verify ordering, attempts, backoff, durations and bounded output.
- Exercise concurrent tool starts, success, rejection, timeout, cancellation
  and background task results. Verify independent correlation, meaningful
  operation labels on both request and completion, and structured native
  outcomes. No arguments/results in normal event sinks, including DEBUG.
- Inject synthetic secrets into URLs, tool names, exception messages,
  upstream output, command arguments and nested request fields. Assert
  normal console, file, relay and exported diagnostics exclude every canary.
  Test both flags: only full debug displays payloads, known gateway
  secrets stay excluded, no payload reaches regular sinks or exports,
  and full debug refuses noninteractive capture. Exercise
  escape/control characters, long inputs and log injection.
- Test rotation, access permissions, disk-full behavior, shutdown flush,
  Windows terminal encodings, redirected output and JSON event parsing.
- Ensure a revoked or unrelated principal cannot read another deployment's events.
  Test long-running reconnect and high-call-volume bounds.

Treat user-readable logs and privacy-safe diagnostics as release gates,
not optional polish. No claim of implementation until tests pass.
