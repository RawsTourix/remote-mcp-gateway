# Long operations for sessionful MCP clients

The pinned 1.30 SDK speaks [2025-11-25 experimental tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks).
The [2026-07-28 revision](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
moves tasks to [a separate extension](https://modelcontextprotocol.io/extensions/tasks/overview),
changes result retrieval and removes listing. The SDK warns that its current
experimental API is deprecated. Genesis II implements the earlier profile
for existing clients. Do not mix the two dialects. JSON polling works
without SSE. Ordinary synchronous clients keep the old behavior.

## Operator and client example

After initializing --demo, stop the agent. In config.json keep the generated
command and args. Set these fields in servers.demo, run check and restart.

```json
{
  "tools": {"echo": "allow", "count": "allow"},
  "background": ["count"]
}
```

The demo count fixture sleeps for the supplied seconds. This profile is
for lab use only. The basic smoke test expects an echo-only catalog, so
run it before this edit. A task needs both a permitted rule and explicit
background opt-in. Missing grants and invalid arguments are rejected before
task creation. Approval, when configured, happens locally once per job.

Use a connected SDK ClientSession named client. Confirm its initialize
response advertises tasks.requests.tools.call and the listed tool has
execution.taskSupport equal to optional.

```python
import asyncio
from mcp import types

async def count(client):
    api = client.experimental
    started = await api.call_tool_as_task("demo__count", {"seconds": 38}, ttl=120000)
    key = started.task.taskId
    while (state := await api.get_task(key)).status == "working":
        await asyncio.sleep((state.pollInterval or 1000) / 1000)
    return await api.get_task_result(key, types.CallToolResult)
```

In JSON-RPC use tools/call with task as a sibling of name and arguments.
Save result.task.taskId. Use tasks/get for the latest numeric upstream
progress in statusMessage, tasks/list for recovery, tasks/cancel for a
specific task and tasks/result to retrieve the original result. Each request
uses a new RPC ID. Poll first. Early result requests wait, subject to the
31-second transport deadline. Cancelling this wait leaves the job running.
A new session uses initialize again. DELETE ends synchronous state, leaving
explicit background jobs alive. Following an abrupt client loss, the sole
session can remain reserved for 300 seconds. Save the session ID privately.
If a submit response was lost, inspect tasks/list and local state. Never
blindly submit again. No durable idempotency key exists.

## Lifetime and storage

* Each task owns a fresh Manager. Use self-contained operations like a
  single build or computation. A separate job cannot assume a previous
  subprocess, PID, desktop search or stdin session. Keep interactive calls
  synchronous on one live stdio session. HTTP upstreams may retain their
  own state. Execution is limited to 900 s including approval. Cleanup can
  take additional time.
* Up to four active and 32 total records per agent. TTL starts at creation,
  defaults to 1,200,000 ms and is capped there. Shorter TTLs cancel and
  discard even running work. Final JSON is limited to 8 MiB per job and
  16 MiB total in local RAM. Limits apply after SDK decoding. No results
  are written to the cloud or disk by the task store.
* State transitions are working → completed, failed or cancelled.
  Tool errors preserve isError and content. Lost upstream replies become
  failed with outcome unknown. Cancellation cannot undo committed effects.
  A local restart loses all records. An unknown ID never proves failure.
* A generation digest binds the device and role verifiers or pinned OAuth
  identity/configuration. Reinitializing with the same generation can
  recover records across WSS reconnects. A different binding clears old
  state on the next frame. Local shutdown cancels jobs. Token revocation
  blocks retrieval and new calls after enforcement but cannot automatically
  stop an offline computation. Stop the local agent for containment.
* For a serialized result above 1,000,000 bytes, tasks/result returns the
  gateway-specific -32002 error with data.uriPrefix, chunks and sha256.
  Append decimal indices from zero to chunks minus one and use resources/read
  with each URI. Base64-decode contents[0].blob for each 384 KiB slice.
  Concatenate in order, verify the SHA-256 and decode UTF-8 JSON. Keep the
  same principal. Expiry removes chunk access too. This large-result fallback
  needs client support. Ordinary synchronous calls retain the 1 MiB limit.

See [integration tests](../tests/test_tasks.py) for SDK use, cancellation,
isolation, retention, rejoining, chunk reads and progress. Only numeric
progress is exposed. No arbitrary stdout or progress messages are streamed.
