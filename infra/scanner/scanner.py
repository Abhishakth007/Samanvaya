"""Single-request Cloud Run worker. Cloud Run IAM authenticates the API caller."""

import hashlib
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

MAX_BYTES = 5 * 1024 * 1024
MAX_AGE = timedelta(days=7)
SOCKET = "/run/scanner/clamd.sock"


def exchange(payload: bytes | None = None) -> bytes:
    """One command per Unix connection. Read the entire reply including EOF."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2 if payload is None else 25)
        sock.connect(SOCKET)
        if payload is None:
            sock.sendall(b"zVERSION\0")
        else:
            sock.sendall(b"zINSTREAM\0" + struct.pack("!I", len(payload)))
            sock.sendall(payload)
            sock.sendall(b"\0" * 4)
        with sock.makefile("rb") as stream:
            reply = stream.read(1025)
    if len(reply) > 1024 or not reply.endswith(b"\0") or reply.count(b"\0") != 1:
        raise ValueError("Invalid clamd frame")
    return reply[:-1]


def check_database() -> datetime:
    # VERSION reports the timestamp of the loaded signatures in clamd's TZ (UTC).
    match = re.fullmatch(rb"ClamAV [^/\0]+/[1-9][0-9]*/(.+)", exchange())
    if not match:
        raise ValueError("No database version")
    stamp = datetime.strptime(match[1].decode("ascii"), "%a %b %d %H:%M:%S %Y")
    stamp = stamp.replace(tzinfo=timezone.utc)
    if not timedelta(0) <= datetime.now(timezone.utc) - stamp < MAX_AGE:
        raise ValueError("Unusable signature date")
    return stamp


def scan(payload: bytes) -> dict[str, str]:
    stamp = check_database()
    reply = exchange(payload)
    if reply == b"stream: OK":
        status = "clean"
    elif reply.startswith((b"stream: Heuristics.Limits.", b"stream: Heuristics.Encrypted.")):
        raise ValueError("Incomplete scan")
    elif re.fullmatch(rb"stream: [!-~]+ FOUND", reply):
        status = "infected"
    else:
        raise ValueError("No definitive result")
    if datetime.now(timezone.utc) >= stamp + MAX_AGE:
        raise ValueError("Database expired during scan")
    return {"status": status, "sha256": hashlib.sha256(payload).hexdigest()}


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        # No request paths, client metadata or file contents in application logs.
        pass

    def respond(self, code, result=None):
        body = json.dumps(result or {"error": "request rejected"}).encode()
        self.send_response_only(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/health":
            return self.respond(404)
        try:
            check_database()
        except (OSError, ValueError):
            return self.respond(503)
        self.respond(200, {"status": "ready"})

    def do_POST(self):
        if self.path != "/scan":
            return self.respond(404)
        if "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers:
            return self.respond(400)
        lengths = self.headers.get_all("Content-Length", [])
        if not lengths:
            return self.respond(411)
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            return self.respond(400)
        size = int(lengths[0])
        if not size:
            return self.respond(400)
        if size > MAX_BYTES:
            return self.respond(413)
        try:
            payload = self.rfile.read(size)
        except OSError:
            return self.respond(408)
        if len(payload) != size:
            return self.respond(400)
        try:
            result = scan(payload)
        except (OSError, ValueError):
            return self.respond(503)
        self.respond(200, result)


def main():
    os.umask(0o077)
    daemon = subprocess.Popen(["clamd", "--config-file=/app/clamd.conf"])
    try:
        # Don't open the HTTP port until clamd has loaded the database.
        deadline = time.monotonic() + 210
        while daemon.poll() is None and time.monotonic() < deadline:
            try:
                stamp = check_database()
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise SystemExit("ClamAV startup failed")
        print(f"Loaded signatures dated {stamp.isoformat()}", flush=True)
        if sys.argv[1:] == ["--check"]:
            if scan(b"Scanner build check\n")["status"] != "clean":
                raise SystemExit("ClamAV self-test failed")
            return
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.timeout = 1
            while daemon.poll() is None:
                server.handle_request()
            raise SystemExit("ClamAV stopped")
    finally:
        if daemon.poll() is None:
            daemon.terminate()
            try:
                daemon.wait(timeout=5)
            except subprocess.TimeoutExpired:
                daemon.kill()
                daemon.wait()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    main()
