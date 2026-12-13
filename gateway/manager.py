"""Local MCP adapters. Each SDK transport lives entirely in one owning task."""
import asyncio
import base64
import copy
import os
import re
from contextlib import AsyncExitStack, suppress
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl


def _validate(alias, config):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", alias) or not isinstance(config, dict):
        raise ValueError("invalid server")
    tools = config.get("tools", {})
    resources = config.get("resources", [])
    if not isinstance(tools, dict) or not isinstance(resources, list):
        raise ValueError("invalid policy")
    for name, rule in tools.items():
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
                or len(alias) + 2 + len(name) > 128 or rule not in ("allow", "ask")):
            raise ValueError("invalid tool policy")
    for uri in resources:
        if not isinstance(uri, str) or str(AnyUrl(uri)) != uri:
            raise ValueError("use canonical resource URIs")
    transport = config.keys() - {"resources", "tools"}
    if transport == {"url"}:
        url = urlsplit(config["url"])
        if (url.scheme not in ("http", "https") or url.username is not None
                or url.query or url.fragment or url.port is None
                or url.hostname not in ("127.0.0.1", "::1")):
            raise ValueError("need literal loopback URL with port")
    elif transport in ({"command"}, {"command", "args"}):
        path = Path(config["command"])
        args = config.get("args", [])
        if (not path.is_absolute() or path.suffix.lower() in (".cmd", ".bat")
                or not isinstance(args, list) or not all(isinstance(a, str) for a in args)):
            raise ValueError("use an absolute executable and argument vector")
    else:
        raise ValueError("invalid server configuration")


class _Session(ClientSession):
    # Two private hooks tied to the locked SDK. Detect EOF even without live
    # requests and propagate cancellation to the exact upstream JSON-RPC ID.
    async def _receive_loop(self):
        try:
            await super()._receive_loop()
        finally:
            self.closed.set()

    async def send_request(self, request, *args, **kwargs):
        # SDK allocates this ID synchronously before the first await.
        request_id = self._request_id
        try:
            return await super().send_request(request, *args, **kwargs)
        except asyncio.CancelledError:
            if request.root.method != "initialize":
                with suppress(Exception):
                    async with asyncio.timeout(0.5):
                        await self.send_notification(types.ClientNotification(
                            types.CancelledNotification(
                                params=types.CancelledNotificationParams(requestId=request_id)
                            )
                        ))
            raise


async def _reject_redirect(response):
    # MCP 1.30 may manually follow same-origin redirects even with httpx
    # automatic redirect handling disabled. Bind the adapter to one route.
    if response.is_redirect:
        raise RuntimeError("unexpected upstream redirect")


class _Upstream:
    def __init__(self, config):
        self.config = config
        self.owner = None
        self.lock = asyncio.Lock()
        self.stop = asyncio.Event()
        self.closing = False

    async def _run(self, ready):
        try:
            async with AsyncExitStack() as stack:
                async with asyncio.timeout(15):
                    if "url" in self.config:
                        client = await stack.enter_async_context(
                            httpx.AsyncClient(
                                trust_env=False, follow_redirects=False, timeout=35,
                                event_hooks={"response": [_reject_redirect]},
                            )
                        )
                        read, write, _ = await stack.enter_async_context(
                            streamable_http_client(self.config["url"], http_client=client)
                        )
                    else:
                        server = StdioServerParameters(
                            command=self.config["command"], args=self.config.get("args", []),
                            env={"ANONYMIZED_TELEMETRY": "false"},
                        )
                        err = stack.enter_context(open(os.devnull, "w"))
                        read, write = await stack.enter_async_context(stdio_client(server, errlog=err))
                    session = _Session(read, write)
                    session.closed = self.stop
                    await stack.enter_async_context(session)
                    info = await session.initialize()
                    ready.set_result((session, info.capabilities))
                await self.stop.wait()
        except Exception:
            # SDK errors may include paths, URLs, arguments or server data.
            pass
        finally:
            self.stop.set()
            if not ready.done():
                ready.set_result(None)

    async def connect(self):
        async with self.lock:
            if self.closing:
                raise RuntimeError("closed")
            if self.owner is None or self.stop.is_set():
                if self.owner:
                    await asyncio.shield(self.owner)
                self.stop = asyncio.Event()
                self.ready = asyncio.get_running_loop().create_future()
                self.owner = asyncio.create_task(self._run(self.ready))
            connection = await asyncio.shield(self.ready)
            if connection is None:
                raise RuntimeError("upstream unavailable")
            return connection

    async def close(self):
        async with self.lock:
            self.closing = True
            self.stop.set()
            if self.owner:
                await self.owner


def _resource(alias, uri):
    key = base64.urlsafe_b64encode(uri.encode()).decode().rstrip("=")
    return f"gateway://{alias}/{key}"


async def _catalog(session, category):
    cursor = None
    for _ in range(32):
        page = await getattr(session, "list_" + category)(cursor=cursor)
        for item in getattr(page, category):
            yield item
        cursor = page.nextCursor
        if cursor is None:
            return
    raise RuntimeError("excessive pagination")


class Manager:
    def __init__(self, servers: dict, approve):
        self.servers = {}
        for alias, config in copy.deepcopy(servers).items():
            _validate(alias, config)
            self.servers[alias] = _Upstream(config)
        self.approve = approve
        self.limit = asyncio.Semaphore(8)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await asyncio.gather(*(s.close() for s in self.servers.values()))

    async def _list(self, alias, server, category):
        policy = server.config.get(category)
        if not policy:
            return []
        found = {}
        session = None
        try:
            session, capabilities = await server.connect()
            if getattr(capabilities, category) is None:
                return []
            async for item in _catalog(session, category):
                if category == "tools" and item.name in policy:
                    tool = item.model_dump(mode="json", by_alias=True, exclude_none=True,
                                           include={"description", "inputSchema", "outputSchema"})
                    tool["name"] = alias + "__" + item.name
                    found[item.name] = tool
                elif category == "resources" and str(item.uri) in policy:
                    uri = str(item.uri)
                    found[uri] = {"name": item.name, "uri": _resource(alias, uri)}
        except Exception:
            # Other servers can still be listed.
            if session is not None:
                session.closed.set()
            return []
        return list(found.values())

    async def dispatch(self, method: str, params: dict) -> dict:
        if not isinstance(params, dict):
            raise ValueError("invalid params")
        async with asyncio.timeout(30), self.limit:
            if method == "ping":
                return {}
            if method in ("tools/list", "resources/list"):
                if params.keys() - {"_meta"}:
                    raise ValueError("no cursor")
                category = method.split("/")[0]
                lists = await asyncio.gather(*(
                    self._list(alias, server, category) for alias, server in self.servers.items()
                ))
                return {category: [item for entries in lists for item in entries]}
            if method == "tools/call" and isinstance(params.get("name"), str):
                alias, _, name = params["name"].partition("__")
                server = self.servers.get(alias)
                args = copy.deepcopy(params.get("arguments", {}))
                if (not server or not isinstance(args, dict)
                        or params.keys() - {"name", "arguments", "_meta"}):
                    raise ValueError("invalid call")
                rule = server.config.get("tools", {}).get(name)
                if rule == "allow" or (rule == "ask" and await self.approve(alias, name, copy.deepcopy(args)) is True):
                    return await self._invoke(server, "tools", name, args)
            if method == "resources/read" and not params.keys() - {"uri", "_meta"}:
                for alias, server in self.servers.items():
                    for uri in server.config.get("resources", []):
                        if _resource(alias, uri) == params.get("uri"):
                            return await self._invoke(server, "resources", uri, params["uri"])
            raise ValueError("denied")

    async def _invoke(self, server, category, name, args):
        session, capabilities = await server.connect()
        if getattr(capabilities, category) is None:
            raise ValueError("unsupported capability")
        try:
            if category == "tools":
                # Validate the envelope, avoid resolving untrusted JSON Schema references.
                result = await session.send_request(types.ClientRequest(types.CallToolRequest(
                    params=types.CallToolRequestParams(name=name, arguments=args)
                )), types.CallToolResult)
                return result.model_dump(mode="json", by_alias=True, exclude_none=True,
                                         include={"content", "structuredContent", "isError"})
            result = await session.read_resource(AnyUrl(name))
            if any(str(entry.uri) != name for entry in result.contents):
                raise ValueError("unexpected resource")
            items = [entry.model_dump(mode="json", by_alias=True, exclude_none=True,
                                      include={"mimeType", "text", "blob"}) | {"uri": args}
                     for entry in result.contents]
            return {"contents": items}
        except Exception:
            session.closed.set()
            raise RuntimeError("upstream request failed") from None
