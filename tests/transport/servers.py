"""Controlled local endpoints for transport acceptance tests.

Everything binds to 127.0.0.1. Names under the reserved .test domain
(RFC 6761) cannot be resolved by the local resolver, so a request to one
succeeds only if a proxy resolves it. That makes proxy-side DNS observable.
"""

from __future__ import annotations

import select
import socket
import socketserver
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class _OriginHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep test output quiet
        pass

    def _record(self, body: bytes = b"") -> None:
        self.server.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body,
            }
        )

    def _reply(self, status: int, body: bytes = b"", headers: dict | None = None) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self._handle(self.rfile.read(length))

    def do_GET(self):
        self._handle(b"")

    def _handle(self, body: bytes) -> None:
        self._record(body)
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        path = parts.path
        if path == "/ok":
            self._reply(200, f"ok:{self.server.name}".encode())
        elif path == "/redirect":
            time.sleep(float(query.get("sleep", 0)))
            self._reply(int(query.get("code", 302)), headers={"Location": query["to"]})
        elif path == "/loop":
            self._reply(302, headers={"Location": "/loop"})
        elif path == "/slow":
            time.sleep(float(query.get("s", 1)))
            self._reply(200, b"slow")
        elif path == "/big":
            self._reply(200, b"x" * int(query["n"]))
        elif path == "/bigchunked":
            # No Content-Length: the size is unknown until the body arrives.
            n = int(query["n"])
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            chunk = b"x" * 65536
            sent = 0
            try:
                while sent < n:
                    piece = chunk[: min(len(chunk), n - sent)]
                    self.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
                    sent += len(piece)
                self.wfile.write(b"0\r\n\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path == "/stall":
            # Send headers and part of the body, then stop making progress.
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"partial")
            self.wfile.flush()
            time.sleep(float(query.get("s", 5)))
        else:
            self._reply(404, b"not found")


class _QuietHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Clients aborting mid-response (size limits, timeouts) are expected.
        pass


class OriginServer:
    def __init__(self, name: str, tls_context=None) -> None:
        self.httpd = _QuietHTTPServer(("127.0.0.1", 0), _OriginHandler)
        self.scheme = "http"
        if tls_context is not None:
            self.httpd.socket = tls_context.wrap_socket(self.httpd.socket, server_side=True)
            self.scheme = "https"
        self.httpd.daemon_threads = True
        self.httpd.name = name
        self.httpd.requests = []
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    @property
    def requests(self) -> list[dict]:
        return self.httpd.requests

    def url(self, path: str, host: str = "127.0.0.1") -> str:
        return f"{self.scheme}://{host}:{self.port}{path}"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _relay(a: socket.socket, b: socket.socket) -> None:
    sockets = [a, b]
    try:
        while True:
            readable, _, _ = select.select(sockets, [], [], 10)
            if not readable:
                return
            for s in readable:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except OSError:
        return
    finally:
        a.close()
        b.close()


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("short read")
        data += chunk
    return data


class _ThreadingTCPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class Socks5Proxy:
    """Minimal SOCKS5 CONNECT proxy (no auth) that records each request.

    `names` maps hostnames to IPs; only this proxy can resolve them.
    mode="drop": complete the SOCKS handshake, then close without relaying,
    simulating a proxy that fails during a request.
    """

    def __init__(self, names: dict[str, str] | None = None, mode: str = "relay") -> None:
        self.names = names or {}
        self.mode = mode
        self.connections: list[dict] = []
        proxy = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                proxy._handle(self.request)

        self.server = _ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"socks5h://127.0.0.1:{self.port}"

    @property
    def local_dns_url(self) -> str:
        return f"socks5://127.0.0.1:{self.port}"

    def _handle(self, client: socket.socket) -> None:
        try:
            version, nmethods = _recv_exact(client, 2)
            _recv_exact(client, nmethods)
            client.sendall(b"\x05\x00")
            version, cmd, _, atyp = _recv_exact(client, 4)
            if atyp == 1:
                host = socket.inet_ntoa(_recv_exact(client, 4))
                kind = "ipv4"
            elif atyp == 3:
                length = _recv_exact(client, 1)[0]
                host = _recv_exact(client, length).decode()
                kind = "domain"
            elif atyp == 4:
                host = socket.inet_ntop(socket.AF_INET6, _recv_exact(client, 16))
                kind = "ipv6"
            else:
                client.close()
                return
            (port,) = struct.unpack("!H", _recv_exact(client, 2))
            self.connections.append({"kind": kind, "host": host, "port": port})
            target_ip = self.names.get(host, host if kind != "domain" else None)
            reply_tail = b"\x01\x00\x00\x00\x00\x00\x00"
            if target_ip is None:
                client.sendall(b"\x05\x04\x00" + reply_tail)  # host unreachable
                client.close()
                return
            if self.mode == "drop":
                client.sendall(b"\x05\x00\x00" + reply_tail)
                client.close()
                return
            upstream = socket.create_connection((target_ip, port), timeout=5)
            client.sendall(b"\x05\x00\x00" + reply_tail)
            _relay(client, upstream)
        except (OSError, ConnectionError, ValueError):
            client.close()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class HttpProxy:
    """Minimal HTTP forward proxy supporting absolute-URI requests and CONNECT.

    Records the target host as the client sent it (a name, never resolved by
    the client). `names` maps hostnames to IPs.
    """

    def __init__(self, names: dict[str, str] | None = None) -> None:
        self.names = names or {}
        self.connections: list[dict] = []
        proxy = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                proxy._handle(self.request)

        self.server = _ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _handle(self, client: socket.socket) -> None:
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = client.recv(65536)
                if not chunk:
                    client.close()
                    return
                head += chunk
            header_block, rest = head.split(b"\r\n\r\n", 1)
            lines = header_block.split(b"\r\n")
            method, target, version = lines[0].decode().split(" ", 2)
            if method == "CONNECT":
                host, port = target.rsplit(":", 1)
                self.connections.append({"method": method, "host": host, "port": int(port)})
                upstream = socket.create_connection((self.names.get(host, host), int(port)), timeout=5)
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest:
                    upstream.sendall(rest)
                _relay(client, upstream)
                return
            parts = urlsplit(target)
            host, port = parts.hostname, parts.port or 80
            self.connections.append({"method": method, "host": host, "port": port})
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            upstream = socket.create_connection((self.names.get(host, host), port), timeout=5)
            kept = [
                line
                for line in lines[1:]
                if not line.lower().startswith((b"proxy-connection:", b"proxy-authorization:"))
            ]
            request = b"\r\n".join([f"{method} {path} {version}".encode(), *kept]) + b"\r\n\r\n" + rest
            upstream.sendall(request)
            _relay(client, upstream)
        except (OSError, ValueError):
            client.close()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def unused_port() -> int:
    """A local port with nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
