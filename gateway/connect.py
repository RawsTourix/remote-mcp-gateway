"""Single-owner OAuth enrollment. Only digests go to the deployment tool."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import parse_qsl, urlsplit

import httpx

from . import cli, secrets as vault

CHATGPT_CLIENT = "https://chatgpt.com/oauth/client.json"
CHATGPT_CALLBACK = "https://chatgpt.com/connector_platform_oauth_redirect"
CIMD_MODE = "chatgpt-cimd"


def cimd_rows(home):
    config, agent = profile(home)
    if (home / "oauth.bin").exists():
        raise ValueError("Existing confidential registration must remain separate")
    return {config["device"]: dict(agent=digest(agent), builtin=dict(
        clientMode=CIMD_MODE, origin=config["origin"],
        clientId=CHATGPT_CLIENT, redirectUri=CHATGPT_CALLBACK))}


def validate_callback(callback: str):
    url = urlsplit(callback)
    if (not re.fullmatch(r"https://[a-z0-9.-]+/[!-~]{0,1800}", callback)
            or not url.hostname or url.netloc != url.hostname
            or any(x in callback for x in ("#", "@", "\\", "*", "<", ">", '"', "`"))
            or any(x.lower().replace("%2e", ".") in (".", "..") for x in url.path.split("/"))
            or any(k in {"iss", "code", "state", "error"} for k, _ in parse_qsl(
                url.query, keep_blank_values=True))):
        raise ValueError("Expected exact HTTPS callback from the intended client")


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def profile(home):
    vault.check(home, directory=True)
    config = cli.read_config(home)
    if not config["origin"].startswith("https://"):
        raise ValueError("HTTPS required")
    return config, cli.credential(home, config)


def registration(home, binding):
    data = json.loads(vault.load(home / "oauth.bin"))
    if (binding != data["binding"] or
            not all(re.fullmatch(r"[\w-]{43}", data[k], re.ASCII) for k in ("id", "secret"))):
        raise ValueError("Wrong pairing")
    validate_callback(data["callback"])
    return data


def register(home: Path, callback: str):
    validate_callback(callback)
    config, agent = profile(home)
    origin, device = config["origin"], config["device"]
    binding = [origin, device, digest(agent)]
    path = home / "oauth.bin"
    if path.exists():
        data = registration(home, binding)
        if data["callback"] != callback:
            raise ValueError("Existing callback differs")
    else:
        data = dict(binding=binding, callback=callback, id=secrets.token_urlsafe(32),
                    secret=secrets.token_urlsafe(32))
        vault.store(path, json.dumps(data).encode())
    return {device: dict(agent=binding[2], builtin=dict(
        origin=origin, clientId=data["id"], secretHash=digest(data["secret"]),
        redirectUri=callback))}


async def check_owner(origin, device, agent, builtin):
    import aiohttp
    from .agent import identity
    async with asyncio.timeout(12), aiohttp.ClientSession(
            trust_env=False, cookie_jar=aiohttp.DummyCookieJar()) as client:
        await identity(client, origin, device, agent, builtin)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["show", "approve", "revoke", "export"])
    parser.add_argument("--home", type=Path, default=Path.home() / ".remote-mcp-gateway")
    args = parser.parse_args(argv)
    home = args.home
    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        sys.exit("Use a private interactive terminal.")
    config, agent = profile(home)
    origin, device = config["origin"], config["device"]
    resource = f"{origin}/v1/{device}/mcp"
    print("Remote MCP Gateway", resource)
    if args.action == "export":
        path = home / "devices.json"
        vault.check(path)
        rows = json.loads(path.read_bytes())
        if rows.get(device, {}).get("builtin", {}).get("clientMode") == CIMD_MODE:
            sys.exit("CIMD registration is automatic; do not export a confidential client for this profile.")
        callback = input("Paste the exact callback URL shown by ChatGPT: ")
        validate_callback(callback)
        with cli.lease(home) as acquired:
            if not acquired:
                sys.exit("Stop the agent before exporting.")
            path = home / "oauth-devices.json"
            if path.exists():
                sys.exit("Archive the previous oauth-devices.json first.")
            key = home / "oauth.bin"
            if key.exists() and registration(home, [origin, device, digest(agent)])["callback"] != callback:
                if input("Type ROTATE to archive previous OAuth credentials and replace the client: ") != "ROTATE":
                    sys.exit("Cancelled.")
                archive = home / "previous-oauth.bin"
                if archive.exists():
                    sys.exit("Move previous-oauth.bin to a private backup first.")
                key.rename(archive)
            rows = register(home, callback)
            vault.create(path, json.dumps(rows).encode())
            print("Single-device verifier file ready. Review migration instructions before publishing.")
        return
    if args.action == "show":
        path = home / "devices.json"
        vault.check(path)
        rows = json.loads(path.read_bytes())
        if rows.get(device, {}).get("builtin", {}).get("clientMode") == CIMD_MODE:
            if rows != cimd_rows(home):
                raise ValueError("Registration mismatch")
            cli.settings(config)
            print("ChatGPT CIMD / gateway:access / PKCE S256")
            print("No Client ID or secret to copy. Choose Client ID Metadata Document.")
            print("Issuer", origin, "\nAuthorization URL", origin + "/authorize",
                  "\nToken URL", origin + "/token", "\nResource", resource)
            return
        data = registration(home, [origin, device, digest(agent)])
        print("Callback", data["callback"])
        print("Issuer", origin, "\nAuthorization URL", origin + "/authorize",
              "\nToken URL", origin + "/token", "\nResource", resource)
        print("Predefined client / client_secret_basic / gateway:access / PKCE S256")
        print("Client ID", data["id"])
        if input("Type SHOW in a private terminal to display the client secret: ") == "SHOW":
            print("Client Secret", data["secret"])
        return
    if args.action == "approve":
        request = input("Only for your own connection. Enter request ID from this issuer: ").strip()
        if not re.fullmatch(r"[\w-]{16}", request, re.ASCII):
            sys.exit("Invalid request ID.")
        route, form = "/owner/code", {"request": request}
    else:
        if input("Type REVOKE to invalidate grants and pending requests: ") != "REVOKE":
            sys.exit("Cancelled.")
        route, form = "/owner/revoke", {"action": "revoke"}
    if (home / "deployment.json").is_file():
        vault.check(home / "deployment.json")
        plan = json.loads((home / "deployment.json").read_bytes())
        if plan.get("mode") == CIMD_MODE:
            if plan.get("protocol") != 1:
                raise ValueError("Unsupported deployment")
            asyncio.run(check_owner(origin, device, agent, cimd_rows(home)[device]["builtin"]))
    response = httpx.post(origin + route, headers={"Authorization": "Bearer " + agent},
                          data=form, trust_env=False, follow_redirects=False, timeout=10)
    response.raise_for_status()
    if args.action == "approve":
        proof = response.json()["proof"]
        if not re.fullmatch(r"[\w-]{22}", proof, re.ASCII):
            raise ValueError()
        print("Enter only on", origin, "in the initiating browser. Approval code", proof)
    elif response.json()["revoked"] is True:
        print("Access revoked. Already dispatched operations may still finish.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Connection setup failed. Check pairing, callback, profile and issuer availability.")
