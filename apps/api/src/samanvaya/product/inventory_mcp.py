"""Read a supplier's own inventory over MCP into unsaved review rows.

The operator configures one connection for one workspace and supplier. The API key stays on the
server. Tool output is untrusted data: every field is validated, nothing is saved or published here,
and the supplier reviews each row through the normal draft and publish flow.

The client implements the small part of MCP Streamable HTTP (revision 2025-11-25) needed for one
read: initialize, notifications/initialized, then one tools/call. No model chooses the tool or its
arguments, and the response never reaches a model as instructions.
"""
import ipaddress
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from .access import budget, context, require_role
from .ports import RequestContext

router = APIRouter(prefix="/api/v1/workspaces/{wid}")
log = logging.getLogger(__name__)

PROTOCOL = "2025-11-25"
SUPPORTED_PROTOCOLS = frozenset({"2025-11-25", "2025-06-18", "2025-03-26"})
TOOL = "search_inventory"
MAX_ITEMS = 200  # the tool's own maximum
MAX_BYTES = 2 * 1024 * 1024
DEADLINE_SECONDS = 15.0
STOCK_BASIS = "On hand in the source system. Open orders and reservations are not deducted."

UNAVAILABLE = "The inventory system is not responding. Try again shortly."
REFUSED = "The inventory system refused the connection key. Ask the operator to check it."
REJECTED = "The inventory system did not allow this read. Check that the key can read inventory."
UNEXPECTED = "The inventory system sent a response Samanvaya could not read."


class InventoryError(Exception):
    """A supplier-facing message. Never contains the key or raw server output."""


@dataclass(frozen=True)
class Connection:
    url: str
    key: str = field(repr=False)
    workspace_id: str
    supplier_id: str
    name: str

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


def _allowed_url(url: str) -> bool:
    """HTTPS anywhere, plain HTTP only to this machine. No embedded credentials."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if not host or parts.username or parts.password or parts.fragment:
        return False
    if parts.scheme == "https":
        return True
    if parts.scheme != "http":
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connection() -> Connection | None:
    values = {name: os.getenv(f"INVENTORY_MCP_{name.upper()}", "").strip()
              for name in ("url", "key", "workspace", "supplier", "name")}
    if not all(values[name] for name in ("url", "key", "workspace", "supplier")):
        return None
    if not _allowed_url(values["url"]):
        log.warning("INVENTORY_MCP_URL must use HTTPS, or HTTP to this machine. Inventory import is disabled.")
        return None
    url = values["url"]
    return Connection(url, values["key"], values["workspace"], values["supplier"],
                      values["name"][:200] or (urlsplit(url).hostname or "Inventory"))


def _bound(ctx: RequestContext, conn: Connection | None, supplier_id: str | None) -> bool:
    return (conn is not None and ctx.workspace_id == conn.workspace_id and "supplier" in ctx.roles
            and conn.supplier_id in ctx.supplier_ids
            and (supplier_id is None or supplier_id == conn.supplier_id))


def bound_supplier(ctx: RequestContext) -> str:
    """The supplier ID this caller may import inventory for, or an empty string."""
    conn = connection()
    return conn.supplier_id if _bound(ctx, conn, None) else ""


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
    def __init__(self, http: requests.Session, conn: Connection, deadline: float):
        self.http, self.url, self.deadline = http, conn.url, deadline
        self.headers = {
            "Authorization": f"Bearer {conn.key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        self.last_id = 0

    def _timeout(self) -> tuple[float, float]:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise InventoryError(UNAVAILABLE)
        return min(5.0, left), left

    @staticmethod
    def _body(response: requests.Response) -> str:
        chunks, size = [], 0
        for chunk in response.iter_content(64 * 1024):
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
        try:
            # No redirects: the key must reach only the configured address.
            with self.http.post(self.url, data=json.dumps(message), headers=self.headers,
                                timeout=self._timeout(), allow_redirects=False, stream=True) as response:
                if response.status_code in (401, 403):
                    raise InventoryError(REFUSED)
                if notify:
                    if response.status_code in (200, 202):
                        return None
                    raise InventoryError(UNAVAILABLE)
                if response.status_code != 200:
                    raise InventoryError(UNAVAILABLE)
                session_id = response.headers.get("Mcp-Session-Id", "")
                media_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
                body = self._body(response)
        except requests.RequestException:
            raise InventoryError(UNAVAILABLE) from None
        except UnicodeDecodeError:
            raise InventoryError(UNEXPECTED) from None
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


def read_inventory(conn: Connection) -> dict:
    """One read-only tool call. Returns the tool's structured result."""
    deadline = time.monotonic() + DEADLINE_SECONDS
    with requests.Session() as http:
        http.trust_env = False  # no proxy or .netrc credentials from the environment
        rpc = _Rpc(http, conn, deadline)
        init = rpc.send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                       "clientInfo": {"name": "samanvaya", "version": "0.1.0"}})
        version = init.get("protocolVersion")
        if version not in SUPPORTED_PROTOCOLS:
            raise InventoryError(UNEXPECTED)
        rpc.headers["MCP-Protocol-Version"] = version
        rpc.send("notifications/initialized", notify=True)
        result = rpc.send("tools/call", {"name": TOOL, "arguments": {"limit": MAX_ITEMS}})
    if result.get("isError") is True:
        raise InventoryError(REJECTED)
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        raise InventoryError(UNEXPECTED)
    return data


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


@router.get("/inventory")
async def inventory(supplier_id: str = Query(min_length=1, max_length=64),
                    ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    conn = connection()
    if not _bound(ctx, conn, supplier_id):
        raise HTTPException(404, "No inventory connection for this supplier.")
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
