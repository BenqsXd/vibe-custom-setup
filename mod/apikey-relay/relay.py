"""Local Mistral API-key relay for Vibe Desktop.

The Desktop host authorizes every model call with the signed-in Vibe identity
token, so a model whose provider points here gets that token swapped for a
Mistral API key before the request reaches api.mistral.ai. Billing for such
calls goes to the API key's plan, not to Included Vibe usage.

Never prints the key. Stdlib only.

    python relay.py                 # 127.0.0.1:8788 -> https://api.mistral.ai
    python relay.py --port 9000
    python relay.py --upstream http://127.0.0.1:8799 --api-key test  # self-test

Key resolution, first that applies: --api-key, the MISTRAL_API_KEY line of the
dotenv file (default ~/.vibe/.env), then the MISTRAL_API_KEY environment
variable. The dotenv file wins so a stale exported shell variable cannot
silently override the configured key.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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
MAX_REQUEST_BYTES = 64 * 1024 * 1024
HEALTH_PATH = "/__relay/health"


def dotenv_value(path: Path, name: str) -> str | None:
    """Read one key from a dotenv file without touching anything else."""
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


def resolve_api_key(explicit: str | None, env_file: Path) -> tuple[str | None, str]:
    """Return the key and where it came from, never the key itself."""
    if explicit:
        return explicit.strip() or None, "--api-key"
    from_file = dotenv_value(env_file, "MISTRAL_API_KEY")
    if from_file:
        return from_file, f"dotenv {env_file}"
    from_env = os.environ.get("MISTRAL_API_KEY", "").strip()
    if from_env:
        return from_env, "environment variable"
    return None, "none"


def fingerprint(key: str | None) -> str:
    """Short non-reversible tag, so a wrong key is visible without printing it."""
    if not key:
        return "none"
    return hashlib.sha256(key.encode()).hexdigest()[:8]


class Upstream:
    def __init__(self, url: str, timeout: float) -> None:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise SystemExit(f"relay: unsupported upstream url: {url}")
        self.scheme = parts.scheme
        self.host = parts.hostname
        self.port = parts.port or (443 if parts.scheme == "https" else 80)
        self.prefix = parts.path.rstrip("/")
        self.timeout = timeout


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream: Upstream
    api_key: str

    def log_message(self, fmt: str, *args: object) -> None:  # silence per-request noise
        return

    def _reply_health(self) -> None:
        body = b'{"relay":"ok","key":"present"}\n'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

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
                    raise ValueError("malformed chunked request body") from None
                if size == 0:
                    while True:  # discard trailers
                        trailer = self.rfile.readline(65536)
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    break
                total += size
                if total > MAX_REQUEST_BYTES:
                    raise ValueError("request body too large")
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
            return b"".join(chunks)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return b""
        if length > MAX_REQUEST_BYTES:
            raise ValueError("request body too large")
        return self.rfile.read(length)

    def _forward(self, method: str) -> None:
        path = self.path
        if path == HEALTH_PATH:
            self._reply_health()
            return
        try:
            body = self._read_body()
        except ValueError as error:
            self.send_error(400, str(error))
            return

        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_BY_HOP
            and name.lower() not in {"authorization", "host", "content-length"}
        }
        headers["Authorization"] = f"Bearer {self.api_key}"
        if body:
            headers["Content-Length"] = str(len(body))

        target = f"{self.upstream.prefix}{path}" or "/"
        connection_cls = (
            http.client.HTTPSConnection
            if self.upstream.scheme == "https"
            else http.client.HTTPConnection
        )
        connection = connection_cls(
            self.upstream.host, self.upstream.port, timeout=self.upstream.timeout
        )
        try:
            connection.request(method, target, body=body or None, headers=headers)
            response = connection.getresponse()
            self.send_response(response.status, response.reason)
            for name, value in response.getheaders():
                if name.lower() in HOP_BY_HOP or name.lower() == "content-length":
                    continue
                self.send_header(name, value)
            if response.status in (401, 403):
                print(
                    f"relay: upstream {response.status}; key {self.key_tag} rejected",
                    flush=True,
                )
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
        except Exception as error:  # upstream refused or timed out
            if not self.wfile.closed:
                try:
                    self.send_error(502, f"relay: upstream error: {type(error).__name__}")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vibe API-key relay")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--upstream", default="https://api.mistral.ai")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--env-file", default=str(Path.home() / ".vibe" / ".env"))
    parser.add_argument("--timeout", type=float, default=900.0)
    args = parser.parse_args(argv)

    key, source = resolve_api_key(args.api_key, Path(args.env_file).expanduser())
    if not key:
        print(
            "relay: no Mistral API key found. Add MISTRAL_API_KEY=... to "
            f"{args.env_file} (or set the environment variable).",
            file=sys.stderr,
        )
        return 2

    Handler.upstream = Upstream(args.upstream, args.timeout)
    Handler.api_key = key
    Handler.key_tag = fingerprint(key)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(
        f"relay: http://{args.host}:{args.port} -> {args.upstream} "
        f"(key {fingerprint(key)} from {source})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
