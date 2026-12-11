"""A local fixture completes a normal HTTPS request over an HTTP CONNECT tunnel."""

from datetime import datetime, timedelta, timezone
import socketserver
import ssl
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import httpx
import pytest

from deeptutor.utils import pinned_http


@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [True, False])
async def test_verified_tls_over_connect_uses_origin_hostname(tmp_path, monkeypatch, async_client):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_path = tmp_path / "fixture-ca.pem"
    key_path = tmp_path / "fixture-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    names = []
    context.set_servername_callback(lambda stream, name, ctx: names.append(name))
    transcript = []

    class Endpoint(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(5)
            transcript.append(self.rfile.readline().decode().strip())
            while self.rfile.readline() not in (b"\r\n", b""):
                pass
            self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            with (
                context.wrap_socket(self.request, server_side=True) as wire,
                wire.makefile("rb") as reader,
            ):
                transcript.append(reader.readline().decode().strip())
                headers = []
                while (line := reader.readline()) not in (b"\r\n", b""):
                    headers.append(line.decode().strip())
                transcript.extend(line for line in headers if line.lower().startswith("host:"))
                wire.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")

    monkeypatch.setenv("SSL_CERT_FILE", str(cert_path))
    with socketserver.TCPServer(("127.0.0.1", 0), Endpoint) as server:
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        url = "https://localhost:8443/lesson"

        def route(_):
            return {"proxy": f"http://127.0.0.1:{server.server_address[1]}"}

        # One controlled answer for the destination; the local proxy uses its own socket.
        monkeypatch.setattr(pinned_http, "resolve_addresses", lambda *_: ("127.0.0.1",))
        if async_client:
            async with pinned_http.pinned_async_client(
                private_origin=url, route=route, timeout=5
            ) as client:
                response = await client.get(url)
        else:
            wire = pinned_http.PinnedTransport(private_origin=url, route=route)
            with httpx.Client(transport=wire, trust_env=False, timeout=5) as client:
                response = client.get(url)
        thread.join(timeout=5)
    assert response.text == "ok"
    assert names == ["localhost"]
    assert transcript == [
        "CONNECT 127.0.0.1:8443 HTTP/1.1",
        "GET /lesson HTTP/1.1",
        "Host: localhost:8443",
    ]
