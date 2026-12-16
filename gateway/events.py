"""Local allowlisted events. Payload inspection never enters logging."""
import asyncio
from collections import Counter
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import secrets
import sys
import time

from . import secrets as vault

current = ContextVar("events", default=None)
STATES = {"running", "failed", "succeeded", "unknown", "cancelled", "timed_out"}
LINK = {"starting", "connecting", "authenticated", "ready", "degraded", "offline",
        "backoff", "recovered", "stopped", "auth_refused", "dns", "tls", "timeout",
        "websocket", "quota", "identity_failed", "status_failed"}
COUNTERS = {"attempt", "delay_ms", "outage_ms", "duration_ms", "code", "count", "exit_code",
            "bytes", "job_ms", "protocol"}
CATEGORIES = {"list_directories":"directory.list", "create_directory":"directory.create",
              "job_start":"process.start", "job_stop":"process.stop", "job_input":"process.input",
              "job_output":"process.output", "list_files":"directory.list", "read_text":"file.read",
              "create_text":"file.create", "edit_text":"file.edit", "file_info":"file.info",
              "search_start":"search.start", "search_next":"search.page", "search_stop":"search.stop"}


ADVICE = {
    "dns": "Check DNS and network connectivity.",
    "tls": "Check the clock and certificate chain.",
    "auth_refused": "Verify pairing and revocation before restarting.",
    "identity_failed": "Check Worker version, origin and registration. No credential sent.",
    "degraded": "Check the configured server and route.",
    "quota": "Check Cloudflare usage and rate limits.",
    "websocket": "Check connectivity and Worker availability.",
    "timeout": "Inspect local state before retrying a call.",
}


class PrivateLog(RotatingFileHandler):
    warned = False

    def _open(self):
        path = Path(self.baseFilename)
        if os.path.lexists(path):
            vault.check(path)
        return open(path, "a", encoding="ascii",
                    opener=lambda p, flags: os.open(p, flags | getattr(os, "O_NOFOLLOW", 0), 0o600))

    def handleError(self, record):
        if not self.warned:
            self.warned = True
            with suppress(OSError):
                print("WARNING local log unavailable. Check disk and permissions.", file=sys.stderr)


class Events:
    def __init__(self, home, keys, debug=False, full=False):
        if full:
            if not all(s.isatty() for s in (sys.stdin, sys.stderr, sys.stdout)):
                raise PermissionError("Private terminal required")
            print("WARNING: arguments and results may contain files, commands and secrets. "
                  "Use only a private, unrecorded terminal.", file=sys.stderr)
            if input("Type INSPECT to continue: ") != "INSPECT":
                raise PermissionError("Cancelled")
        self.debug, self.full = debug or full, full
        self.keys = tuple(x for x in keys if x)
        self.counts = Counter()
        self.suppressed = {}
        self.log = logging.Logger("gateway")
        self.log.propagate = False
        self.file = PrivateLog(home / "events.jsonl", maxBytes=2 << 20, backupCount=4, delay=True)
        self.log.addHandler(self.file)

    def hide(self, value):
        for key in self.keys:
            value = value.replace(key, "[hidden]")
        return value

    def inspect(self, call, label, payload):
        if not self.full:
            return
        try:
            value = self.hide(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))
            value = re.sub(r'(?i)"(?:authorization|cookie|password|token|secret|code|state|api.key|'
                           r'client_secret|access_token|refresh_token)"\s*:\s*"(?:\\.|[^"\\])*"',
                           '"sensitive":"[hidden]"', value)
            value = re.sub(r"[\w-]{22,}", "[hidden]", value, flags=re.ASCII)
            print("#" + call, label, value[:4096], "[truncated]" if len(value)>4096 else "",
                  file=sys.stderr)
        except (OSError, ValueError, TypeError, RecursionError):
            pass

    def emit(self, event, *, tool="", category="", call="", job="", state="", **numbers):
        if event in LINK and not call:
            self.counts[event] += 1
            n = self.counts[event]
            if event in {"offline","status_failed","dns","websocket","timeout","tls","quota"}:
                if n > 3 and n % 10:
                    self.suppressed[event] = n
                    return
                self.suppressed.pop(event, None)
                numbers["count"] = n
        if event in {"stopped", "recovered"}:
            for kind, count in self.suppressed.items():
                self.emit("repeat_summary", category=kind, count=count)
            self.suppressed.clear()
            self.counts.clear()
        level = logging.WARNING if event in {
            "offline","auth_refused","identity_failed","degraded","denied","user_denied","failed",
            "dns","tls","quota","timeout","websocket","status_failed","tool_error"} else logging.INFO
        fields = dict(time=datetime.now(timezone.utc).isoformat(), level=logging.getLevelName(level),
                      component="agent" if event in LINK and not call else "mcp", event=event)
        for k,v in dict(tool=tool, category=category, call=call, job=job, state=state).items():
            if v and re.fullmatch(r"[\w./-]{1,128}", v, re.ASCII):
                fields[k] = self.hide(v)
        fields.update({k:v for k,v in numbers.items() if k in COUNTERS and type(v) is int
                       and abs(v) < 2**53 and (self.debug or k not in {"bytes","protocol"})})
        line = json.dumps(fields, separators=(",", ":"))
        with suppress(OSError, ValueError):
            self.log.handle(self.log.makeRecord("gateway", level, "", 0, line, (), None))
        with suppress(OSError, ValueError):
            print(time.strftime("%Y-%m-%d %H:%M:%S"), fields["level"], fields["component"], event,
                  *[f"{k}={v}" for k,v in list(fields.items())[4:]], ADVICE.get(event, ""), flush=True)

    @contextmanager
    def active(self):
        token = current.set(self)
        try:
            self.emit("starting", protocol=20251125)
            yield
        finally:
            self.emit("stopped")
            current.reset(token)
            with suppress(OSError):
                self.file.close()


def emit(event, **fields):
    if sink := current.get():
        sink.emit(event, **fields)


pending = ContextVar("pending", default=None)


def approved():
    if info := pending.get():
        emit("approved", **info)


class Denied(ValueError):
    pass


async def dispatch(manager, method, params, invoke):
    sink = current.get()
    if not sink or method != "tools/call":
        return await invoke()
    name = params.get("name") if isinstance(params, dict) else None
    alias, _, tool = name.partition("__") if isinstance(name, str) else ("","","")
    server = manager.servers.get(alias)
    cfg = server.config if server else {}
    # Only locally configured names, never arbitrary wire names.
    known = tool in cfg.get("tools", {})
    script = Path(__file__).resolve().parents[1] / "native/server.py"
    native = known and cfg.get("args", [])[:2] == ["-I", str(script)] and cfg.get("command") == sys.executable
    call = secrets.token_hex(6)
    info = dict(call=call, tool=alias+"/"+tool if known else "ungranted",
                category=CATEGORIES.get(tool, method) if native else method)
    start = time.monotonic()
    sink.emit("started", **info)
    status = "failed"
    try:
        try:
            manager.check_call(params)
        except ValueError:
            status = "denied"
            raise
        rule = cfg["tools"][tool]
        sink.emit("ask" if (rule if isinstance(rule, str) else rule["action"]) == "ask"
                  else "allowed", **info)
        sink.inspect(call, "arguments", params.get("arguments", {}))
        context = pending.set(info)
        try:
            result = await invoke()
        finally:
            pending.reset(context)
        status = "tool_error" if result.get("isError") else "returned"
        info["state"] = "unknown"
        data = result.get("structuredContent")
        if native and isinstance(data, dict):
            if isinstance(data.get("state"), str) and data["state"] in STATES:
                info.update(state=data["state"], exit_code=data.get("exit_code"), job_ms=data.get("duration_ms"))
            handle = data.get("job") or params.get("arguments", {}).get("job")
            if isinstance(handle, str):
                info["job"] = hashlib.sha256(handle.encode("utf8","replace")).hexdigest()[:10]
        if sink.debug:
            with suppress(TypeError, ValueError, RecursionError):
                info["bytes"] = len(json.dumps(result, ensure_ascii=False).encode())
        sink.inspect(call, "result", result)
        return result
    except Denied:
        status = "user_denied"
        raise
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except TimeoutError:
        status = "timeout"
        raise
    finally:
        sink.emit(status, duration_ms=int((time.monotonic()-start)*1000), **info)


def summary(home):
    path = home / "events.jsonl"
    recent, totals = [], Counter()
    try:
        vault.check(path)
        with path.open("rb") as stream:
            for line in stream.read(2 << 20).splitlines():
                try:
                    event = json.loads(line)["event"]
                    if event in LINK:
                        recent = (recent + [event])[-12:]
                        totals[event] += 1
                except (ValueError, TypeError, KeyError, RecursionError):
                    continue
    except OSError:
        pass
    return dict(protocol="2025-11-25", recent=recent, event_counts=totals)
