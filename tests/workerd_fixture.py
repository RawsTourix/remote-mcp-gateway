"""Optional real runtime loopback. Supply WORKERD absolute path to a verified binary."""

import os
import json
from pathlib import Path
import socket
import datetime
import ipaddress

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

CONFIG = """
using Workerd = import "/workerd/workerd.capnp";
const config :Workerd.Config = (
 services = [(name = "main", worker = (
  compatibilityDate = "2026-10-01",
  globalOutbound = "issuer",
  modules = [
             (name = "worker.mjs", esModule = embed "worker.mjs"),
             (name = "issuer.mjs", esModule = embed "issuer.mjs"),
             (name = "oauth.mjs", esModule = embed "oauth.mjs")],
  bindings = [(name = "OAUTH", text = embed "oauth.json"),
              (name = "DEVICES", text = embed "devices.json"),
              (name = "AUTH_DO", durableObjectNamespace = (className = "Authorization")),
              (name = "DEVICES_DO", durableObjectNamespace = (className = "Device"))],
  durableObjectNamespaces = [(className = "Authorization", uniqueKey = "auth-only", enableSql = true),
                             (className = "Device", uniqueKey = "test-only", enableSql = true)],
  durableObjectStorage = (inMemory = void)
 )), (name = "issuer", worker = (
  compatibilityDate = "2026-10-01",
  modules = [(name = "mock_issuer.mjs", esModule = embed "mock_issuer.mjs")],
  bindings = [(name = "TEST_TOKEN", text = embed "token"),
              (name = "RESOURCE", text = "https://127.0.0.1:PORT/v1/demo/mcp")]
 ))],
 sockets = [(name = "local", address = "127.0.0.1:PORT", https = (tlsOptions = (
   keypair = (privateKey = embed "tls.key", certificateChain = embed "cert.pem"))), service = "main")]
);
"""


def identity(directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test-only")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(minutes=10))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    (directory / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (directory / "tls.key").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )


def launch(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    directory = Path(directory)
    (directory / "worker.mjs").write_bytes(
        (Path(__file__).resolve().parents[1] / "relay/worker.mjs").read_bytes()
    )
    if os.getenv("TRACE_HIBERNATION") == "1":
        # Isolated lab only. Report number of sockets recovered, no identifiers.
        entry = directory / "worker.mjs"
        marker = "constructor(ctx, env) {"
        source = entry.read_text()
        assert source.count(marker) == 1
        entry.write_text(
            source.replace(
                marker,
                marker
                + ' console.error("test constructor", ctx.getWebSockets().length);',
            )
        )
    (directory / "issuer.mjs").write_bytes(
        (Path(__file__).resolve().parents[1] / "relay/issuer.mjs").read_bytes()
    )
    (directory / "oauth.mjs").write_bytes(
        (Path(__file__).resolve().parents[1] / "relay/oauth.mjs").read_bytes()
    )
    (directory / "mock_issuer.mjs").write_bytes(
        Path(__file__).with_name("mock_issuer.mjs").read_bytes()
    )
    (directory / "oauth.json").write_text(
        json.dumps(
            {
                "origin": f"https://127.0.0.1:{port}",
                "issuer": "https://issuer.invalid",
                "endpoint": "https://issuer.invalid/introspect",
                "rsId": "resource",
                "secret": "test-only",
            }
        )
    )
    (directory / "token").write_text(os.getenv("GATEWAY_MOCK_OAUTH", ""))
    (directory / "devices.json").write_text(os.environ["DEVICES"].replace(":PORT/", f":{port}/").replace(':PORT"', f':{port}"'))
    identity(directory)
    (directory / "config.capnp").write_text(CONFIG.replace("PORT", str(port)))
    print(port, flush=True)
    os.chdir(directory)
    binary = os.environ["WORKERD"]
    os.execv(binary, [binary, "serve", "config.capnp"])


if __name__ == "__main__":
    launch(os.environ["WORKERD_TMP"])
