"""Optional Chromium smoke test. Only synthetic credentials and loopback origins."""
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import httpx
from playwright.async_api import async_playwright

from .workerd_fixture import identity


def pin(path):
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    key = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(key).digest()).decode()


async def receive(reader, writer):
    try:
        await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
        await writer.drain()
    finally:
        writer.close()


async def exercise(origin, callback, agent, client, ident, tmp):
    resource = origin + "/v1/demo/mcp"
    tls = ssl.create_default_context(cafile=tmp / "cert.pem")
    pins = pin(tmp / "cert.pem") + "," + pin(tmp / "client/cert.pem")
    async with async_playwright() as pw, httpx.AsyncClient(verify=tls, trust_env=False) as http:
        browser = await pw.chromium.launch(
            executable_path=os.environ["CHROMIUM"],
            args=["--ignore-certificate-errors-spki-list=" + pins,
                  "--disable-background-networking",
                  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
        )
        page = await browser.new_page()
        page.set_default_timeout(8000)

        async def local_only(route):
            if route.request.url.startswith((origin + "/", callback + "?")):
                await route.continue_()
            else:
                await route.abort()

        await page.route("**/*", local_only)
        for decision in ["Deny", "Allow access"]:
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            digest = hashlib.sha256(verifier.encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            query = urlencode(dict(scope="gateway:access", resource=resource, client_id=ident,
                                   state=state, response_type="code", redirect_uri=callback,
                                   code_challenge_method="S256", code_challenge=challenge))
            await page.goto(origin + "/authorize?" + query)
            assert await page.title() == "Remote MCP Gateway"
            if decision != "Deny":
                body = await page.locator("body").inner_text()
                request = re.search(r"request ID ([\w-]+)", body)[1]
                proof = await http.post(origin + "/owner/code", data={"request": request},
                                        headers={"Authorization": "Bearer " + agent})
                await page.locator("[name=proof]").fill(proof.json()["proof"])
            await page.get_by_role("button", name=decision).click()
            await page.wait_for_url(callback + "?*")
            assert await page.locator("body").inner_text() == "OK"
            params = parse_qs(urlsplit(page.url).query)
            assert params["state"] == [state] and params["iss"] == [origin]
            if decision == "Deny":
                assert params["error"] == ["access_denied"] and "code" not in params
            else:
                form = dict(code=params["code"][0], resource=resource,
                            grant_type="authorization_code", redirect_uri=callback,
                            code_verifier=verifier)
                reply = await http.post(origin + "/token", data=form, auth=(ident, client))
                assert reply.status_code == 200 and reply.json()["access_token"]
            print(browser.version, decision, "passed")
        await browser.close()


async def main(tmp):
    agent, client, ident = (secrets.token_urlsafe(32) for _ in range(3))
    folder = tmp / "client"
    folder.mkdir()
    identity(folder)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "cert.pem", folder / "tls.key")
    async with await asyncio.start_server(receive, "127.0.0.1", 0, ssl=context) as server:
        callback = f"https://127.0.0.1:{server.sockets[0].getsockname()[1]}/return"
        builtin = dict(origin="https://127.0.0.1:PORT", clientId=ident, redirectUri=callback,
                       secretHash=hashlib.sha256(client.encode()).hexdigest())
        rows = {"demo": dict(agent=hashlib.sha256(agent.encode()).hexdigest(), builtin=builtin)}
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "tests.workerd_fixture",
            env={**os.environ, "WORKERD_TMP": str(tmp), "DEVICES": json.dumps(rows)},
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            port = int(await asyncio.wait_for(proc.stdout.readline(), 10))
            origin = f"https://127.0.0.1:{port}"
            for _ in range(100):
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    writer.close()
                    await writer.wait_closed()
                    break
                except OSError:
                    await asyncio.sleep(0.05)
            await exercise(origin, callback, agent, client, ident, tmp)
        finally:
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions must be enabled.")
    with tempfile.TemporaryDirectory() as directory:
        try:
            asyncio.run(main(Path(directory)))
        except Exception as error:
            # Playwright exceptions can contain the callback URL.
            sys.exit("Consent check failed: " + type(error).__name__)
