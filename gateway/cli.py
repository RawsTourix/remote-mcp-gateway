"""Foreground operator interface. No secrets in process arguments."""

import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import urlsplit

from . import operator, secrets as vault


def validate(origin, device):
    if not re.fullmatch(r"[a-z0-9-]{1,48}", device):
        raise ValueError("device")
    if not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin):
        raise ValueError("origin")
    url = urlsplit(origin)
    if url.port == 0 or (url.scheme != "https" and url.hostname != "127.0.0.1"):
        raise ValueError("origin")


def demo_server():
    fixture = Path(__file__).resolve().parents[1] / "tests" / "upstream_fixture.py"
    if not fixture.is_file():
        raise FileNotFoundError("demo needs the project checkout")
    return dict(command=sys.executable, args=[str(fixture)],
                tools={"echo": "allow"}, resources=[])


def initialize(home, origin, device, demo, name=None):
    validate(origin, device)
    servers = {"demo": demo_server()} if demo else {}
    config = dict(origin=origin, device=device, servers=servers)
    if name is not None:
        operator.validate_name(name)
        config["name"] = name
    vault.create(home / "config.json", json.dumps(config, indent=2).encode())


def distinct_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key in local configuration")
    return obj


def read_config(home):
    file = home / "config.json"
    vault.check(file)
    data = json.loads(file.read_bytes(), object_pairs_hook=distinct_keys)
    if "name" in data:
        operator.validate_name(data["name"])
    if set(data) - {"name"} != {"origin", "device", "servers"} or not isinstance(data["servers"], dict):
        raise ValueError("config")
    validate(data["origin"], data["device"])
    return data


def pair(home, config, *, bearer=True):
    if bearer and not sys.stdout.isatty():
        raise PermissionError("pairing requires private terminal")
    agent = secrets.token_urlsafe(32)
    device = config["device"]
    binding = dict(origin=config["origin"], device=device, token=agent)
    hashes = {"agent": hashlib.sha256(agent.encode()).hexdigest()}
    if bearer:
        client = secrets.token_urlsafe(32)
        hashes["client"] = hashlib.sha256(client.encode()).hexdigest()
    if operator.has_pairing(home):
        raise FileExistsError("verifiers already exist")
    vault.store(home / "agent.bin", json.dumps(binding).encode())
    vault.create(home / "devices.json", json.dumps({device: hashes}).encode())
    if bearer:
        print("Relay verifiers written to devices.json. Save the client token now.")
        print(client)


def credential(home, config):
    binding = json.loads(vault.load(home / "agent.bin"))
    if any(config[k] != binding[k] for k in ("origin", "device")):
        raise PermissionError("pairing mismatch")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", binding["token"]):
        raise ValueError("invalid token")
    return binding["token"]


@contextmanager
def lease(home):
    # OS releases the lock even on abnormal exit. Never signal a PID from disk.
    path = home / "run.lock"
    with os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), "r+b") as f:
        vault.check(path)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            yield False
        else:
            yield True


async def read_answer():
    # Poll the console so shutdown and cancellation leave no blocked reader.
    if os.name == "nt":
        import msvcrt
        answer = ""
        while len(answer) < 32:
            if msvcrt.kbhit():
                char = msvcrt.getwch()
                if char in "\r\n":
                    print(file=sys.stderr)
                    return answer
                if char in ("\0", "\xe0"):
                    return ""
                answer = answer[:-1] if char == "\b" else answer + char
            await asyncio.sleep(0.03)
        return ""
    import select
    fd = sys.stdin.fileno()
    while not select.select([fd], [], [], 0)[0]:
        await asyncio.sleep(0.05)
    return os.read(fd, 64).decode("ascii", "replace").rstrip("\r\n")


class Confirm:
    def __init__(self):
        self.lock = asyncio.Lock()

    async def __call__(self, server, tool, arguments):
        if not (sys.stdin.isatty() and sys.stderr.isatty()) or self.lock.locked():
            return False
        message = json.dumps(dict(server=server, tool=tool, arguments=arguments),
                             ensure_ascii=True, allow_nan=False)
        if len(message) > 4096:
            return False
        async with self.lock:
            nonce = secrets.token_hex(4)
            print("Untrusted request:", message, file=sys.stderr)
            print("Approve once by entering", nonce, "then Enter (hidden on Windows).",
                  file=sys.stderr, flush=True)
            try:
                async with asyncio.timeout(20):
                    return await read_answer() == nonce
            except (TimeoutError, OSError):
                return False


def status(home):
    with lease(home) as acquired:
        if acquired:
            state = "stopped"
        elif (home / "stop").exists():
            state = "running, stop requested"
        elif (home / "connected").exists():
            state = "running, relay connected"
        else:
            state = "running, relay disconnected"
    return state


def panel(home):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Remote MCP Gateway")
    frame = ttk.Frame(root, padding=18)
    frame.pack()
    message = tk.StringVar()
    ttk.Label(frame, textvariable=message, width=46).pack(pady=8)

    def refresh():
        try:
            state = status(home)
            message.set("Process: " + state)
            button.configure(state="normal" if state.startswith("running") else "disabled")
            root.after(1000, refresh)
        except OSError:
            message.set("Cannot read private state. Check permissions.")
            button.configure(state="disabled")

    def request_stop():
        try:
            (home / "stop").touch(mode=0o600)
            button.configure(state="disabled")
        except OSError:
            message.set("Stop failed. Use Ctrl+C in the agent terminal.")

    button = ttk.Button(frame, text="Stop agent", command=request_stop)
    button.pack()
    refresh()
    root.mainloop()


def settings(config):
    print("MCP CONNECTION SETTINGS")
    print("----------------------------------------")
    print("Name: Remote MCP Gateway")
    print(f"Server URL: {config['origin']}/v1/{config['device']}/mcp")
    print("Transport: Streamable HTTP")
    print("Authentication: OAuth 2.0 / ChatGPT CIMD / PKCE S256")
    print("----------------------------------------")
    print("Add a remote MCP server in ChatGPT. Select OAuth and CIMD.")
    print("At consent, run gateway.cmd connect approve with the same profile.", flush=True)


async def serve(home, debug=False, full=False):
    from .agent import run
    from .manager import track_sessions

    with lease(home) as acquired:
        if not acquired:
            raise RuntimeError("already running")
        connected = home / "connected"
        verified = home / "route.ready"

        def on_connection(online):
            if online:
                connected.touch(mode=0o600)
            else:
                connected.unlink(missing_ok=True)
                verified.unlink(missing_ok=True)

        on_connection(False)
        marker = home / "stop"
        marker.unlink(missing_ok=True)
        config = read_config(home)
        key_file = home / "agent.bin"
        vault.check(key_file)
        snapshot = key_file.read_bytes()
        token = credential(home, config)
        stop = asyncio.Event()

        snapshot_path = home / "sessions.json"
        snapshot_path.unlink(missing_ok=True)

        async def monitor():
            previous = []
            try:
                while not marker.exists():
                    vault.check(key_file)
                    if key_file.read_bytes() != snapshot:
                        break
                    current = sorted(sessions)
                    if previous != current:
                        try:
                            operator.replace_json(snapshot_path, current)
                        except PermissionError:
                            # A Windows reader may transiently block replacement.
                            pass
                        else:
                            previous = current
                    await asyncio.sleep(0.25)
            except OSError:
                pass
            stop.set()

        options = {}
        if (home / "deployment.json").exists():
            vault.check(home / "deployment.json")
            from .connect import cimd_rows, CIMD_MODE
            plan = json.loads((home / "deployment.json").read_bytes())
            if plan.get("mode") == CIMD_MODE:
                if plan.get("protocol") != 1 or not (home / "deployment.started").is_file():
                    raise operator.Guidance("Complete Genesis IV setup before starting this profile.")
                builtin = cimd_rows(home)[config["device"]]["builtin"]

                def ready():
                    verified.touch(mode=0o600)
                    print("Remote MCP Gateway\nCloudflare Worker: Verified\nLocal agent: Ready")
                    print("Connection: Established (synthetic MCP echo passed)")
                    settings(config)
                options.update(builtin=builtin, ready=ready)

        from .events import Events
        keys = [token, hashlib.sha256(token.encode()).hexdigest()]
        for filename in ("oauth.bin", "previous-oauth.bin"):
            if (home / filename).is_file():
                data = json.loads(vault.load(home / filename))
                keys.extend([data["secret"], data["id"]])
        with Events(home, keys, debug, full).active(), track_sessions() as sessions:
            async with asyncio.TaskGroup() as tasks:
                watcher = tasks.create_task(monitor())
                try:
                    await run(config["origin"], config["device"], token,
                              config["servers"], Confirm(), stop, on_connection=on_connection, **options)
                finally:
                    watcher.cancel()
                    on_connection(False)
                    snapshot_path.unlink(missing_ok=True)


def check_config(home):
    """Check policy and the local installation without starting upstreams."""
    from .manager import Manager, _verify_program

    config = read_config(home)
    servers = config["servers"]
    Manager(servers, None)
    for alias, entry in servers.items():
        if "command" in entry:
            file = Path(entry["command"])
            if not file.is_file() or not os.access(file, os.X_OK):
                print(alias, "executable missing or inaccessible", file=sys.stderr)
                return 1
            _verify_program(entry)
        rules = [r if isinstance(r, str) else r["action"]
                 for r in entry.get("tools", {}).values()]
        print(alias, "automatic tools", rules.count("allow"), "interactive tools",
              rules.count("ask"), "readable resources", len(entry.get("resources", [])))
    if (home / "agent.bin").exists():
        credential(home, config)
        print("Local credential binding OK")
    else:
        print("Not paired yet")
    print("Configuration OK. No server connections attempted.")
    return 0


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help for syntax.\n")


def main(argv=None):
    parser = Parser(allow_abbrev=False)
    parser.add_argument("--home", type=Path, default=Path.home() / ".remote-mcp-gateway")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="create a profile")
    init.add_argument("origin")
    init.add_argument("device")
    init.add_argument("--demo", action="store_true")
    init.add_argument("--name", help="private display name")
    operator.add_commands(commands)
    pairing = commands.add_parser("pair", help="create relay verifiers and a bound agent key")
    pairing.add_argument("--oauth-only", action="store_true", help="omit static client token")
    commands.add_parser("revoke", aliases=["forget"], help="remove local pairing and stop")
    for name, description in {
        "check": "validate configuration without launching servers",
        "status": "show process, relay and pairing status",
        "run": "start the foreground agent",
        "stop": "request graceful shutdown",
        "panel": "open the optional status and stop window",
    }.items():
        commands.add_parser(name, help=description)
    modes = commands.choices["run"].add_mutually_exclusive_group()
    modes.add_argument("--debug", action="store_true")
    modes.add_argument("--debug-full", action="store_true")
    for subparser in commands.choices.values():
        subparser.allow_abbrev = False
    args = parser.parse_args(argv)
    home = args.home
    try:
        if args.command == "diagnose":
            return operator.diagnose(home, read_config, credential, status)
        if args.command == "init":
            home.mkdir(mode=0o700, exist_ok=True)
        vault.check(home, directory=True)
        if args.command == "init":
            initialize(home, args.origin, args.device, args.demo, args.name)
            print("Created", home / "config.json")
        elif args.command == "check":
            return check_config(home)
        elif args.command == "servers":
            operator.list_servers(home, read_config(home), status(home))
        elif args.command in ("pair", "migrate", "configure", "add", "remove", "grant", "deny"):
            with lease(home) as acquired:
                if not acquired:
                    raise operator.Guidance("Stop the agent and wait for other edits to finish.")
                config = read_config(home)
                if args.command == "pair":
                    pair(home, config, bearer=not args.oauth_only)
                    if args.oauth_only:
                        print("Agent verifier created. Configure OAuth at the relay.")
                else:
                    if args.command == "migrate" and (home / "agent.bin").exists():
                        credential(home, config)
                    operator.edit(home, config, args, validate, demo_server)
        elif args.command == "run":
            # Upstream SDK validation errors may include untrusted payloads.
            previous = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            try:
                asyncio.run(serve(home, args.debug, args.debug_full))
            finally:
                logging.disable(previous)
        elif args.command == "panel":
            panel(home)
        elif args.command == "status":
            state = status(home)
            print("Process:", state)
            if state == "running, relay connected":
                print("MCP route:", "echo verified" if (home / "route.ready").exists() else "unverified")
            config = read_config(home)
            if "name" in config:
                print("Device:", config["name"])
            print("Servers:", len(config["servers"]))
            if (home / "agent.bin").exists():
                credential(home, config)
                print("Paired locally")
            else:
                print("Unpaired")
        else:
            if args.command in ("revoke", "forget"):
                for filename in operator.PAIRING_FILES:
                    (home / filename).unlink(missing_ok=True)
                print("Remove the device from DEVICES on the relay too.")
            (home / "stop").touch(mode=0o600)
            print("Stop requested")
    except operator.Guidance as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("Command failed.", type(exc).__name__,
              "Check private permissions, pairing, terminal and configuration. See docs/operator.md.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
