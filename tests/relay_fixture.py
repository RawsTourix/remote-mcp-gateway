"""Loopback-only network adapter for the actual JS relay. Synthetic keys only."""

import asyncio
import base64
import json
import sys
import uuid
from pathlib import Path

from aiohttp import WSMsgType, web

MAX = 1024 * 1024


async def main():
    proc = await asyncio.create_subprocess_exec(
        "node", str(Path(__file__).resolve().parents[1] / "relay/local.mjs"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=16 * MAX,
    )
    pending = {}
    sockets = {}

    async def send(**msg):
        proc.stdin.write(json.dumps(msg).encode() + b"\n")
        await proc.stdin.drain()

    async def route(req):
        body = base64.b64encode(await req.read()).decode()
        rid = uuid.uuid4().hex
        response = pending[rid] = asyncio.get_running_loop().create_future()
        try:
            await send(id=rid, path=req.raw_path, method=req.method,
                       headers=list(req.headers.items()), body=body)
            result = await asyncio.wait_for(response, 40)
        finally:
            pending.pop(rid, None)
        key = result["headers"].get("x-test-key")
        if not key:
            return web.Response(status=result["status"], headers=result["headers"],
                                body=result["body"].encode())
        ws = web.WebSocketResponse(max_msg_size=MAX + 1)
        sockets[key] = ws
        try:
            await ws.prepare(req)
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                await send(key=key, data=msg.data)
        finally:
            sockets.pop(key, None)
            await send(key=key)
        return ws

    app = web.Application(client_max_size=MAX + 1)
    app.router.add_route("*", "/{path:.*}", route)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    print(runner.addresses[0][1], flush=True)
    try:
        while line := await proc.stdout.readline():
            msg = json.loads(line)
            if "id" in msg:
                future = pending.get(msg["id"])
                if future and not future.done():
                    future.set_result(msg)
            elif ws := sockets.get(msg["key"]):
                if "data" in msg:
                    await ws.send_str(msg["data"])
                else:
                    await ws.close()
    finally:
        proc.stdin.close()
        await proc.wait()
        await runner.cleanup()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())
