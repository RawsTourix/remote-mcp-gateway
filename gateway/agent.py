"""Outbound connector. Session RPCs and retained operations have distinct lifetimes."""

import asyncio
import json
import random
import hashlib
import secrets
import re
from contextlib import AsyncExitStack
from urllib.parse import urlsplit
from uuid import UUID

import aiohttp

from .manager import Manager
from .events import emit
from . import tasks as background

LIMIT = 1024 * 1024
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
METHODS = {"tools/list", "tools/call", "resources/list", "resources/read", "ping"}


def error(code, message):
    return {"error": {"code": code, "message": message}}


def initialize(params):
    version = params.get("protocolVersion")
    info = params.get("clientInfo")
    if (
        not isinstance(version, str)
        or not isinstance(info, dict)
        or not all(isinstance(info.get(k), str) for k in ("name", "version"))
        or not isinstance(params.get("capabilities"), dict)
    ):
        return error(-32602, "Invalid initialization")
    return {
        "result": {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "serverInfo": {"name": "remote-mcp-gateway", "version": "0.2.0"},
            "capabilities": {"tools": {}, "resources": {}},
        }
    }


def encode(key, payload):
    def serialize(obj):
        return json.dumps(
            {"id": key, "rpc": {"id": key, "jsonrpc": "2.0", **obj}},
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

    try:
        wire = serialize(payload)
        if len(wire.encode()) <= LIMIT:
            return wire
    except (ValueError, TypeError, RecursionError):
        pass
    return serialize(error(-32002, "Invalid or oversized result"))


async def identity(client, origin, device, token, builtin, tls=None):
    nonce = secrets.token_hex(16)
    verifier = hashlib.sha256(token.encode()).hexdigest()
    value = ["gateway-iv-1", origin, device, nonce, verifier, builtin]
    expected = hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()
    async with client.get(f"{origin}/v1/{device}/identity", ssl=tls or True,
                          allow_redirects=False, headers={"X-Gateway-Challenge": nonce}) as res:
        if res.status == 429 or res.status >= 500:
            emit("quota" if res.status == 429 else "degraded", code=res.status)
            raise aiohttp.ClientConnectionError("Identity service unavailable")
        if res.status != 200 or not secrets.compare_digest(
                await res.content.readexactly(64), expected.encode()):
            raise PermissionError("Unverified relay")


async def probe(client, origin, device, token, nonce, tls=None):
    async with asyncio.timeout(32), client.post(
        f"{origin}/v1/{device}/probe", ssl=tls or True, allow_redirects=False,
        headers={"Authorization": "Bearer " + token, "X-Gateway-Challenge": nonce}
    ) as res:
        if res.status != 200:
            emit("degraded", code=res.status)
            raise aiohttp.ClientConnectionError("Echo unavailable")
        raw = bytearray()
        async for chunk in res.content.iter_chunked(1024):
            raw.extend(chunk)
            if len(raw) > 1024:
                break
        if len(raw) > 1024 or json.loads(raw).get("result") != {"text": nonce}:
            raise RuntimeError("Echo verification failed")


async def serve(ws, servers, approve, operations=None, challenge=None):
    """Sequence gaps or malformed control frames invalidate the whole socket."""
    owner = None
    enabled = False
    seq = 0
    tasks = {}
    initialized = False
    manager = None
    stack = AsyncExitStack()

    async def reset():
        nonlocal initialized, manager
        pending = list(tasks.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        tasks.clear()
        await stack.aclose()
        manager = None
        initialized = False

    async def execute(key, method, params):
        try:
            async with asyncio.timeout(31):
                chunk = (
                    method == "resources/read"
                    and isinstance(params.get("uri"), str)
                    and params["uri"].startswith("gateway-task://")
                )
                if (
                    method in background.METHODS
                    or (method == "tools/call" and "task" in params)
                    or chunk
                ):
                    if enabled:
                        payload = await operations.request(
                            owner, manager, method, params
                        )
                    else:
                        payload = error(-32601, "Tasks unavailable")
                else:
                    result = await manager.dispatch(method, params)
                    if enabled and method == "tools/list":
                        for tool in result["tools"]:
                            if tool["name"] in operations.names:
                                tool["execution"] = {"taskSupport": "optional"}
                    payload = {"result": result}
        except asyncio.CancelledError:
            payload = error(-32800, "Cancelled")
        except TimeoutError:
            payload = error(-32001, "Deadline exceeded")
        except ValueError:
            payload = error(-32602, "Invalid or denied")
        except Exception:
            payload = error(-32603, "Upstream unavailable")
        try:
            async with asyncio.timeout(2):
                await ws.send_str(encode(key, payload))
        except Exception:
            await ws.close()

    def finished(task, key):
        tasks.pop(key, None)
        if not task.cancelled():
            task.exception()

    try:
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            frame = json.loads(msg.data)
            seq += 1
            key, rpc = frame["id"], frame["rpc"]
            method = rpc["method"]
            params = rpc.get("params", {})
            if (
                type(frame["seq"]) is not int
                or frame["seq"] != seq
                or str(UUID(key)) != key
                or key in tasks
                or rpc.get("jsonrpc") != "2.0"
                or not isinstance(params, dict)
                or not isinstance(method, str)
            ):
                break
            if method == "gateway/probe":
                if not challenge or params != {"nonce": challenge} or rpc.get("id") != key:
                    break
                from .cli import demo_server
                async with Manager({"demo": demo_server()}, None) as check:
                    reply = await check.dispatch("tools/call", {
                        "name": "demo__echo", "arguments": {"text": challenge}})
                if reply.get("isError") or reply.get("structuredContent") != {"text": challenge}:
                    break
                await ws.send_str(encode(key, {"result": {"text": challenge}}))
                challenge = None
                continue
            if operations and operations.names:
                if owner is None or (method == "initialize" and manager is None):
                    owner = frame.get("owner")
                    await operations.bind(owner)
                elif frame.get("owner") != owner:
                    break
            if "id" not in rpc:
                if method == "gateway/reset":
                    await reset()
                elif method == "notifications/initialized" and manager is not None:
                    initialized = True
                elif method == "notifications/cancelled":
                    if job := tasks.get(params.get("requestId")):
                        job.cancel()
                else:
                    break
                continue
            if rpc["id"] != key:
                break
            if method == "initialize" and manager is None:
                payload = initialize(params)
                if "result" in payload:
                    enabled = bool(
                        owner and payload["result"]["protocolVersion"] == VERSIONS[0]
                    )
                    if enabled:
                        payload["result"]["capabilities"]["tasks"] = (
                            background.CAPABILITY
                        )
                    manager = await stack.enter_async_context(Manager(servers, approve))
            elif not initialized and method != "ping":
                payload = error(-32600, "Session not initialized")
            elif method not in METHODS and method not in background.METHODS:
                payload = error(-32601, "Method not found")
            elif len(tasks) >= 8:
                payload = error(-32000, "Busy")
            else:
                task = tasks[key] = asyncio.create_task(execute(key, method, params))
                task.add_done_callback(lambda t, k=key: finished(t, k))
                # Enter cancellation handler even when two frames arrive together.
                await asyncio.sleep(0)
                continue
            await ws.send_str(encode(key, payload))
    finally:
        await reset()


async def reject_redirect(*args):
    raise ValueError("Relay redirects prohibited")


async def run(
    origin,
    device,
    agent_token,
    servers,
    approve,
    stop_event,
    on_connection=None,
    *,
    tls=None,
    builtin=None,
    ready=None,
):
    parsed = urlsplit(origin)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme != "https"
            and not (parsed.scheme == "http" and parsed.hostname == "127.0.0.1")
        )
        or not re.fullmatch("[a-z0-9-]{1,48}", device)
    ):
        raise ValueError("Invalid relay")
    Manager(servers, approve)  # validate before any connection
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    url = f"{origin}/v1/{device}/agent"
    headers = {"Authorization": "Bearer " + agent_token}
    delay = 1
    attempt = 0
    outage = None
    clock = asyncio.get_running_loop().time
    async with (
        background.Operations(servers, approve) as operations,
        aiohttp.ClientSession(
            trace_configs=[trace], trust_env=False, cookie_jar=aiohttp.DummyCookieJar()
        ) as client,
    ):
        while not stop_event.is_set():
            started = clock()
            attempt += 1
            emit("connecting", attempt=attempt)
            try:
                async with asyncio.timeout(12):
                    if builtin:
                        await identity(client, origin, device, agent_token, builtin, tls)
                    ws = await client.ws_connect(
                        url,
                        headers=headers,
                        heartbeat=25,
                        ssl=tls or True,
                        timeout=aiohttp.ClientWSTimeout(ws_close=2),
                        max_msg_size=LIMIT + 1,
                    )
                async with ws:
                    if stop_event.is_set():
                        return
                    if on_connection:
                        on_connection(True)
                    emit("authenticated", attempt=attempt)
                    nonce = secrets.token_hex(16) if ready else None
                    task = asyncio.create_task(serve(ws, servers, approve, operations, nonce))
                    stop = asyncio.create_task(stop_event.wait())
                    try:
                        if ready:
                            await probe(client, origin, device, agent_token, nonce, tls)
                            if stop_event.is_set() or task.done() or ws.closed:
                                raise aiohttp.ClientConnectionError("Probe interrupted")
                            ready()
                            emit("ready")
                        if outage is not None:
                            emit("recovered", outage_ms=int((clock()-outage)*1000), attempt=attempt)
                        attempt, outage = 0, None
                        await asyncio.wait(
                            (task, stop), return_when=asyncio.FIRST_COMPLETED
                        )
                    finally:
                        if not stop_event.is_set():
                            emit("offline", code=ws.close_code)
                        stop.cancel()
                        if on_connection:
                            on_connection(False)
                        if not task.done():
                            await ws.close()
                        await asyncio.gather(task, stop, return_exceptions=True)
            except aiohttp.WSServerHandshakeError as exc:
                if exc.status in (401, 403):
                    emit("auth_refused", code=exc.status)
                    raise PermissionError("Pairing rejected") from None
                emit("quota" if exc.status == 429 else "websocket", code=exc.status)
            except PermissionError:
                emit("identity_failed")
                raise
            except aiohttp.ClientConnectorDNSError:
                emit("dns")
            except aiohttp.ClientSSLError:
                emit("tls")
            except TimeoutError:
                emit("timeout")
            except (aiohttp.ClientError, OSError):
                emit("websocket")
            if asyncio.get_running_loop().time() - started > 60:
                delay = 1
            if not stop_event.is_set():
                outage = outage or (clock() if not attempt else started)
                pause = random.uniform(delay / 2, delay)
                emit("backoff", attempt=attempt+1, delay_ms=int(pause*1000),
                     outage_ms=int((clock()-outage)*1000))
                try:
                    await asyncio.wait_for(
                        stop_event.wait(), pause
                    )
                except TimeoutError:
                    delay = min(delay * 2, 30)
