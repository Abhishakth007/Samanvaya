import hashlib
import io
import json
import socket
import struct
import threading
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path

import pytest
import yaml

import scanner


def version(offset=timedelta(hours=1)):
    stamp = datetime.now(timezone.utc) - offset
    return f"ClamAV 1.5.5/28200/{stamp.ctime()}".encode()


def request(path="/scan", body=b"sample", headers=(), *, automatic_length=True, truncate=False):
    with scanner.HTTPServer(("127.0.0.1", 0), scanner.Handler) as server:
        server.timeout = 3
        thread = threading.Thread(target=server.handle_request)
        thread.start()
        conn = HTTPConnection(*server.server_address, timeout=3)
        try:
            conn.putrequest("GET" if body is None else "POST", path)
            if automatic_length and body is not None:
                conn.putheader("Content-Length", str(len(body)))
            for name, value in headers:
                conn.putheader(name, value)
            conn.endheaders(body)
            if truncate:
                conn.sock.shutdown(socket.SHUT_WR)
            response = conn.getresponse()
            assert response.getheader("Cache-Control") == "no-store"
            return response.status, json.loads(response.read())
        finally:
            conn.close()
            thread.join(3)


@pytest.mark.parametrize("payload,reply,status", [
    (b"\0\xff\n" * 10, b"stream: Synthetic.Test FOUND", "infected"),
    (b"a" * scanner.MAX_BYTES, b"stream: OK", "clean"),
])
def test_verdict_binds_exact_bytes(monkeypatch, payload, reply, status):
    calls = []

    def fake(data=None):
        calls.append(data)
        return version() if data is None else reply

    monkeypatch.setattr(scanner, "exchange", fake)
    assert request(body=payload) == (200, {
        "status": status, "sha256": hashlib.sha256(payload).hexdigest(),
    })
    assert calls == [None, payload]


@pytest.mark.parametrize("headers,code", [
    ([], 411),
    ([("Content-Length", "0")], 400),
    ([("Content-Length", "-1")], 400),
    ([("Content-Length", "1")] * 2, 400),
    ([("Content-Length", str(scanner.MAX_BYTES + 1))], 413),
    ([("Content-Length", "1"), ("Transfer-Encoding", "chunked")], 400),
    ([("Content-Length", "1"), ("Content-Encoding", "gzip")], 400),
])
def test_invalid_body_never_scanned(monkeypatch, headers, code):
    monkeypatch.setattr(scanner, "exchange", lambda *_: pytest.fail("unexpected scan"))
    assert request(body=b"", headers=headers, automatic_length=False)[0] == code


def test_truncated_body_never_scanned(monkeypatch):
    monkeypatch.setattr(scanner, "exchange", lambda *_: pytest.fail("unexpected scan"))
    assert request(body=b"x", headers=[("Content-Length", "2")],
                   automatic_length=False, truncate=True)[0] == 400


@pytest.mark.parametrize("reply", [
    b"", b"OK", b"stream: OK extra", b"stream: failed ERROR",
    b"stream: Heuristics.Limits.Exceeded.MaxScanSize FOUND",
    b"stream: Heuristics.Encrypted.PDF FOUND",
])
def test_indeterminate_results_fail_closed(monkeypatch, reply):
    monkeypatch.setattr(scanner, "exchange", lambda data=None: version() if data is None else reply)
    code, result = request()
    assert code == 503 and set(result) == {"error"}


@pytest.mark.parametrize("db", [
    version(timedelta(days=7)), version(timedelta(hours=-1)),
    b"ClamAV 1.5.5", b"ClamAV 1.5.5/42/unknown", b"PONG",
])
def test_unusable_database_blocks_both_routes(monkeypatch, db):
    monkeypatch.setattr(scanner, "exchange", lambda: db)
    assert request("/health", None)[0] == 503
    assert request()[0] == 503


def test_health_rechecks_engine_and_limits_routes(monkeypatch):
    monkeypatch.setattr(scanner, "exchange", version)
    assert request("/health", None)[0] == 200
    assert request("/scan", None)[0] == 404
    assert request("/health")[0] == 404

    def timeout(*args):
        raise TimeoutError

    monkeypatch.setattr(scanner, "exchange", timeout)
    assert request("/health", None)[0] == 503
    assert request()[0] == 503


def test_wire_protocol(monkeypatch):
    # Windows Python lacks AF_UNIX. Simulate only the socket transport.
    from unittest.mock import MagicMock

    sock = MagicMock()
    sock.__enter__.return_value = sock
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *_: sock)
    sock.makefile.return_value = io.BytesIO(b"stream: OK\0")
    payload = b"binary\0data"
    assert scanner.exchange(payload) == b"stream: OK"
    sock.connect.assert_called_once_with("/run/scanner/clamd.sock")
    sent = b"".join(call.args[0] for call in sock.sendall.call_args_list)
    assert sent == b"zINSTREAM\0" + struct.pack("!I", len(payload)) + payload + bytes(4)
    for reply in (b"stream: OK", b"stream: OK\0extra\0", b"a" * 1024 + b"\0"):
        sock.makefile.return_value = io.BytesIO(reply)
        with pytest.raises(ValueError):
            scanner.exchange()
        assert sock.sendall.call_args.args == (b"zVERSION\0",)


def test_build_checks_image_offline_before_publish():
    build = yaml.safe_load(Path(__file__).with_name("cloudbuild.yaml").read_text())
    image = "asia-south1-docker.pkg.dev/$PROJECT_ID/samanvaya/scanner:$BUILD_ID"
    assert build["images"] == [image]
    assert build["options"]["logging"] == "CLOUD_LOGGING_ONLY"
    build_step, smoke = build["steps"]
    assert f"--tag={image}" in build_step["args"]
    assert "--network=none" in smoke["args"]
    assert smoke["args"][-2:] == [image, "--check"]
