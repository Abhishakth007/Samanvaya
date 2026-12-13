"""Workspace inventory connections over MCP, managed by the workspace owner.

An owner connects a supplier's own inventory MCP server from the Workspace screen. The API key is
encrypted with Cloud KMS before it is stored and is never returned. Each request resolves the server
name, refuses private and internal addresses, and connects to the address it checked. Tool output is
untrusted data: every field is validated, nothing is saved or published here, and the supplier reviews
each row through the normal draft and publish flow.

The client implements the part of MCP Streamable HTTP (revision 2025-11-25) needed for one read:
initialize, notifications/initialized, tools/list and one tools/call. Application code chooses the tool
and its arguments. No model sees the response.
"""
import base64
import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlsplit

import certifi
import urllib3
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .access import budget, context, require_role
from .ports import RequestContext
from .store import local_mode, store

router = APIRouter(prefix="/api/v1/workspaces/{wid}")
log = logging.getLogger(__name__)

COLLECTION = "inventory_connections"
MAX_CONNECTIONS = 5
PROTOCOL = "2025-11-25"
SUPPORTED_PROTOCOLS = frozenset({"2025-11-25", "2025-06-18", "2025-03-26"})
TOOL = "search_inventory"
MAX_ITEMS = 200  # the tool's own maximum
MAX_BYTES = 2 * 1024 * 1024
MAX_TOOL_PAGES = 5
DEADLINE_SECONDS = 15.0
STOCK_BASIS = "On hand in the source system. Open orders and reservations are not deducted."

UNAVAILABLE = "The inventory system is not responding. Try again shortly."
REFUSED = "The inventory system refused the connection key. Check the key and try again."
REJECTED = "The inventory system did not allow this read. Check that the key can read inventory."
UNEXPECTED = "The inventory system sent a response Samanvaya could not read."
BLOCKED = "Use a public HTTPS address. Private and internal network addresses are not allowed."
NO_TOOL = "This server has no search_inventory tool, so Samanvaya cannot import stock from it."
NOT_CONFIGURED = "Inventory connections are not set up on this service yet."


class InventoryError(Exception):
    """A supplier-facing message. Never contains the key or raw server output."""


@dataclass(frozen=True)
class Connection:
    url: str
    key: str = field(repr=False)
    name: str

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


# ---------------------------------------------------------------- key encryption

def _aad(wid: str, connection_id: str) -> bytes:
    # Binds a stored key to its workspace and connection, so it cannot be copied elsewhere.
    return f"samanvaya/inventory-connection/{wid}/{connection_id}".encode()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@lru_cache
def _kms_session():
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloudkms"])
    return AuthorizedSession(credentials)


def _kms_key() -> str:
    key = os.getenv("INVENTORY_KMS_KEY", "").strip()
    if not re.fullmatch(r"projects/[^/]+/locations/[^/]+/keyRings/[^/]+/cryptoKeys/[^/]+", key):
        raise HTTPException(503, NOT_CONFIGURED)
    return key


def _kms(operation: str, body: dict) -> dict:
    try:
        response = _kms_session().post(f"https://cloudkms.googleapis.com/v1/{_kms_key()}:{operation}",
                                       json=body, timeout=10)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Could not protect the connection key. Try again shortly.") from None
    if response.status_code != 200:
        log.warning("KMS %s returned %s", operation, response.status_code)
        raise HTTPException(503, "Could not protect the connection key. Try again shortly.")
    return response.json()


def seal(secret: str, wid: str, connection_id: str) -> str:
    aad = _aad(wid, connection_id)
    if local_mode():
        # Local preview only: memory is disposable. The AAD check mirrors KMS behaviour.
        return "local:" + _b64(json.dumps({"aad": _b64(aad), "key": secret}).encode())
    return _kms("encrypt", {"plaintext": _b64(secret.encode()),
                            "additionalAuthenticatedData": _b64(aad)})["ciphertext"]


def unseal(sealed: str, wid: str, connection_id: str) -> str:
    aad = _aad(wid, connection_id)
    if local_mode():
        if not sealed.startswith("local:"):
            raise HTTPException(503, NOT_CONFIGURED)
        data = json.loads(base64.b64decode(sealed[6:]))
        if data["aad"] != _b64(aad):
            raise HTTPException(503, "Could not read the connection key. Replace the key.")
        return data["key"]
    if sealed.startswith("local:"):
        raise HTTPException(503, "Could not read the connection key. Replace the key.")
    reply = _kms("decrypt", {"ciphertext": sealed, "additionalAuthenticatedData": _b64(aad)})
    return base64.b64decode(reply["plaintext"]).decode()


# ---------------------------------------------------------------- address checks

def check_url(url: str) -> str:
    """Returns the ASCII host name. HTTPS only, except plain HTTP to this machine in local preview."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ValueError("Enter a full address such as https://inventory.example.com/mcp.") from None
    if parts.scheme not in ("https", "http") or not host:
        raise ValueError("Enter a full address such as https://inventory.example.com/mcp.")
    if parts.username or parts.password or parts.fragment:
        raise ValueError("Remove the user name, password or # part from the address.")
    if parts.scheme == "http" and not (local_mode() and host in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("Use an https:// address.")
    if port == 0:
        raise ValueError("Check the port in the address.")
    try:
        return host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError("Check the server name in the address.") from None


def _allowed(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if local_mode() and ip.is_loopback:
        return True
    return ip.is_global and not ip.is_multicast


def resolve(host: str, port: int) -> str:
    """One checked address for this request. Every address the name resolves to must be public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise InventoryError(UNAVAILABLE) from None
    addresses = sorted({info[4][0] for info in infos})
    if not addresses:
        raise InventoryError(UNAVAILABLE)
    if not all(_allowed(a) for a in addresses):
        raise InventoryError(BLOCKED)
    return addresses[0]


# ---------------------------------------------------------------- MCP client

def _no_constants(name: str):
    raise ValueError(name)


def _json(text: str):
    # Decimal keeps stock exact. NaN and Infinity are refused.
    return json.loads(text, parse_float=Decimal, parse_constant=_no_constants)


def _messages(body: str, media_type: str) -> list:
    if media_type == "application/json":
        data = _json(body)
        return data if isinstance(data, list) else [data]
    if media_type == "text/event-stream":
        found, data = [], []
        for line in [*body.splitlines(), ""]:
            if not line:
                if data:
                    found.append(_json("\n".join(data)))
                    data = []
            elif line.startswith("data:"):
                data.append(line[5:].removeprefix(" "))
        return found
    raise InventoryError(UNEXPECTED)


class _Rpc:
    def __init__(self, conn: Connection, deadline: float):
        parts = urlsplit(conn.url)
        self.host = check_url(conn.url)
        self.port = parts.port or (443 if parts.scheme == "https" else 80)
        address = resolve(self.host, self.port)
        if parts.scheme == "https":
            # Connect to the checked address while verifying the certificate for the real name.
            self.pool = urllib3.HTTPSConnectionPool(
                address, self.port, server_hostname=self.host, assert_hostname=self.host,
                cert_reqs="CERT_REQUIRED", ca_certs=certifi.where(), retries=False, maxsize=1)
        else:
            self.pool = urllib3.HTTPConnectionPool(address, self.port, retries=False, maxsize=1)
        default = self.port == (443 if parts.scheme == "https" else 80)
        self.path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        self.deadline = deadline
        self.headers = {
            "Host": self.host if default else f"{self.host}:{self.port}",
            "Authorization": f"Bearer {conn.key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        self.last_id = 0

    def close(self):
        self.pool.close()

    def _timeout(self) -> urllib3.Timeout:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise InventoryError(UNAVAILABLE)
        return urllib3.Timeout(connect=min(5.0, left), read=left)

    @staticmethod
    def _body(response) -> str:
        chunks, size = [], 0
        for chunk in response.stream(64 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                raise InventoryError(UNEXPECTED)
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8")

    def send(self, method: str, params: dict | None = None, *, notify: bool = False) -> dict | None:
        message: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        if not notify:
            self.last_id += 1
            message["id"] = self.last_id
        response = None
        try:
            # No redirects: the key must reach only the configured address.
            response = self.pool.urlopen("POST", self.path, body=json.dumps(message).encode(),
                                         headers=self.headers, redirect=False, retries=False,
                                         preload_content=False, timeout=self._timeout())
            if response.status in (401, 403):
                raise InventoryError(REFUSED)
            if notify:
                if response.status in (200, 202):
                    return None
                raise InventoryError(UNAVAILABLE)
            if response.status != 200:
                raise InventoryError(UNAVAILABLE)
            session_id = response.headers.get("Mcp-Session-Id", "")
            media_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
            body = self._body(response)
        except urllib3.exceptions.HTTPError:
            raise InventoryError(UNAVAILABLE) from None
        except UnicodeDecodeError:
            raise InventoryError(UNEXPECTED) from None
        finally:
            if response is not None:
                response.release_conn()
        if method == "initialize" and session_id:
            if len(session_id) > 256 or not all("\x21" <= c <= "\x7e" for c in session_id):
                raise InventoryError(UNEXPECTED)
            self.headers["Mcp-Session-Id"] = session_id
        try:
            replies = [m for m in _messages(body, media_type)
                       if isinstance(m, dict) and m.get("id") == message["id"] and ("result" in m or "error" in m)]
        except ValueError:
            raise InventoryError(UNEXPECTED) from None
        if not replies:
            raise InventoryError(UNEXPECTED)
        if "error" in replies[0]:
            raise InventoryError(REJECTED)
        result = replies[0]["result"]
        if not isinstance(result, dict):
            raise InventoryError(UNEXPECTED)
        return result


def _session(conn: Connection, deadline: float) -> _Rpc:
    rpc = _Rpc(conn, deadline)
    try:
        init = rpc.send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                       "clientInfo": {"name": "samanvaya", "version": "0.1.0"}})
        version = init.get("protocolVersion")
        if version not in SUPPORTED_PROTOCOLS:
            raise InventoryError(UNEXPECTED)
        rpc.headers["MCP-Protocol-Version"] = version
        rpc.send("notifications/initialized", notify=True)
    except BaseException:
        rpc.close()
        raise
    return rpc


def _call(rpc: _Rpc, limit: int) -> dict:
    result = rpc.send("tools/call", {"name": TOOL, "arguments": {"limit": limit}})
    if result.get("isError") is True:
        raise InventoryError(REJECTED)
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        raise InventoryError(UNEXPECTED)
    return data


def read_inventory(conn: Connection) -> dict:
    """One read-only tool call. Returns the tool's structured result."""
    rpc = _session(conn, time.monotonic() + DEADLINE_SECONDS)
    try:
        return _call(rpc, MAX_ITEMS)
    finally:
        rpc.close()


def probe(conn: Connection) -> None:
    """Checks the key, the tool and the response shape before a connection is saved."""
    rpc = _session(conn, time.monotonic() + DEADLINE_SECONDS)
    try:
        cursor, found = None, False
        for _ in range(MAX_TOOL_PAGES):
            listing = rpc.send("tools/list", {"cursor": cursor} if cursor else {})
            tools = listing.get("tools")
            if not isinstance(tools, list):
                raise InventoryError(UNEXPECTED)
            found = any(isinstance(t, dict) and t.get("name") == TOOL for t in tools)
            cursor = listing.get("nextCursor")
            if found or not isinstance(cursor, str) or not cursor:
                break
        if not found:
            raise InventoryError(NO_TOOL)
        review_rows(_call(rpc, 1))
    finally:
        rpc.close()


# ---------------------------------------------------------------- mapping

_HIDDEN = frozenset(range(0x202A, 0x202F)) | frozenset(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}


def _text(value, limit: int) -> str | None:
    """One line of visible text. Control and text-direction characters are refused, not stripped."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > limit or any(
            ord(c) < 32 or 127 <= ord(c) < 160 or ord(c) in _HIDDEN for c in text):
        return None
    return text


def _quantity(value) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    number = Decimal(value)
    if not number.is_finite() or number < 0:
        return None
    text = format(number.normalize(), "f")
    whole, _, fraction = text.partition(".")
    if len(whole) > 18 or len(fraction) > 9:
        return None
    return text


def review_rows(data: dict) -> tuple[list[dict], int, int]:
    """Valid items as review rows, the count of skipped items and the source's total.

    Location, reorder level, costs and listing flags are deliberately not copied.
    """
    items = data.get("items")
    if not isinstance(items, list):
        raise InventoryError(UNEXPECTED)
    rows, skipped, seen = [], max(0, len(items) - MAX_ITEMS), set()
    for item in items[:MAX_ITEMS]:
        if not isinstance(item, dict) or item.get("archived") is True:
            skipped += 1
            continue
        sku, name = _text(item.get("sku"), 40), _text(item.get("name"), 200)
        unit, quantity = _text(item.get("unit"), 40), _quantity(item.get("quantity_on_hand"))
        if None in (sku, name, unit, quantity) or sku.casefold() in seen:
            skipped += 1
            continue
        seen.add(sku.casefold())
        rows.append({"sku": sku, "product_name": name, "quantity": quantity, "unit": unit})
    total = data.get("total_matches")
    if isinstance(total, bool) or not isinstance(total, int) or total < len(items):
        total = len(items)
    return rows, skipped, total


# ---------------------------------------------------------------- records

def _now() -> str:
    return datetime.now(UTC).isoformat()


def _id(supplier_id: str) -> str:
    # One connection per supplier; the ID is stable so a replaced key keeps its binding.
    return hashlib.sha256(supplier_id.encode()).hexdigest()[:32]


def _public(record: dict) -> dict:
    return {key: record.get(key) for key in
            ("id", "name", "url", "host", "supplier_id", "key_hint", "created_at", "tested_at")}


def connections(wid: str) -> list[dict]:
    return store.list(wid, COLLECTION, limit=MAX_CONNECTIONS * 2)


def connected_suppliers(ctx: RequestContext) -> list[str]:
    """Supplier IDs this caller may import inventory for in the current workspace."""
    if "supplier" not in ctx.roles:
        return []
    try:
        rows = connections(ctx.workspace_id)
    except Exception:
        log.warning("Could not list inventory connections")
        return []
    return sorted(r["supplier_id"] for r in rows if r.get("supplier_id") in ctx.supplier_ids)


def _workspace_suppliers(ctx: RequestContext) -> set[str]:
    suppliers = set(ctx.supplier_ids)
    for member in store.list(ctx.workspace_id, "members"):
        if member.get("roles"):
            suppliers.update(member.get("supplier_ids", ()))
    return suppliers


def _connection(ctx: RequestContext, record: dict) -> Connection:
    key = unseal(record["key"], ctx.workspace_id, record["id"])
    return Connection(record["url"], key, record["name"])


def _owned(ctx: RequestContext, connection_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", connection_id):
        raise HTTPException(404, "Connection not found.")
    record = store.get(ctx.workspace_id, COLLECTION, connection_id)
    if not record:
        raise HTTPException(404, "Connection not found.")
    return record


async def _check(conn: Connection) -> None:
    try:
        await run_in_threadpool(probe, conn)
    except InventoryError as exc:
        raise HTTPException(422, str(exc)) from None


# ---------------------------------------------------------------- routes

_KEY = r"^[\x21-\x7e]{8,500}$"


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class NewConnection(_Input):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    key: str = Field(pattern=_KEY)
    supplier_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")

    @field_validator("name")
    @classmethod
    def visible(cls, value: str) -> str:
        if _text(value, 80) != value:
            raise ValueError("Use one line of visible text")
        return value

    @field_validator("url")
    @classmethod
    def address(cls, value: str) -> str:
        check_url(value)
        return value


class NewKey(_Input):
    key: str = Field(pattern=_KEY)


@router.get("/inventory/connections")
def list_connections(ctx: RequestContext = Depends(context)):
    require_role(ctx, "admin")
    return [_public(r) for r in sorted(connections(ctx.workspace_id), key=lambda r: r.get("created_at", ""))]


@router.post("/inventory/connections", status_code=201)
async def add_connection(body: NewConnection, ctx: RequestContext = Depends(context)):
    require_role(ctx, "admin")
    if body.supplier_id not in _workspace_suppliers(ctx):
        raise HTTPException(422, "Choose a supplier assigned in this workspace.")
    existing = connections(ctx.workspace_id)
    connection_id = _id(body.supplier_id)
    if any(r["id"] == connection_id for r in existing):
        raise HTTPException(409, "This supplier already has a connection. Replace its key or remove it first.")
    if len(existing) >= MAX_CONNECTIONS:
        raise HTTPException(422, f"A workspace can have up to {MAX_CONNECTIONS} inventory connections.")
    budget(ctx, "inventory")
    await _check(Connection(body.url, body.key, body.name))
    now = _now()
    record = {"id": connection_id, "name": body.name, "url": body.url, "host": check_url(body.url),
              "supplier_id": body.supplier_id, "key": seal(body.key, ctx.workspace_id, connection_id),
              "key_hint": "…" + body.key[-4:], "created_by": ctx.uid, "created_at": now, "tested_at": now}

    def save(tx):
        if tx.get(COLLECTION, connection_id):
            raise HTTPException(409, "This supplier already has a connection. Replace its key or remove it first.")
        tx.put(COLLECTION, connection_id, record)

    store.atomic(ctx.workspace_id, save)
    return _public(record)


@router.post("/inventory/connections/{connection_id}/test")
async def test_connection(connection_id: str, ctx: RequestContext = Depends(context)):
    require_role(ctx, "admin")
    record = _owned(ctx, connection_id)
    budget(ctx, "inventory")
    await _check(_connection(ctx, record))
    record["tested_at"] = _now()
    store.put(ctx.workspace_id, COLLECTION, connection_id, record)
    return _public(record)


@router.put("/inventory/connections/{connection_id}/key")
async def replace_key(connection_id: str, body: NewKey, ctx: RequestContext = Depends(context)):
    require_role(ctx, "admin")
    record = _owned(ctx, connection_id)
    budget(ctx, "inventory")
    await _check(Connection(record["url"], body.key, record["name"]))
    record.update(key=seal(body.key, ctx.workspace_id, connection_id), key_hint="…" + body.key[-4:],
                  tested_at=_now(), key_replaced_by=ctx.uid)
    store.put(ctx.workspace_id, COLLECTION, connection_id, record)
    return _public(record)


@router.delete("/inventory/connections/{connection_id}", status_code=204)
def remove_connection(connection_id: str, ctx: RequestContext = Depends(context)):
    require_role(ctx, "admin")
    _owned(ctx, connection_id)
    budget(ctx, "write")
    store.delete(ctx.workspace_id, COLLECTION, connection_id)


@router.get("/inventory")
async def inventory(supplier_id: str = Query(pattern=r"^[a-zA-Z0-9_-]{1,64}$"),
                    ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    if supplier_id not in ctx.supplier_ids:
        raise HTTPException(404, "No inventory connection for this supplier.")
    record = store.get(ctx.workspace_id, COLLECTION, _id(supplier_id))
    if not record or record.get("supplier_id") != supplier_id:
        raise HTTPException(404, "No inventory connection for this supplier.")
    conn = _connection(ctx, record)
    budget(ctx, "inventory")
    try:
        data = await run_in_threadpool(read_inventory, conn)
        # Stock is known to be current when it was read, so the read time is the observation time.
        read_at = datetime.now(UTC)
        rows, skipped, total = review_rows(data)
    except InventoryError as exc:
        log.warning("Inventory read failed: %s", exc)
        raise HTTPException(503, str(exc)) from None
    return {
        "source": {"name": conn.name, "host": conn.host, "read_at": read_at.isoformat(),
                   "total": total, "skipped": skipped, "stock_basis": STOCK_BASIS},
        "items": rows,
    }
