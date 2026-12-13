"""Optional real runtime loopback. Supply WORKERD absolute path to a verified binary."""
import os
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
  modules = [
             (name = "worker.mjs", esModule = embed "worker.mjs")],
  bindings = [(name = "DEVICES", text = embed "devices.json"),
              (name = "DEVICES_DO", durableObjectNamespace = (className = "Device"))],
  durableObjectNamespaces = [(className = "Device", uniqueKey = "test-only", enableSql = true)],
  durableObjectStorage = (inMemory = void)
 ))],
 sockets = [(name = "local", address = "127.0.0.1:PORT", https = (tlsOptions = (
   keypair = (privateKey = embed "tls.key", certificateChain = embed "cert.pem"))), service = "main")]
);
"""


def identity(directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test-only")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=1))
            .not_valid_after(now + datetime.timedelta(minutes=10))
            .add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1"))
            ]), critical=False).sign(key, hashes.SHA256()))
    (directory / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (directory / "tls.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))


def launch(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    directory = Path(directory)
    (directory / "worker.mjs").write_bytes(
        (Path(__file__).resolve().parents[1] / "relay/worker.mjs").read_bytes())
    (directory / "devices.json").write_text(os.environ["DEVICES"])
    identity(directory)
    (directory / "config.capnp").write_text(CONFIG.replace("PORT", str(port)))
    print(port, flush=True)
    os.chdir(directory)
    binary = os.environ["WORKERD"]
    os.execv(binary, [binary, "serve", "config.capnp"])


if __name__ == "__main__":
    launch(os.environ["WORKERD_TMP"])
