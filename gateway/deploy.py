"""Create a separate workers.dev relay. No update or deletion commands."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import urllib.request
import zipfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from contextlib import ExitStack
import time

import httpx

from . import cli, connect, secrets as vault

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "wrangler"
NAME = r"(?!remote-mcp-gateway$)[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?"
ACCOUNT = r"[0-9a-f]{32}"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
TOOL_TIMEOUT = 240
PROGRESS_INTERVAL = 5


class Failure(Exception):
    """Only fixed, locally authored messages may be displayed."""


def run(args, cwd, *, data=b"", profile=None, progress=None):
    # No inherited API endpoint overrides, JS injection, proxy credentials,
    # CF account selection, debug logging or exported deployment secrets.
    allowed = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "COMSPEC",
               "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR", "PATHEXT",
               "DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS",
               "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "LANG"}
    if "ci" in args:
        # Only npm tarballs, all checked against the release lock.
        allowed.update({"HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS"})
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(WRANGLER_WRITE_LOGS="false", WRANGLER_SEND_METRICS="false",
               WRANGLER_HIDE_BANNER="true", NO_COLOR="1")
    if profile:
        env.update(HOME=str(profile), USERPROFILE=str(profile), XDG_CONFIG_HOME=str(profile),
                   CLOUDFLARE_AUTH_USE_KEYRING="true" if os.name == "nt" else "false")
    # Never forward raw tool output: auth token, OAuth URLs and registry
    # credentials can appear in it. Report only fixed stage names and time.
    done = Event()
    started = time.monotonic()

    def heartbeat():
        while not done.wait(PROGRESS_INTERVAL):
            print(f"{progress}: still working ({int(time.monotonic() - started)}s elapsed)",
                  flush=True)

    worker = None
    if progress:
        print(f"{progress} (timeout {TOOL_TIMEOUT}s)", flush=True)
        worker = Thread(target=heartbeat, daemon=True)
        worker.start()
    try:
        result = subprocess.run(args, input=data, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, cwd=cwd, env=env,
                                timeout=TOOL_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Failure(f"{progress or 'Deployment tool'} timed out after {TOOL_TIMEOUT}s. "
                      "Check connectivity or browser login. No automatic retry.") from None
    finally:
        done.set()
        if worker is not None:
            worker.join()
    if result.returncode:
        raise Failure(f"{progress or 'Deployment tool'} failed (exit {result.returncode}). "
                      "Check Node/npm, registry access and Cloudflare login.")
    if progress:
        print(f"{progress}: done ({time.monotonic() - started:.1f}s)", flush=True)
    return result.stdout.strip()


def portable_node(folder):
    if not sys.stdin.isatty() or input("Download verified Node.js 24 for this deployment? [y/N] ").lower() != "y":
        raise Failure("Node.js 24 with npm required.")
    name = "node-v24.24.0-win-x64"
    archive = folder / "node.zip"
    print("Downloading temporary Node.js runtime...", flush=True)
    url = f"https://nodejs.org/dist/v24.24.0/{name}.zip"
    with urllib.request.urlopen(url, timeout=30) as source, archive.open("xb") as out:
        for chunk in iter(lambda: source.read(65536), b""):
            if out.tell() + len(chunk) > 100 << 20:
                raise Failure("Unexpected Node.js download size.")
            out.write(chunk)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != (
                "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc"):
            raise Failure("Node.js integrity check failed.")
    with zipfile.ZipFile(archive) as source:
        source.extractall(folder)
    return str(folder / name / "node.exe"), str(folder / name / "npm.cmd")


def wrangler(folder, credentials, *, bootstrap=False):
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    hint = "Install Node.js 24 LTS with npm and reopen the terminal."
    if bootstrap and os.name == "nt":
        try:
            version = run([node, "--version"], folder) if node else b""
        except (OSError, Failure):
            version = b""
        if (not npm or not (Path(npm).parent / "node_modules/npm/bin/npm-cli.js").is_file()
                or not re.fullmatch(rb"v(?:22|24)\.\d+\.\d+", version)
                or tuple(map(int, version[1:].split(b"."))) < (22, 19, 0)):
            node, npm = portable_node(folder)
    if not node or not npm:
        raise Failure(hint)
    version = run([node, "--version"], folder)
    if not re.fullmatch(rb"v\d+\.\d+\.\d+", version) or tuple(
            map(int, version[1:].split(b"."))) < (22, 19, 0):
        raise Failure(hint)

    # Reconstruct in a private directory with a fresh cache and no package scripts.
    for file in ("package.json", "package-lock.json"):
        shutil.copyfile(TOOLS / file, folder / file)
    expected = json.loads((folder / "package.json").read_bytes())["dependencies"]["wrangler"]
    print("Checking isolated Wrangler", expected, flush=True)
    npm_cli = [npm]
    if os.name == "nt":
        # Avoid invoking cmd.exe with a path controlled by the caller.
        entrypoint = Path(npm).parent / "node_modules/npm/bin/npm-cli.js"
        if not entrypoint.is_file():
            raise Failure(hint)
        npm_cli = [node, str(entrypoint)]
    run([*npm_cli, "ci", "--ignore-scripts", "--no-fund", "--no-audit", "--prefer-offline",
         "--cache=" + str(folder / "npm-cache"), "--include=optional", "--registry=https://registry.npmjs.org/",
         "--userconfig=" + os.devnull], folder, progress="Installing locked Wrangler dependencies")
    entry = folder / "node_modules/wrangler/wrangler-dist/cli.js"

    # Keep the user's normal Wrangler login and any legacy profiles separate.
    profile = folder / "profile"
    profile.mkdir(mode=0o700)
    private = profile / ".wrangler"
    private.mkdir(exist_ok=True, mode=0o700)
    vault.check(private, directory=True)
    if os.name == "nt":
        # Stage Wrangler's optional native Credential Manager backend from
        # the same lock. Never let Wrangler download this at login.
        bindings = private / "native" / "keyring" / "node_modules" / "@napi-rs"
        shutil.copytree(folder / "node_modules" / "@napi-rs", bindings)
        run([node, "-e", "require('./keyring')"], bindings, profile=profile,
            progress="Checking Windows credential backend")

    # Only persist the pinned CLI's credential file. Browser login uses
    # Windows Credential Manager encryption, or mode 0600 in a private POSIX
    # directory. Preserve refresh-token rotation across commands.
    session = private / "config" / ("default.enc" if os.name == "nt" else "default.toml")
    saved = credentials / "cloudflare.bin"
    if saved.exists():
        session.parent.mkdir(mode=0o700)
        vault.create(session, vault.load(saved))

    def invoke(*args, data=b""):
        stage = {
            ("--version",): "Checking Wrangler version",
            ("whoami", "--json"): "Checking Cloudflare account",
            ("auth", "token", "--json"): "Checking deployment credential",
            ("deploy", "--dry-run"): "Checking Worker build",
            ("deploy",): "Publishing new Worker",
            ("secret", "bulk"): "Provisioning Worker secrets",
        }.get(args)
        if args and args[0] == "login":
            stage = "Waiting for browser authorization"
        try:
            return run([node, "--no-warnings", str(entry), *args], folder, data=data,
                       profile=profile, progress=stage)
        finally:
            if session.exists():
                temporary = credentials / (secrets.token_hex(16) + ".bin")
                vault.store(temporary, session.read_bytes())
                temporary.replace(saved)

    if invoke("--version") != expected.encode():
        raise Failure("Unexpected Wrangler version.")
    return invoke


def build(folder, invoke, account, name):
    if not re.fullmatch(NAME, name) or not re.fullmatch(ACCOUNT, account):
        raise Failure("Invalid Worker name or account.")
    source = ROOT / "relay"
    config = (source / "wrangler.toml").read_text(encoding="utf-8")
    config = re.sub(r'^name = "[^"]+"\n', "", config, count=1)
    config = f'name = "{name}"\naccount_id = "{account}"\n' + config
    (folder / "wrangler.toml").write_bytes(config.encode())
    digest = hashlib.sha256(config.encode())
    for file in sorted(source.glob("*.mjs")):
        if file.name.endswith(".test.mjs") or file.name == "local.mjs":
            continue
        data = file.read_bytes()
        (folder / file.name).write_bytes(data)
        digest.update(file.name.encode() + b"\0" + hashlib.sha256(data).digest())
    invoke("deploy", "--dry-run")
    return digest.hexdigest()


class MissingSubdomain(Failure):
    def __init__(self, account, create):
        super().__init__("No workers.dev subdomain. Use setup or register one in Cloudflare.")
        self.account = account
        self.create = create


def cloud(invoke, requested, name):
    try:
        identity = json.loads(invoke("whoami", "--json"))
        accounts = {a["id"]: a["name"] for a in identity["accounts"]}
        if identity.get("loggedIn") is not True or not accounts:
            raise Failure()
        auth = json.loads(invoke("auth", "token", "--json"))
        if auth["type"] != "oauth" or not auth["token"]:
            raise Failure()
    except (Failure, ValueError, KeyError):
        raise Failure("Cloudflare login required. Run deploy login first.") from None
    if requested is None and len(accounts) == 1:
        requested = next(iter(accounts))
    if requested is None and sys.stdin.isatty():
        for key, label in accounts.items():
            print(ascii(label), ascii(key))
        requested = input("Cloudflare account ID: ").strip()
    if requested not in accounts or not re.fullmatch(ACCOUNT, requested):
        for key, label in accounts.items():
            print(ascii(label), ascii(key))
        raise Failure("Select one listed account using --account ID during prepare.")
    print("Cloudflare account", ascii(accounts[requested]), requested)
    base = f"https://api.cloudflare.com/client/v4/accounts/{requested}/workers"

    def api(path, method=None, **kwargs):
        response = httpx.request(method or ("POST" if kwargs else "GET"), base + path,
                                 headers={"Authorization": "Bearer " + auth["token"]},
                                 follow_redirects=False, timeout=20, trust_env=False, **kwargs)
        if (path == "/subdomain" and method is None and response.status_code in (400, 404)
                and [e.get("code") for e in response.json().get("errors", [])] == [10007]):
            def create(label):
                if not re.fullmatch(LABEL, label):
                    raise Failure("Invalid subdomain.")
                result = api("/subdomain", method="PUT", json={"subdomain": label})
                if result.get("subdomain") != label:
                    raise Failure("Check account subdomain before continuing.")
            raise MissingSubdomain(requested, create)
        if not response.is_success or response.json().get("success") is not True:
            raise Failure("Cloudflare refused the request. Check workers.dev, permissions and name.")
        return response.json()["result"]

    print("Checking workers.dev subdomain", flush=True)
    subdomain = api("/subdomain")["subdomain"]
    if not re.fullmatch(LABEL, subdomain) or not re.fullmatch(NAME, name):
        raise Failure("Check your workers.dev subdomain in the dashboard.")
    origin = f"https://{name}.{subdomain}.workers.dev"

    def reserve():
        # Create-only API. A name collision or ambiguous response is terminal.
        print("Reserving new Worker name", flush=True)
        created = api("/workers", json={
            "name": name, "logpush": False, "observability": {"enabled": False},
            "subdomain": {"enabled": False, "previews_enabled": False},
            "tags": [], "tail_consumers": [],
        })
        if created.get("name") != name or not created.get("id"):
            raise Failure("Could not confirm Worker creation.")

    return requested, origin, reserve


def prepare(home, args, folder, invoke):
    if home.exists() and any(home.iterdir()):
        raise Failure("Use a new empty --home directory. Existing installations are preserved.")
    name = getattr(args, "name", None) or "gateway-" + secrets.token_hex(12)
    if not re.fullmatch(NAME, name):
        raise Failure("Choose a lowercase DNS label for the new Worker.")
    account, provider_origin, _ = cloud(invoke, args.account, name)
    origin = getattr(args, "origin", None) or provider_origin
    cli.validate(origin, args.device)
    if origin != provider_origin and (not origin.startswith("https://") or
            origin != origin.lower() or origin.endswith(".workers.dev") or ":" in origin[8:] or
            not all(re.fullmatch(LABEL, label) for label in origin[8:].split("."))):
        raise Failure("Use an exact lowercase custom HTTPS origin without a port or path.")
    build_hash = build(folder, invoke, account, name)
    print(f"Proposed MCP URL {origin}/v1/{args.device}/mcp")
    cimd = getattr(args, "cimd", False)
    if cimd and getattr(args, "callback", None):
        raise Failure("CIMD uses the documented stable callback; do not supply --callback.")
    callback = None if cimd else (args.callback or input("Paste the exact callback URL shown by ChatGPT: ").strip())
    if not cimd:
        try:
            connect.validate_callback(callback)
        except ValueError:
            raise Failure("The callback must be the exact HTTPS redirect URI from ChatGPT.") from None
    home.mkdir(mode=0o700, exist_ok=True)
    vault.check(home, directory=True)
    with cli.lease(home) as acquired:
        if not acquired:
            raise Failure("Home is busy.")
        cli.initialize(home, origin, args.device, demo=True)
        cli.pair(home, cli.read_config(home), bearer=False)
        rows = connect.cimd_rows(home) if cimd else connect.register(home, callback)
        data = json.dumps(rows, separators=(",", ":")).encode()
        vault.create(home / "registration.json", data)
        (home / "registration.json").replace(home / "devices.json")
        plan = dict(name=name, account=account, build=build_hash,
                    registration=hashlib.sha256(data).hexdigest())
        if origin != provider_origin:
            plan.update(provider_origin=provider_origin, custom_origin=origin)
        if cimd:
            plan.update(mode=connect.CIMD_MODE, protocol=1)
        vault.create(home / "deployment.json", json.dumps(plan).encode())
    print("Prepared locally. Review the account and URL before deploy apply.")


def verify(config, *, cimd=False):
    origin = config["origin"]
    path = "/v1/" + config["device"] + "/mcp"
    cli.validate(origin, config["device"])
    if not origin.startswith("https://"):
        raise Failure("Verification requires a gateway deployment URL.")
    print("Verifying published OAuth metadata", flush=True)
    for attempt in range(6):
        if attempt:
            time.sleep(3)
        try:
            with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
                def metadata(route):
                    result = client.get(origin + "/.well-known/oauth-" + route)
                    result.raise_for_status()
                    return result.json()

                resource = metadata("protected-resource" + path)
                server = metadata("authorization-server")
                if (resource.get("resource") == origin + path and
                        resource.get("authorization_servers") == [origin] and
                        server.get("issuer") == origin and
                        server.get("authorization_endpoint") == origin + "/authorize" and
                        server.get("token_endpoint") == origin + "/token" and
                        "S256" in server.get("code_challenge_methods_supported", []) and
                        (not cimd or (server.get("client_id_metadata_document_supported") is True and
                         server.get("token_endpoint_auth_methods_supported") == ["none"] and
                         server.get("authorization_response_iss_parameter_supported") is True))):
                    print("Published metadata verified.", origin + path)
                    return
        except (httpx.HTTPError, ValueError):
            pass
    raise Failure("Cannot verify published metadata. Check Cloudflare, then use deploy verify.")


def apply(home, folder, invoke):
    vault.check(home, directory=True)
    with cli.lease(home) as acquired:
        if not acquired:
            raise Failure("Stop the agent before deploying.")
        for file in ("deployment.json", "devices.json"):
            vault.check(home / file)
        plan = json.loads((home / "deployment.json").read_bytes())
        config = cli.read_config(home)
        token = cli.credential(home, config)
        data = (home / "devices.json").read_bytes()
        rows = json.loads(data)
        name = plan["name"]
        binding = [config["origin"], config["device"], connect.digest(token)]
        cimd = plan.get("mode") == connect.CIMD_MODE
        if cimd:
            expected = connect.cimd_rows(home)
        else:
            oauth = connect.registration(home, binding)
            expected = connect.register(home, oauth["callback"])
        if rows != expected:
            raise Failure("Registration mismatch.")
        account, origin, reserve = cloud(invoke, plan["account"], name)
        if (account != plan["account"] or origin != plan.get("provider_origin", config["origin"]) or
                config["origin"] != plan.get("custom_origin", origin) or
                set(rows) != {config["device"]} or
                plan["registration"] != hashlib.sha256(data).hexdigest() or
                plan["build"] != build(folder, invoke, account, name)):
            raise Failure("Plan changed. Prepare again in a new directory.")
        print("Create a public Worker and two SQLite Durable Object classes at", origin)
        print("Account quotas apply. No change of plan. Existing Workers are preserved.")
        if "custom_origin" in plan:
            print("OAuth origin:", config["origin"], "You must attach this domain in Cloudflare.")
        if not (sys.stdin.isatty() and sys.stdout.isatty()) or input("Type CREATE to publish: ") != "CREATE":
            raise Failure("Cancelled before deployment.")
        if (home / "deployment.started").exists():
            raise Failure("Deployment already attempted. Check Cloudflare, then use deploy verify.")
        vault.create(home / "deployment.started", b"")
        print("Beginning deployment. Check the dashboard if interrupted.", flush=True)
        try:
            reserve()
            invoke("deploy")
            invoke("secret", "bulk", data=json.dumps({"DEVICES": data.decode()}).encode())
        except Exception as error:
            stage = str(error) if isinstance(error, Failure) else "Cloud request interrupted."
            raise Failure(stage + " Check the new Worker in Cloudflare. Rerun setup for read-only "
                          "verification or use --home with a fresh directory for a new Worker.") from None
    if "custom_origin" in plan:
        input("Attach your domain to the new Worker in Cloudflare, then press Enter to verify: ")
    if cimd:
        verify(config, cimd=True)
        print("Add the MCP URL in ChatGPT with OAuth and CIMD. No client secret required.")
    else:
        verify(config)
        print("Start the agent and run connect show in a private terminal.")


def login(invoke, profile):
    print("Complete Wrangler login in your browser.", flush=True)
    invoke("login", "--scopes", "account:read", "user:read", "workers_scripts:write")
    if (not (profile / "cloudflare.bin").is_file() or
            json.loads(invoke("whoami", "--json")).get("loggedIn") is not True):
        raise Failure("Login incomplete. Check browser access and local callback port 8976.")
    print("Wrangler login completed.")


def start_agent(args):
    flags = ["--debug-full"] if args.debug_full else ["--debug"] if args.debug else []
    print("Keep this window open. Profile:", ascii(str(args.home)), flush=True)
    return cli.main(["--home", str(args.home), "run", *flags])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    commands.add_parser("login")
    commands.add_parser("check")
    for action in ("prepare", "apply", "verify", "setup"):
        command = commands.add_parser(action)
        command.add_argument("--home", type=Path, default=Path.home() /
                             (".remote-mcp-genesis-iv" if action == "setup" else ".remote-mcp-gateway"))
        if action in ("prepare", "setup"):
            command.add_argument("--account")
            command.add_argument("--origin", help="custom HTTPS origin you will map to this Worker")
            command.add_argument("--name", help="new workers.dev name")
            command.add_argument("--device", required=action == "prepare")
            if action == "prepare":
                command.add_argument("--callback")
                command.add_argument("--cimd", action="store_true")
            else:
                modes = command.add_mutually_exclusive_group()
                modes.add_argument("--debug", action="store_true")
                modes.add_argument("--debug-full", action="store_true")
                command.set_defaults(cimd=True, callback=None)
    args = parser.parse_args(argv)
    try:
        if args.action == "verify":
            vault.check(args.home, directory=True)
            config = cli.read_config(args.home)
            path = args.home / "devices.json"
            vault.check(path)
            rows = json.loads(path.read_bytes())
            cimd = rows.get(config["device"], {}).get("builtin", {}).get("clientMode") == connect.CIMD_MODE
            verify(config, cimd=cimd)
            return 0
        resume = False
        if args.action == "setup":
            if args.home.exists() and any(args.home.iterdir()):
                vault.check(args.home, directory=True)
                path = args.home / "deployment.json"
                if not path.is_file():
                    raise Failure("Incomplete or unrelated profile. Preserve it and use --home NEW_DIRECTORY.")
                vault.check(path)
                plan = json.loads(path.read_bytes())
                config = cli.read_config(args.home)
                if (plan.get("protocol") != 1 or plan.get("mode") != connect.CIMD_MODE or
                        (args.origin and args.origin != config["origin"]) or
                        (args.account and args.account != plan["account"]) or
                        (args.name and args.name != plan["name"]) or
                        (args.device and args.device != config["device"]) or
                        json.loads((args.home / "devices.json").read_bytes()) != connect.cimd_rows(args.home)):
                    raise Failure("Wrong deployment or credential. Check profile or use --home NEW_DIRECTORY.")
                if (args.home / "deployment.started").exists():
                    print("Checking existing deployment. No cloud writes.", flush=True)
                    verify(config, cimd=True)
                    return start_agent(args)
                resume = True
            else:
                args.device = args.device or "home-pc"
                for legacy in (".remote-mcp-chatgpt", ".remote-mcp-gateway", "gateway-chat"):
                    try:
                        if (Path.home() / legacy).exists():
                            print("Earlier profile detected and preserved:", legacy)
                    except PermissionError:
                        pass
        with TemporaryDirectory() as tmp, ExitStack() as locks:
            folder = Path(tmp)
            profile = folder if args.action == "check" else Path.home() / (".remote-mcp-cloudflare-iv" if args.action == "setup" else ".remote-mcp-cloudflare")
            profile.mkdir(mode=0o700, exist_ok=True)
            vault.check(profile, directory=True)
            if not locks.enter_context(cli.lease(profile)):
                raise Failure("Deployment in progress. Wait for it to finish.")
            invoke = wrangler(folder, profile, bootstrap=args.action == "setup")
            if args.action == "check":
                build(folder, invoke, "0" * 32, "gateway-" + "0" * 24)
                print("Local Worker build passed.")
            elif args.action == "login":
                login(invoke, profile)
            elif args.action == "setup":
                try:
                    authorized = ((profile / "cloudflare.bin").is_file() and
                                  json.loads(invoke("whoami", "--json")).get("loggedIn") is True)
                except (Failure, ValueError):
                    authorized = False
                if not authorized:
                    login(invoke, profile)
                if not resume:
                    try:
                        prepare(args.home, args, folder, invoke)
                    except MissingSubdomain as missing:
                        label = "gateway-" + secrets.token_hex(8)
                        print("Create account-wide workers.dev subdomain", label + ".workers.dev",
                              "for account", missing.account)
                        if not (sys.stdin.isatty() and sys.stdout.isatty()) or input(
                                "Type REGISTER to create the subdomain: ") != "REGISTER":
                            raise Failure("Subdomain registration cancelled.")
                        missing.create(label)
                        args.account = missing.account
                        prepare(args.home, args, folder, invoke)
                apply(args.home, folder, invoke)
            elif args.action == "prepare":
                prepare(args.home, args, folder, invoke)
            else:
                apply(args.home, folder, invoke)
        if args.action == "setup":
            return start_agent(args)
        return 0
    except KeyboardInterrupt:
        return 130
    except Failure as error:
        print(str(error), file=sys.stderr)
    except httpx.HTTPError:
        print("Cloudflare network failure. Check DNS, TLS and the dashboard before retrying.", file=sys.stderr)
    except Exception as error:
        print("Setup failed.", type(error).__name__, "See docs/deploy.md.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
