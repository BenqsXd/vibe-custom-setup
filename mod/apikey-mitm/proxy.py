"""TLS interceptor for api.mistral.ai: per-request API-key billing.

Desktop authorizes model calls with the signed-in Vibe identity token and will
not lend that token to another origin. So the origin stays real
(`https://api.mistral.ai`) and this proxy swaps the credential per request:

  * request carries `x-vibe-billing: apikey` -> Authorization replaced with the
    Mistral API key from ~/.vibe/.env, marker stripped, billed to the key;
  * anything else -> passed through untouched, so sign-in, catalogs, connectors
    and included-usage calls are unaffected.

Needs a hosts entry `127.0.0.1 api.mistral.ai` and this proxy's CA in the
machine trust store. Upstream is reached through a public resolver over UDP,
because system DNS now points back here. Never prints key material.

Each connection's TLS handshake runs on its own worker thread with a deadline,
so a client that connects and never speaks is dropped (and written to proxy.log)
instead of stalling every other client.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import http.client
import json
import logging
import os
import random
import socket
import ssl
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

HOST_NAME = "api.mistral.ai"
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}
MARKER_HEADER = "x-vibe-billing"
DEFAULT_ROUTES = {
    "api-deepseek": "deepseek-v4-1-flash-1017",
    "api-large": "mistral-large-latest",
    "api-medium": "mistral-medium-latest",
}
MAX_REQUEST_BYTES = 64 * 1024 * 1024
IP_TTL_S = 600.0
DNS_SERVERS = ("1.1.1.1", "8.8.8.8")
HANDSHAKE_TIMEOUT_S = 15.0
CLIENT_TIMEOUT_S = 300.0
LOG_PATH = Path(__file__).resolve().parent / "proxy.log"
LOG = logging.getLogger("apikey-mitm")
_LOG_LOCK = threading.Lock()


def dotenv_value(path: Path, name: str) -> str | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() != name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value or None
    return None


def fingerprint(key: str | None) -> str:
    if not key:
        return "none"
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def note(message: str) -> None:
    """Record an abnormal event in proxy.log, next to this file. No key material."""
    try:
        with _LOG_LOCK:
            if not LOG.handlers:
                handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
                handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
                LOG.addHandler(handler)
                LOG.setLevel(logging.INFO)
                LOG.propagate = False
        LOG.info(message)
    except OSError:
        pass


class _TcpRow(ctypes.Structure):
    """MIB_TCPROW_OWNER_PID: one line of the system TCP table."""

    _fields_ = [(name, ctypes.c_uint32) for name in
                ("state", "local_addr", "local_port", "remote_addr", "remote_port", "pid")]


def _tcp_table() -> ctypes.Array:
    """The system's TCP connections with owning PIDs (GetExtendedTcpTable)."""
    from ctypes import wintypes

    get_table = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    get_table.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                          wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    get_table.restype = wintypes.DWORD
    size = wintypes.DWORD()
    for _ in range(4):
        table = ctypes.create_string_buffer(size.value or 1)
        code = get_table(table, ctypes.byref(size), False, socket.AF_INET, 5, 0)
        if code == 0:
            return table
        if code != 122:  # ERROR_INSUFFICIENT_BUFFER
            break
    raise OSError(f"GetExtendedTcpTable failed: {code}")


def _process_name(pid: int) -> str:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return f"pid {pid}"
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return f"pid {pid} {Path(path.value).name}"
        return f"pid {pid}"
    finally:
        kernel32.CloseHandle(handle)


def peer_process(port: int, server_port: int) -> str:
    """PID and image name of the local process on the client end of a loopback
    connection to this proxy, so a client that never speaks can be identified."""
    if sys.platform != "win32":
        return "unknown process"
    try:
        table = _tcp_table()
        loopback = int.from_bytes(socket.inet_aton("127.0.0.1"), "little")
        rows = ctypes.cast(ctypes.addressof(table) + ctypes.sizeof(ctypes.c_uint32), ctypes.POINTER(_TcpRow))
        for index in range(ctypes.c_uint32.from_buffer(table).value):
            row = rows[index]
            if (row.local_addr == loopback and row.remote_addr == loopback
                    and socket.ntohs(row.local_port & 0xFFFF) == port
                    and socket.ntohs(row.remote_port & 0xFFFF) == server_port):
                return _process_name(row.pid)
    except Exception:
        return "unknown process"
    return "no process found"


class KeySource:
    """Re-reads the dotenv file so a rotated key applies without a restart."""

    def __init__(self, explicit: str | None, env_file: Path) -> None:
        self._explicit = explicit
        self._env_file = env_file
        self._cached: str | None = None
        self._mtime = -1.0
        self._lock = threading.Lock()

    def key(self) -> str | None:
        with self._lock:
            if self._explicit:
                return self._explicit
            try:
                mtime = self._env_file.stat().st_mtime
            except OSError:
                mtime = -1.0
            if mtime != self._mtime:
                self._cached = dotenv_value(self._env_file, "MISTRAL_API_KEY")
                if self._cached is None:
                    self._cached = os.environ.get("MISTRAL_API_KEY", "").strip() or None
                self._mtime = mtime
            return self._cached



def query_a(name: str, server: str, timeout: float = 5.0) -> str:
    """One A lookup over UDP, no external dependencies."""
    query_id = random.randrange(0, 0xFFFF)
    question = b"".join(
        bytes([len(part)]) + part.encode("ascii") for part in name.split(".")
    ) + bytes([0])
    packet = struct.pack(">HHHHHH", query_id, 0x0100, 1, 0, 0, 0) + question + struct.pack(
        ">HH", 1, 1
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(packet, (server, 53))
        data, _ = sock.recvfrom(4096)
    if len(data) < 12 or struct.unpack(">H", data[0:2])[0] != query_id:
        raise RuntimeError("bad DNS reply")
    answer_count = struct.unpack(">H", data[6:8])[0]
    offset = 12
    while offset < len(data) and data[offset] != 0:
        offset += data[offset] + 1
    offset += 5
    for _ in range(answer_count):
        while True:
            length = data[offset]
            if length == 0:
                offset += 1
                break
            if length & 0xC0 == 0xC0:
                offset += 2
                break
            offset += length + 1
        record_type, _klass, _ttl, rdlength = struct.unpack(
            ">HHIH", data[offset : offset + 10]
        )
        offset += 10
        if record_type == 1 and rdlength == 4:
            return ".".join(str(byte) for byte in data[offset : offset + 4])
        offset += rdlength
    raise RuntimeError("no A record in reply")


class Resolver:
    """Cached real address, looked up out of band from the hosts override."""

    def __init__(self, servers: tuple[str, ...] = DNS_SERVERS) -> None:
        self._servers = servers
        self._ip: str | None = None
        self._at = 0.0
        self._lock = threading.Lock()

    def address(self) -> str:
        with self._lock:
            if self._ip and time.monotonic() - self._at < IP_TTL_S:
                return self._ip
        last: Exception | None = None
        for server in self._servers:
            try:
                ip = query_a(HOST_NAME, server)
            except Exception as error:
                last = error
                continue
            with self._lock:
                self._ip = ip
                self._at = time.monotonic()
            return ip
        raise RuntimeError(f"no resolver answered ({type(last).__name__})")


class UpstreamConnection(http.client.HTTPSConnection):
    """HTTPS to the real address while verifying the real host name."""

    def __init__(self, address: str, *, context: ssl.SSLContext, timeout: float) -> None:
        super().__init__(HOST_NAME, 443, context=context, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=HOST_NAME)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    routes: dict[str, str] = dict(DEFAULT_ROUTES)
    key_source: KeySource
    resolver: Resolver
    client_context: ssl.SSLContext
    timeout_s: float = 900.0
    timeout = CLIENT_TIMEOUT_S

    def log_message(self, fmt: str, *args: object) -> None:
        return

    def setup(self) -> None:
        super().setup()
        self.tls_ready = False
        # On the accept thread this handshake blocked every other client until
        # this one spoke or went away. Here it only occupies this worker.
        self.connection.settimeout(HANDSHAKE_TIMEOUT_S)
        try:
            self.connection.do_handshake()
        except TimeoutError as error:
            # A client that connected and then went silent: the stall that used to
            # freeze every other client. Name it so its source can be found.
            peer = self.client_address[1]
            note(f"dropped client port {peer} that never completed TLS "
                 f"({peer_process(peer, self.server.server_address[1])}): {error!r}")
            self.close_connection = True
        except OSError:
            # Client gave up or spoke something other than TLS: drop it quietly.
            self.close_connection = True
        else:
            self.connection.settimeout(self.timeout)
            self.tls_ready = True

    def handle(self) -> None:
        if self.tls_ready:
            super().handle()

    def _read_body(self) -> bytes:
        encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in encoding:
            chunks: list[bytes] = []
            total = 0
            while True:
                size_line = self.rfile.readline(65536).split(b";", 1)[0].strip()
                try:
                    size = int(size_line, 16)
                except ValueError:
                    raise ValueError("malformed chunked body") from None
                if size == 0:
                    while True:
                        trailer = self.rfile.readline(65536)
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    break
                total += size
                if total > MAX_REQUEST_BYTES:
                    raise ValueError("body too large")
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
            return b"".join(chunks)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        if length > MAX_REQUEST_BYTES:
            raise ValueError("body too large")
        return self.rfile.read(length)

    def _forward(self, method: str) -> None:
        if self.path.startswith("/__proxy/"):
            body = b'{"proxy":"ok"}\n'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True
            return

        try:
            body = self._read_body()
        except ValueError as error:
            self.send_error(400, str(error))
            return

        marked = (self.headers.get(MARKER_HEADER) or "").strip().lower() == "apikey"
        if body and (self.headers.get("Content-Type") or "").startswith("application/json"):
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
            if isinstance(payload, dict) and payload.get("model") in self.routes:
                payload["model"] = self.routes[payload["model"]]
                body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
                marked = True
        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_BY_HOP
            and name.lower() not in {"host", "content-length", MARKER_HEADER}
        }
        swapped = False
        if marked:
            key = self.key_source.key()
            if not key:
                self.send_error(502, "proxy: no Mistral API key configured")
                return
            headers["Authorization"] = f"Bearer {key}"
            swapped = True
        if body:
            headers["Content-Length"] = str(len(body))

        try:
            address = self.resolver.address()
        except Exception as error:
            note(f"cannot resolve upstream: {error!r}")
            self.send_error(502, f"proxy: cannot resolve upstream: {type(error).__name__}")
            return

        connection = UpstreamConnection(
            address, context=self.client_context, timeout=self.timeout_s
        )
        try:
            connection.request(method, self.path, body=body or None, headers=headers)
            response = connection.getresponse()
            if swapped and response.status in (401, 403):
                print("proxy: upstream rejected the API key", flush=True)
            if marked or response.status >= 400:
                print(
                    f"proxy: {method} {self.path} swapped={int(swapped)} status={response.status}",
                    flush=True,
                )
            self.send_response(response.status, response.reason)
            for name, value in response.getheaders():
                if name.lower() in HOP_BY_HOP or name.lower() == "content-length":
                    continue
                self.send_header(name, value)
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = response.read1(65536)
                if not chunk:
                    break
                self.wfile.write(b"%x\r\n" % len(chunk))
                self.wfile.write(chunk)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:
            note(f"upstream error on {method} {self.path}: {error!r}")
            if not self.wfile.closed:
                try:
                    self.send_error(502, f"proxy: upstream error: {type(error).__name__}")
                except Exception:
                    pass
        finally:
            connection.close()
            self.close_connection = True

    def do_GET(self) -> None:
        self._forward("GET")

    def do_POST(self) -> None:
        self._forward("POST")

    def do_PUT(self) -> None:
        self._forward("PUT")

    def do_PATCH(self) -> None:
        self._forward("PATCH")

    def do_DELETE(self) -> None:
        self._forward("DELETE")


class ProxyServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def build_server(args: argparse.Namespace) -> ThreadingHTTPServer:
    here = Path(__file__).resolve().parent
    certs = Path(args.certs).expanduser() if args.certs else here / "certs"
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certs / "chain.pem", certs / "leaf.key")

    Handler.key_source = KeySource(args.api_key, Path(args.env_file).expanduser())
    Handler.resolver = Resolver()
    Handler.client_context = ssl.create_default_context()
    Handler.timeout_s = args.timeout

    server = ProxyServer((args.host, args.port), Handler)
    # Handshakes are done by Handler.setup on the worker thread, never on the
    # thread that accepts connections.
    server.socket = server_context.wrap_socket(server.socket, server_side=True,
                                               do_handshake_on_connect=False)
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="api.mistral.ai API-key interceptor")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=443)
    parser.add_argument("--certs", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--env-file", default=str(Path.home() / ".vibe" / ".env"))
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument(
        "--route",
        action="append",
        default=[],
        metavar="ALIAS=MODEL",
        help="model name Vibe sends -> real API model id (repeatable)",
    )
    args = parser.parse_args(argv)

    routes = dict(DEFAULT_ROUTES)
    for item in args.route:
        alias, _, target = item.partition("=")
        if not alias or not target:
            parser.error(f"--route expects ALIAS=MODEL, got {item!r}")
        routes[alias.strip()] = target.strip()
    Handler.routes = routes

    source = KeySource(args.api_key, Path(args.env_file).expanduser())
    key = source.key()
    if not key:
        print(
            "proxy: no Mistral API key found; add MISTRAL_API_KEY=... to "
            f"{args.env_file}",
            file=sys.stderr,
        )
        return 2

    server = build_server(args)
    print(
        f"proxy: https://{args.host}:{args.port} -> https://{HOST_NAME} "
        f"(marked requests billed to key {fingerprint(key)})",
        flush=True,
    )
    note(f"listening on https://{args.host}:{args.port} -> https://{HOST_NAME}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
