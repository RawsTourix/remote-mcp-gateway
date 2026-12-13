"""Optional real runtime loopback. Supply WORKERD absolute path to a verified binary."""
import os
from pathlib import Path
import socket
import tempfile

CONFIG = """
using Workerd = import "/workerd/workerd.capnp";
const config :Workerd.Config = (
 services = [(name = "main", worker = (
  compatibilityDate = "2026-10-01",
  modules = [(name = "test.mjs", esModule = embed "test.mjs"),
             (name = "worker.mjs", esModule = embed "worker.mjs")],
  bindings = [(name = "DEVICES", text = embed "devices.json"),
              (name = "DEVICES_DO", durableObjectNamespace = (className = "Device"))],
  durableObjectNamespaces = [(className = "Device", uniqueKey = "test-only", enableSql = true)],
  durableObjectStorage = (inMemory = void)
 ))],
 sockets = [(name = "local", address = "127.0.0.1:PORT", http = (), service = "main")]
);
"""

# Model TLS termination in the test front-end only. Leave Worker unchanged.
ENTRY = """
import worker from "./worker.mjs";
export { Device } from "./worker.mjs";
export default {fetch(req, env) {
  return worker.fetch(new Request(req.url.replace(/^http:/, "https:"), req), env);
}};
"""


def launch(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    directory = Path(directory)
    (directory / "worker.mjs").write_bytes(
        (Path(__file__).resolve().parents[1] / "relay/worker.mjs").read_bytes())
    (directory / "devices.json").write_text(os.environ["DEVICES"])
    (directory / "test.mjs").write_text(ENTRY)
    (directory / "config.capnp").write_text(CONFIG.replace("PORT", str(port)))
    print(port, flush=True)
    os.chdir(directory)
    binary = os.environ["WORKERD"]
    os.execv(binary, [binary, "serve", "config.capnp"])


if __name__ == "__main__":
    launch(os.environ["WORKERD_TMP"])
