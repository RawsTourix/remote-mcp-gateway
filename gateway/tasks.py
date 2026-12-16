"""Experimental MCP 2025-11-25 tasks. Local volatile state, one paired principal."""

import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import secrets
import time

from .events import emit

from .manager import Manager

ACTIVE = 4
RECORDS = 32
DEADLINE = 900
MAX_RESULT = 8 * 1024**2
MAX_TOTAL = 16 * 1024**2
CHUNK = 384 * 1024
RELATED = "io.modelcontextprotocol/related-task"
CAPABILITY = {"list": {}, "cancel": {}, "requests": {"tools": {"call": {}}}}
METHODS = {"tasks/get", "tasks/list", "tasks/result", "tasks/cancel"}


def now():
    return datetime.now(timezone.utc).isoformat()


def problem(code, message, **data):
    return {
        "error": {"code": code, "message": message, **({"data": data} if data else {})}
    }


@dataclass
class Record:
    ttl: int
    correlation: str = field(default_factory=lambda: secrets.token_hex(6))
    last_report: float = 0
    label: str = ""
    key: str = field(default_factory=lambda: secrets.token_hex(24))
    created: str = field(default_factory=now)
    updated: str = field(default_factory=now)
    state: str = "working"
    message: str = "Awaiting local dispatch"
    data: bytes = b""
    failure: dict | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task | None = None
    expiry: asyncio.TimerHandle | None = None

    def view(self):
        return dict(
            taskId=self.key,
            status=self.state,
            statusMessage=self.message,
            createdAt=self.created,
            lastUpdatedAt=self.updated,
            ttl=self.ttl,
            pollInterval=1000,
        )

    async def progress(self, value, total=None, message=None):
        # Never echo arbitrary upstream progress messages into the task list.
        if not self.done.is_set() and math.isfinite(value):
            if time.monotonic() - self.last_report >= 5:
                emit("progress", tool=self.label, call=self.correlation, category="tasks")
                self.last_report = time.monotonic()
            self.message = f"Progress {value:g}"
            if total is not None and math.isfinite(total):
                self.message += f" of {total:g}"
            self.updated = now()

    def finish(self, state, message, failure=None):
        if not self.done.is_set():
            self.state, self.message, self.updated = state, message, now()
            self.failure = failure
            emit("task_end", tool=self.label, call=self.correlation, category="tasks", state=state)
            self.done.set()

    def cancel(self):
        if not self.done.is_set():
            self.finish(
                "cancelled",
                "Cancelled locally. External effects may persist.",
                problem(-32800, "Task cancelled"),
            )
            self.worker.cancel()


class Operations:
    """Owned by run(), surviving transport churn but never a local process restart."""

    def __init__(self, servers, approve):
        self.servers = servers
        self.approve = approve
        self.owner = None
        self.records = {}
        self.running = set()
        self.names = {
            alias + "__" + name
            for alias, cfg in servers.items()
            for name in cfg.get("background", [])
        }

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.clear()

    async def bind(self, owner):
        if not isinstance(owner, str) or not re.fullmatch("[0-9a-f]{64}", owner):
            raise ValueError("missing owner")
        if owner != self.owner:
            await self.clear()
            self.owner = owner

    def expire(self, key):
        record = self.records.pop(key, None)
        if record:
            record.expiry.cancel()
            record.cancel()
            record.data = b""

    async def clear(self):
        self.owner = None
        for key in list(self.records):
            self.expire(key)
        await asyncio.gather(*self.running, return_exceptions=True)

    async def execute(self, record, params):
        try:
            # Separate lifetime. Interactive PID/search handles stay synchronous.
            async with Manager(self.servers, self.approve) as manager:
                result = await manager.dispatch(
                    "tools/call", params, timeout=DEADLINE, progress=record.progress
                )
            if record.done.is_set():
                return
            raw = json.dumps(
                result, separators=(",", ":"), ensure_ascii=False, allow_nan=False
            ).encode()
            if (
                len(raw) > MAX_RESULT
                or sum(len(r.data) for r in self.records.values()) + len(raw)
                > MAX_TOTAL
            ):
                record.finish(
                    "failed",
                    "Result storage limit. Check local effects.",
                    problem(-32002, "Result storage limit"),
                )
                return
            record.data = raw
            if result.get("isError"):
                record.finish("failed", "Tool reported an error")
            else:
                record.finish("completed", "Result available")
        except asyncio.CancelledError:
            record.finish(
                "cancelled", "Cancellation requested", problem(-32800, "Cancelled")
            )
        except (UnicodeError, json.JSONDecodeError):
            record.finish(
                "failed", "Invalid upstream data", problem(-32002, "Invalid result")
            )
        except ValueError:
            record.finish(
                "failed", "Invalid or denied", problem(-32602, "Invalid or denied")
            )
        except Exception:
            record.finish(
                "failed",
                "Outcome unknown. Inspect local state before retrying.",
                problem(-32001, "Outcome unknown"),
            )

    def submit(self, manager, params):
        options = params["task"]
        if not isinstance(options, dict) or options.keys() - {"ttl"}:
            raise ValueError
        ttl = options.get("ttl", 1200000)
        if type(ttl) is not int or ttl <= 0:
            raise ValueError
        args = {k: v for k, v in params.items() if k != "task"}
        if not isinstance(args.get("name"), str) or args["name"] not in self.names:
            return problem(-32601, "Task augmentation unavailable")
        manager.check_call(args, background=True)
        if len(self.running) >= ACTIVE or len(self.records) >= RECORDS:
            return problem(-32000, "Local task capacity reached")
        record = Record(min(ttl, 1200000))
        record.label = args["name"]
        emit("submitted", tool=record.label, call=record.correlation, category="tasks")
        self.records[record.key] = record
        record.expiry = asyncio.get_running_loop().call_later(
            record.ttl / 1000, self.expire, record.key
        )
        record.worker = asyncio.create_task(self.execute(record, args))
        self.running.add(record.worker)
        record.worker.add_done_callback(self.running.discard)
        return {
            "result": {
                "task": record.view(),
                "_meta": {RELATED: {"taskId": record.key}},
            }
        }

    def read(self, params):
        uri = params["uri"]
        match = re.fullmatch(
            r"gateway-task://result/([0-9a-f]{48})/(0|[1-9][0-9]?)", uri
        )
        record = match and self.records.get(match[1])
        if not record or params.keys() - {"uri", "_meta"}:
            raise ValueError
        start = int(match[2]) * CHUNK
        if start >= len(record.data):
            raise ValueError
        blob = base64.b64encode(record.data[start : start + CHUNK]).decode()
        return {
            "result": {
                "contents": [
                    dict(uri=uri, mimeType="application/octet-stream", blob=blob)
                ]
            }
        }

    async def request(self, owner, manager, method, params):
        if not self.owner or owner != self.owner:
            raise ValueError
        if method == "tools/call":
            return self.submit(manager, params)
        if method == "resources/read":
            return self.read(params)
        if method == "tasks/list" and not params.keys() - {"_meta"}:
            return {"result": {"tasks": [r.view() for r in self.records.values()]}}
        key = params.get("taskId")
        if not isinstance(key, str) or params.keys() - {"taskId", "_meta"}:
            raise ValueError
        record = self.records.get(key)
        if not record:
            raise ValueError
        if method == "tasks/cancel":
            if record.done.is_set():
                raise ValueError
            record.cancel()
        if method in ("tasks/get", "tasks/cancel"):
            return {"result": record.view()}
        if method != "tasks/result":
            raise ValueError
        emit("retrieve", tool=record.label, call=record.correlation, category="tasks/result")
        await record.done.wait()
        if self.records.get(key) is not record:
            raise ValueError
        if record.failure:
            return record.failure
        if len(record.data) > 1000000:
            return problem(
                -32002,
                "Read result via resources/read",
                uriPrefix=f"gateway-task://result/{key}/",
                chunks=math.ceil(len(record.data) / CHUNK),
                sha256=hashlib.sha256(record.data).hexdigest(),
            )
        return {
            "result": {**json.loads(record.data), "_meta": {RELATED: {"taskId": key}}}
        }
