# Genesis IV — operator logging and diagnostics

Status: proposed requirements, not implemented. Logging is a cross-cutting
subsystem for installer, local agent, enrollment, upstream manager and relay.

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

INFO shows lifecycle, important warnings and tool call outcomes; DEBUG
adds safe technical context, not raw requests or responses. Support WARNING
and ERROR filtering and a plain console mode. Log tool start, permission
decision, completion/error/cancellation, duration and optional byte counts;
distinguish gateway policy rejection, user denial and upstream error.
Long tasks should show start, coarse progress (throttled), cancellation,
completion and result retrieval without logging payloads. Match events with
a locally generated noncredential correlation ID. Concurrent operations
must not corrupt event attribution. No implicit retries of tool calls.

## Privacy and storage

Never record secrets, API keys, invite codes, approval codes, auth headers,
OAuth codes/state/refresh tokens, raw URLs with query strings, full local
paths, command lines, environment variables, tool arguments or results,
file contents, screenshots, raw exception messages or subprocess streams.
Do not include raw identifiers or upstream names in shareable diagnostics
without explicit reviewed opt-in. DEBUG never overrides secret exclusions.
Sensitive data can remain valid long after the event. Never request raw logs
from users when a minimized diagnostic report suffices.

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
  persisting payloads. Optional call details belong to separately reviewed
  local ephemeral inspection, not unrestricted DEBUG or exported logs.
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
any log sink. This fixture is a regression workload, not a production
rate estimate or an assertion that our gateway needs the same presence
protocol as Desktop Commander.

## Acceptance tests

- Simulate connection loss, close code 1006, timeout, refused auth, degraded
  upstream, successful recovery, repeated failures and normal shutdown.
  Verify ordering, attempts, backoff, durations and bounded output.
- Exercise concurrent tool starts, success, rejection, timeout, cancellation
  and background task results. Verify independent correlation and no
  arguments/results in any severity, including DEBUG.
- Inject synthetic secrets into URLs, tool names, exception messages,
  upstream output, command arguments and nested request fields. Assert
  console, file, relay and exported diagnostics exclude every canary.
  Exercise escape/control characters, long inputs and log injection.
- Test rotation, access permissions, disk-full behavior, shutdown flush,
  Windows terminal encodings, redirected output and JSON event parsing.
- Ensure a revoked or unrelated principal cannot read another deployment's events.
  Test long-running reconnect and high-call-volume bounds.

Treat user-readable logs and privacy-safe diagnostics as release gates,
not optional polish. No claim of implementation until tests pass.
