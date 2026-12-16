"""Full network exercise. Never uses stored credentials or external servers."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import ssl
import unittest
import tempfile

import aiohttp

from examples.smoke import probe
from gateway.agent import run

ROOT = Path(__file__).resolve().parents[1]


class System(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.agent, self.client = (secrets.token_urlsafe(32) for _ in range(2))
        row = {
            k: hashlib.sha256(v.encode()).hexdigest()
            for k, v in dict(client=self.client, agent=self.agent).items()
        }
        oauth = self._testMethodName == "test_oauth_resource"
        if self._testMethodName in ("test_builtin", "test_builtin_background") or getattr(self, "builtin", False):
            from .issuer_client import CLIENT, CALLBACK
            row["builtin"] = dict(origin="https://127.0.0.1:PORT", clientId=CLIENT,
                                  secretHash=row.pop("client"), redirectUri=CALLBACK)
        if self._testMethodName == "test_cimd":
            from gateway.connect import CHATGPT_CLIENT, CHATGPT_CALLBACK, CIMD_MODE
            del row["client"]
            self.registration = row["builtin"] = dict(
                clientMode=CIMD_MODE, origin="https://127.0.0.1:PORT",
                clientId=CHATGPT_CLIENT, redirectUri=CHATGPT_CALLBACK)
        if oauth:
            del row["client"]
            row["oauth"] = {"subject": "test-user", "clientId": "test-client"}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fixture = "workerd_fixture.py" if os.getenv("WORKERD") else "relay_fixture.py"
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(ROOT / "tests" / fixture),
            env={
                **os.environ,
                "GATEWAY_MOCK_OAUTH": self.client if oauth else "",
                "WORKERD_TMP": tmp.name,
                "DEVICES": json.dumps({"demo": row}),
            },
            stdout=asyncio.subprocess.PIPE,
        )
        self.addAsyncCleanup(self.shutdown)
        port = int(await asyncio.wait_for(self.proc.stdout.readline(), 10))
        if os.getenv("WORKERD"):
            for _ in range(100):
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    writer.close()
                    await writer.wait_closed()
                    break
                except OSError:
                    await asyncio.sleep(0.05)
        self.tls = None
        if os.getenv("WORKERD"):
            self.tls = ssl.create_default_context(
                cafile=str(Path(tmp.name) / "cert.pem")
            )
        scheme = "https" if self.tls else "http"
        self.origin = f"{scheme}://127.0.0.1:{port}"
        self.url = self.origin + "/v1/demo/mcp"
        self.http = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=self.tls or True)
        )
        self.addAsyncCleanup(self.http.close)
        self.headers = {"Authorization": "Bearer " + self.client}
        self.servers = {
            "demo": dict(
                command=sys.executable,
                args=[str(ROOT / "tests/upstream_fixture.py")],
                tools={"echo": "allow"},
            )
        }

    async def shutdown(self):
        if self.proc.returncode is None:
            self.proc.terminate()
        await self.proc.wait()

    async def start(self):
        self.stop = asyncio.Event()
        self.up = asyncio.Event()

        async def deny(*args):
            return False

        self.runner = asyncio.create_task(
            run(
                self.origin,
                "demo",
                self.agent,
                self.servers,
                deny,
                self.stop,
                lambda up: self.up.set() if up else self.up.clear(),
                tls=self.tls,
            )
        )
        self.addAsyncCleanup(self.finish, self.stop, self.runner)
        await asyncio.wait_for(self.up.wait(), 8)

    async def finish(self, stop, runner):
        stop.set()
        await asyncio.wait_for(runner, 10)

    async def rpc(self, method, key=None, status=200, **params):
        body = dict(jsonrpc="2.0", method=method, params=params)
        if key is not None:
            body["id"] = key
        async with self.http.post(self.url, headers=self.headers, json=body) as res:
            self.assertEqual(res.status, status)
            if status == 200:
                if method == "initialize":
                    self.headers["Mcp-Session-Id"] = res.headers["Mcp-Session-Id"]
                data = await res.json()
                self.assertEqual(data["id"], key)
                return data

    async def handshake(self):
        await self.rpc(
            "initialize",
            0,
            protocolVersion="2025-11-25",
            capabilities={},
            clientInfo=dict(name="test", version="1"),
        )
        await self.rpc("notifications/initialized", status=202)

    async def echo(self, i):
        data = await self.rpc(
            "tools/call", i, name="demo__echo", arguments={"text": str(i)}
        )
        self.assertEqual(data["result"]["structuredContent"], {"text": str(i)})

    @unittest.skipUnless(os.getenv("WORKERD"), "requires local workerd TLS")
    async def test_unknown_ca(self):
        async with aiohttp.ClientSession() as session:
            with self.assertRaises(aiohttp.ClientConnectorCertificateError):
                await session.get(self.url)

    @unittest.skipUnless(os.getenv("WORKERD"), "requires workerd mock introspection")
    async def test_oauth_resource(self):
        discovery = self.origin + "/.well-known/oauth-protected-resource/v1/demo/mcp"
        async with self.http.post(self.url, json={}) as res:
            self.assertEqual(res.status, 401)
            self.assertIn(discovery, res.headers["WWW-Authenticate"])
        async with self.http.get(discovery) as res:
            self.assertEqual((await res.json())["resource"], self.url)
        await self.start()
        await probe(self.url, self.client, tls=self.tls)
        await self.handshake()
        self.headers["Authorization"] = "Bearer revoked"
        await self.rpc("ping", 1, 401)
        self.headers["Authorization"] = "Bearer " + self.client
        await self.echo(2)

    @unittest.skipUnless(os.getenv("WORKERD"), "requires isolated OAuth Durable Object")
    async def test_builtin(self):
        from .issuer_client import authorize, CLIENT
        from .issuer_client import CALLBACK
        from gateway.agent import identity
        builtin = dict(origin=self.origin, clientId=CLIENT,
                       secretHash=hashlib.sha256(self.client.encode()).hexdigest(), redirectUri=CALLBACK)
        await identity(self.http, self.origin, "demo", self.agent, builtin, self.tls)
        with self.assertRaises(PermissionError):
            await identity(self.http, self.origin, "demo", self.client, builtin, self.tls)
        tokens = await authorize(self)
        await self.start()
        await probe(self.url, tokens.access_token, tls=self.tls)
        await self.handshake()
        await self.echo(1)
        auth = {"Authorization": aiohttp.encode_basic_auth(CLIENT, self.client)}
        refresh = dict(grant_type="refresh_token", refresh_token=tokens.refresh_token,
                       resource=self.url)
        async with self.http.post(self.origin + "/token", headers=auth, data=refresh) as res:
            self.assertEqual(res.status, 200)
            updated = await res.json()
        await self.rpc("ping", 2, 401)
        self.headers["Authorization"] = "Bearer " + updated["access_token"]
        await self.echo(3)
        async with self.http.post(self.origin + "/revoke", headers=auth,
                                  data={"token": updated["refresh_token"]}) as res:
            self.assertEqual(res.status, 200)
        await self.rpc("ping", 4, 401)
        tokens = await authorize(self)
        refresh["refresh_token"] = tokens.refresh_token

        async def race():
            async with self.http.post(self.origin + "/token", headers=auth, data=refresh) as res:
                return res.status, await res.json()

        results = sorted(await asyncio.gather(race(), race()), key=lambda pair: pair[0])
        self.assertEqual([r[0] for r in results], [200, 400])
        self.headers["Authorization"] = "Bearer " + results[0][1]["access_token"]
        await self.rpc("ping", 5, 401)

    @unittest.skipUnless(os.getenv("WORKERD"), "requires native TLS and isolated metadata")
    async def test_cimd(self):
        from .issuer_client import authorize
        from gateway.connect import CHATGPT_CLIENT, CHATGPT_CALLBACK
        ready, stop = asyncio.Event(), asyncio.Event()
        runner = asyncio.create_task(run(
            self.origin, "demo", self.agent, self.servers, None, stop, tls=self.tls,
            builtin=dict(self.registration, origin=self.origin), ready=ready.set))
        self.addAsyncCleanup(self.finish, stop, runner)
        await asyncio.wait_for(ready.wait(), 30)
        tokens = await authorize(self, dict(client=CHATGPT_CLIENT, callback=CHATGPT_CALLBACK))
        await probe(self.url, tokens.access_token, tls=self.tls)
        await self.handshake()
        await self.echo(1)
        async with self.http.post(self.origin + "/owner/revoke",
                headers={"Authorization":"Bearer " + self.agent}, data={"action":"revoke"}) as res:
            self.assertEqual(res.status, 200)
        await self.rpc("ping", 2, 401)

    async def test_ready(self):
        from gateway.agent import probe
        ready = asyncio.Event()
        stop = asyncio.Event()
        runner = asyncio.create_task(run(self.origin, "demo", self.agent, {}, None,
                                         stop, tls=self.tls, ready=ready.set))
        self.addAsyncCleanup(self.finish, stop, runner)
        await asyncio.wait_for(ready.wait(), 30)
        with self.assertRaises(aiohttp.ClientConnectionError):
            await probe(self.http, self.origin, "demo", self.client, "0"*32, self.tls)
        await self.handshake()

    async def test_sdk_reconnect(self):
        await self.rpc("ping", 0, 503)
        await self.start()
        await probe(self.url, self.client, tls=self.tls)
        # Replace the agent socket to force a real reconnect of the original.
        self.up.clear()
        async with self.http.ws_connect(
            self.origin + "/v1/demo/agent",
            headers={"Authorization": "Bearer " + self.agent},
        ):
            await asyncio.wait_for(self.up.wait(), 8)
        await probe(self.url, self.client, tls=self.tls)
        await self.finish(self.stop, self.runner)
        await self.rpc("ping", 1, 503)

    async def test_policy_and_routing(self):
        self.servers["demo"]["tools"].update(wait="allow", hidden="ask")
        self.servers["demo"]["resources"] = ["demo://fixture/readme"]
        await self.start()
        for h in ({}, {"Authorization": "Bearer " + self.agent}):
            async with self.http.post(self.url, headers=h, json={}) as res:
                self.assertEqual(res.status, 401)
        await self.handshake()
        catalog = await self.rpc("tools/list", 1)
        self.assertEqual(len(catalog["result"]["tools"]), 3)
        await self.rpc("tools/list", 1, 409)
        await asyncio.gather(*(self.echo(i) for i in range(2, 10)))
        for i, tool in enumerate(
            ("demo__hidden", "demo__disconnect", "demo__../echo"), 10
        ):
            self.assertIn("error", await self.rpc("tools/call", i, name=tool))
        resources = await self.rpc("resources/list", 13)
        uri = resources["result"]["resources"][0]["uri"]
        data = await self.rpc("resources/read", 14, uri=uri)
        self.assertEqual(data["result"]["contents"][0]["text"], "readme")
        pending = asyncio.create_task(
            self.rpc("tools/call", 15, name="demo__wait", arguments={"seconds": 20})
        )
        await asyncio.sleep(0.25)
        await self.rpc("notifications/cancelled", status=202, requestId=15)
        self.assertEqual((await asyncio.wait_for(pending, 3))["error"]["code"], -32800)
        await self.echo(16)
        async with self.http.delete(self.url, headers=self.headers) as res:
            self.assertEqual(res.status, 204)
        await self.rpc("ping", 17, 404)
