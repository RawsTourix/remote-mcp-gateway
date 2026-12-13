import asyncio
import json
from types import SimpleNamespace
import unittest
from uuid import uuid4

import aiohttp
from aiohttp import web

from gateway.agent import LIMIT, encode, run, serve


class Link:
    def __init__(self):
        self.sent = []

    async def send_str(self, data):
        self.sent.append(json.loads(data)["rpc"])

    async def __aiter__(self):
        for seq, method in enumerate(("initialize", "notifications/initialized", "ping", "ping"), 1):
            key = str(uuid4())
            rpc = dict(jsonrpc="2.0", method=method)
            if seq != 2:
                rpc["id"] = key
            if seq == 1:
                rpc["params"] = dict(protocolVersion="unknown", capabilities={},
                                     clientInfo=dict(name="test", version="0"))
            yield SimpleNamespace(type=aiohttp.WSMsgType.TEXT,
                                  data=json.dumps(dict(id=key, seq=min(seq, 3), rpc=rpc)))


class Transport(unittest.IsolatedAsyncioTestCase):
    async def test_sequence_and_negotiation(self):
        link = Link()
        await serve(link, {}, None)
        self.assertEqual(len(link.sent), 2)
        self.assertEqual(link.sent[0]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(link.sent[1]["result"], {})

    def test_bad_result(self):
        for result in ("🦀" * (LIMIT // 4), float("nan"), object()):
            response = json.loads(encode("key", {"result": result}))
            self.assertEqual(response["rpc"]["error"]["code"], -32002)

    async def test_redirect_and_auth_rejection(self):
        visits = []
        async def handle(req):
            visits.append(req.path)
            if req.path == "/v1/redirect/agent":
                raise web.HTTPFound("/other")
            raise web.HTTPUnauthorized()

        app = web.Application()
        app.router.add_get("/{path:.*}", handle)
        runner = web.AppRunner(app)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        origin = f"http://127.0.0.1:{runner.addresses[0][1]}"
        for device, error in (("redirect", ValueError), ("bad", PermissionError)):
            async with asyncio.timeout(3):
                with self.assertRaises(error):
                    await run(origin, device, "synthetic", {}, None, asyncio.Event())
        self.assertEqual(visits, ["/v1/redirect/agent", "/v1/bad/agent"])
