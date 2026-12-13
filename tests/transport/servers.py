"""Controlled local endpoints for transport acceptance tests.

Everything binds to 127.0.0.1. Names under the reserved .test domain
(RFC 6761) cannot be resolved by the local resolver, so a request to one
succeeds only if a proxy resolves it. That makes proxy-side DNS observable.
"""

from __future__ import annotations

import gzip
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
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self._handle(self.rfile.read(length))

    do_PUT = do_POST

    def do_GET(self):
        self._handle(b"")

    do_HEAD = do_GET

    def _handle(self, body: bytes) -> None:
        self._record(body)
        parts = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        path = parts.path
        if path == "/ok":
            self._reply(200, f"ok:{self.server.name}".encode())
        elif path == "/redirect":
            time.sleep(float(query.get("sleep", 0)))
            pad = b"r" * int(query.get("pad", 0))  # a redirect with a body
            self._reply(int(query.get("code", 302)), pad, headers={"Location": query["to"]})
        elif path == "/gzip":
            # Small on the wire, n bytes once decoded.
            self._reply(200, gzip.compress(b"x" * int(query["n"])), headers={"Content-Encoding": "gzip"})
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
    the client). `names` maps hostnames to IPs. mode="close-after-connect":
    answer CONNECT with 200, then close before relaying anything.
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
                if self.mode == "close-after-connect":
                    client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    client.close()
                    return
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


class _RequestReader:
    """Reads sequential HTTP/1.1 requests (Content-Length bodies) from one
    connection. Bytes past a request stay buffered for the next one."""

    def __init__(self, conn: socket.socket) -> None:
        self._conn = conn
        self._buffer = b""

    def _fill(self) -> bool:
        chunk = self._conn.recv(65536)
        self._buffer += chunk
        return bool(chunk)

    def next(self) -> dict | None:
        """The next request as {"method", "path", "body", "complete"}.

        None if the connection ends before a full header block. "complete"
        is False when the connection ended before Content-Length bytes.
        """
        while b"\r\n\r\n" not in self._buffer:
            if not self._fill():
                return None
        head, self._buffer = self._buffer.split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        method, path = lines[0].decode("latin-1").split(" ")[:2]
        length = 0
        for line in lines[1:]:
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value)
        while len(self._buffer) < length and self._fill():
            pass
        body, self._buffer = self._buffer[:length], self._buffer[length:]
        return {"method": method, "path": path, "body": body, "complete": len(body) == length}


def _read_http_request(conn: socket.socket) -> tuple[bytes, bytes] | None:
    """Read one request as (request line, body); None on EOF."""
    request = _RequestReader(conn).next()
    if request is None:
        return None
    return f"{request['method']} {request['path']}".encode(), request["body"]


class FixtureError(Exception):
    """A fixture programming error (for example an unknown action), as
    opposed to an expected network event such as a peer closing."""


def _call_back(name: str, callback, *args):
    """Run a test-supplied callback. Any exception it raises, OSError
    included, becomes a FixtureError chained to the original, so the handler's
    socket-error handling cannot mistake it for a peer disconnect."""
    try:
        return callback(*args)
    except Exception as exc:  # noqa: BLE001 - re-raised as a fixture failure
        raise FixtureError(f"{name} raised {type(exc).__name__}: {exc}") from exc


def _raise_failures(fixture) -> None:
    """Called at the end of close(): make handler failures visible to the
    test runner instead of letting them look like intentional disconnects."""
    with fixture._lock:
        failures, fixture.failures = list(fixture.failures), []
    if failures:
        raise AssertionError(f"{type(fixture).__name__} handler failed: " + "; ".join(failures))


class ScriptedServer:
    """A raw HTTP/1.1 server whose replies are decided per request.

    `respond(request, earlier)` is called for every request read, whichever
    connection it arrives on. It returns bytes to send, or None to close that
    connection without replying. `request` is a dict with "conn" (accept
    order), "seq" (arrival order), "method", "path", "body" and "complete";
    `earlier` lists the requests recorded before it. A request whose body
    ended early is recorded and its connection closed.

    `connections` counts accepted connections, so a test can detect
    unexpected ones. close() stops accepting, shuts every connection down
    and joins every handler thread; read the records after close(). It then
    raises AssertionError if `respond` raised (OSError included) or returned
    something other than bytes or None. Socket errors outside the callback
    are expected network events.
    """

    OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"

    def __init__(self, respond) -> None:
        self.requests: list[dict] = []
        self.connections = 0
        self.leaked_threads = 0
        self.open_connections = 0
        self.failures: list[str] = []
        self._respond = respond
        self._lock = threading.Lock()
        self._conns: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self._sock = socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen()
        self._sock.settimeout(0.1)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except (socket.timeout, OSError):
                continue
            with self._lock:
                index = self.connections
                self.connections += 1
                self._conns.append(conn)
                thread = threading.Thread(target=self._run, args=(conn, index), daemon=True)
                self._threads.append(thread)
            thread.start()

    def _run(self, conn: socket.socket, index: int) -> None:
        conn.settimeout(5)
        reader = _RequestReader(conn)
        with conn:
            try:
                while True:
                    request = reader.next()
                    if request is None:
                        return
                    with self._lock:
                        request.update(conn=index, seq=len(self.requests))
                        earlier = list(self.requests)
                        self.requests.append(request)
                    if not request["complete"]:
                        return
                    reply = _call_back("respond", self._respond, request, earlier)
                    if reply is None:
                        return
                    if not isinstance(reply, bytes):
                        raise FixtureError(f"respond returned {type(reply).__name__}")
                    conn.sendall(reply)
            except FixtureError as exc:  # surfaced by close()
                with self._lock:
                    self.failures.append(f"{type(exc).__name__}: {exc}")
            except OSError:
                return  # expected: socket I/O after the peer closed, or close()
            except Exception as exc:  # noqa: BLE001 - surfaced by close()
                with self._lock:
                    self.failures.append(f"{type(exc).__name__}: {exc}")

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)
        self._sock.close()
        with self._lock:
            conns, threads = list(self._conns), list(self._threads)
        for conn in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for thread in threads:
            thread.join(5)
        self.leaked_threads = sum(thread.is_alive() for thread in [self._thread, *threads])
        self.open_connections = sum(conn.fileno() != -1 for conn in conns)
        _raise_failures(self)


def loopback_tls_context(directory: str, alpn: list[str] | None = None):
    """A server TLS context with a fresh self-signed certificate for 127.0.0.1.

    Returns (context, cert_path); the certificate is its own trust anchor.
    Requires the openssl command-line tool.
    """
    import os
    import ssl
    import subprocess

    cert, key = os.path.join(directory, "cert.pem"), os.path.join(directory, "key.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", key, "-out", cert],
        check=True, capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    if alpn:
        context.set_alpn_protocols(alpn)
    return context, cert


class H2Server:
    """A minimal HTTP/2 server over TLS, for observing retransmission.

    Deliberately narrow, not a general HTTP/2 implementation. It does not
    decode HPACK, validate methods, enforce flow control or reassemble
    CONTINUATION frames. Supported: the client preface, SETTINGS and PING
    acknowledgement, request bodies in DATA frames (with padding), trailing
    HEADERS (they end the stream without resetting the body), and END_STREAM
    on HEADERS or DATA.

    Each completed request is recorded as {"conn", "stream", "protocol",
    "body", "complete"}. `action(record, records_so_far)` decides the reply:
      "ok"            200 with body "ok"
      "refuse"        RST_STREAM REFUSED_STREAM (RFC 9113 §8.7), stay open
      "refuse-close"  the same, then close the connection
      "goaway-below"  GOAWAY NO_ERROR whose last-stream-id is the highest
                      stream this connection answered with 200 (0 if none),
                      so below this stream: RFC 9113 §6.8 says this stream
                      was not processed. Then close.
      "goaway-equal"  GOAWAY NO_ERROR with last-stream-id equal to this
                      stream (it may have been processed), then close
      "close"         close the connection without any frame
    `records_so_far` includes the current record. Any other action is a
    fixture error. The last-stream-id model assumes the fixture processes
    streams one at a time in order, which holds for the sequential tests
    here; it is not a model of multiplexed processing.

    If ALPN selects http/1.1, the connection is served as HTTP/1.1 with
    "stream": None: "ok" -> 200; any other valid action (or an incomplete
    body) -> close without replying.

    close() shuts down every accepted socket, including those still in the
    TLS handshake, joins every handler thread, and reports leaked_threads and
    open_connections. It then raises AssertionError if any handler failed
    for a reason other than an expected network event. Any exception raised
    by `action` (OSError included) counts as a failure, not a network event.
    """

    ACTIONS = frozenset({"ok", "refuse", "refuse-close", "goaway-below", "goaway-equal", "close"})

    PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
    REFUSED_STREAM = 7
    NO_ERROR = 0

    def __init__(self, context, action) -> None:
        self.streams: list[dict] = []
        self.protocols: list[str | None] = []
        self.goaways: list[tuple[int, int]] = []  # (conn, last-stream-id) sent
        self.leaked_threads = 0
        self.open_connections = 0
        self.failures: list[str] = []
        self._context = context
        self._action = action
        self._lock = threading.Lock()
        self._sock = socket.socket()
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen()
        self._sock.settimeout(0.1)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._conns: list = []
        self._accept = threading.Thread(target=self._serve, daemon=True)
        self._accept.start()

    def url(self, path: str) -> str:
        return f"https://127.0.0.1:{self.port}{path}"

    def _serve(self) -> None:
        index = 0
        while not self._stop.is_set():
            try:
                raw, _ = self._sock.accept()
            except (socket.timeout, OSError):
                continue
            raw.settimeout(5)
            # Wrap without handshaking so the socket is registered (and can be
            # shut down by close()) before the handshake starts.
            try:
                conn = self._context.wrap_socket(raw, server_side=True, do_handshake_on_connect=False)
            except (OSError, ValueError):
                raw.close()
                continue
            with self._lock:
                self._conns.append(conn)
                thread = threading.Thread(target=self._run, args=(conn, index), daemon=True)
                self._threads.append(thread)
            thread.start()
            index += 1

    def _record(self, conn: int, stream: int | None, protocol: str, body: bytes,
                complete: bool = True) -> tuple[dict, list[dict]]:
        with self._lock:
            record = {"conn": conn, "stream": stream, "protocol": protocol,
                      "body": body, "complete": complete}
            self.streams.append(record)
            return record, list(self.streams)

    def _decide(self, record: dict, done: list[dict]) -> str:
        action = _call_back("action", self._action, record, done)
        if type(action) is not str or action not in self.ACTIONS:
            raise FixtureError(f"unknown action {action!r}")
        return action

    def _run(self, conn, index: int) -> None:
        try:
            conn.do_handshake()
            protocol = conn.selected_alpn_protocol()
            with self._lock:
                self.protocols.append(protocol)
            if protocol == "h2":
                self._serve_h2(conn, index)
            else:
                self._serve_h1(conn, index)
        except FixtureError as exc:  # surfaced by close()
            with self._lock:
                self.failures.append(f"{type(exc).__name__}: {exc}")
        except OSError:
            pass  # expected: socket or TLS I/O after the peer closed, or close()
        except Exception as exc:  # noqa: BLE001 - surfaced by close()
            with self._lock:
                self.failures.append(f"{type(exc).__name__}: {exc}")
        finally:
            conn.close()

    def _serve_h1(self, conn, index: int) -> None:
        reader = _RequestReader(conn)
        while True:
            request = reader.next()
            if request is None:
                return
            record, done = self._record(index, None, "http/1.1", request["body"], request["complete"])
            if not request["complete"] or self._decide(record, done) != "ok":
                return
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")

    @staticmethod
    def _frame(kind: int, flags: int, stream: int, payload: bytes = b"") -> bytes:
        return struct.pack("!I", len(payload))[1:] + bytes([kind, flags]) + struct.pack("!I", stream) + payload

    def _goaway(self, last_stream: int) -> bytes:
        return self._frame(7, 0, 0, struct.pack("!II", last_stream, self.NO_ERROR))

    def _serve_h2(self, conn, index: int) -> None:
        if _recv_exact(conn, len(self.PREFACE)) != self.PREFACE:
            return
        conn.sendall(self._frame(4, 0, 0))  # our (empty) SETTINGS
        bodies: dict[int, bytearray] = {}  # open streams
        answered = 0  # highest stream answered with 200 on this connection
        while True:
            header = _recv_exact(conn, 9)
            length = int.from_bytes(header[:3], "big")
            kind, flags = header[3], header[4]
            stream = int.from_bytes(header[5:9], "big") & 0x7FFFFFFF
            payload = _recv_exact(conn, length) if length else b""
            if kind == 4 and not flags & 0x1:  # SETTINGS -> ACK
                conn.sendall(self._frame(4, 0x1, 0))
            elif kind == 6 and not flags & 0x1:  # PING -> ACK
                conn.sendall(self._frame(6, 0x1, 0, payload))
            elif kind == 7:  # GOAWAY from the client
                return
            elif kind == 1 and stream not in bodies:  # HEADERS opens a stream
                bodies[stream] = bytearray()
            # HEADERS on an open stream are trailers: keep the body.
            elif kind == 0 and stream in bodies:  # DATA
                pad = payload[0] if flags & 0x8 else 0
                data = payload[1 : len(payload) - pad] if flags & 0x8 else payload
                bodies[stream].extend(data)
            if kind in (0, 1) and flags & 0x1 and stream in bodies:  # END_STREAM
                record, done = self._record(index, stream, "h2", bytes(bodies.pop(stream)))
                action = self._decide(record, done)
                if action == "ok":
                    conn.sendall(
                        self._frame(1, 0x4, stream, b"\x88")  # :status 200 (HPACK static 8)
                        + self._frame(0, 0x1, stream, b"ok")
                    )
                    answered = max(answered, stream)
                elif action in ("refuse", "refuse-close"):
                    conn.sendall(self._frame(3, 0, stream, struct.pack("!I", self.REFUSED_STREAM)))
                    if action == "refuse-close":
                        return
                elif action in ("goaway-below", "goaway-equal"):
                    last = answered if action == "goaway-below" else stream
                    with self._lock:
                        self.goaways.append((index, last))
                    conn.sendall(self._goaway(last))
                    return
                else:  # "close"
                    return

    def close(self) -> None:
        self._stop.set()
        self._accept.join(2)
        self._sock.close()
        with self._lock:
            conns, threads = list(self._conns), list(self._threads)
        for conn in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for thread in threads:
            thread.join(5)
        self.leaked_threads = sum(thread.is_alive() for thread in [self._accept, *threads])
        self.open_connections = sum(conn.fileno() != -1 for conn in conns)
        _raise_failures(self)


def unused_port() -> int:
    """A local port with nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
