"""Explicit public projections. No fetches of another workspace's catalogue or files."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256

from .delivery import public_attributes
from .ports import RequestContext
from .store import Transaction, store
from .trade_policy import prohibited_trade

PUBLIC_FIELDS = (
    "supplier_name", "product_name", "profile_id", "profile_version", "quantity", "unit",
    "price_minor", "currency", "lead_days", "observed_at", "published_at", "expires_at",
)
INDEX = "_marketplace"

# Legacy free-form attributes can contain contact details even under a place key.
_PRIVATE_LOCATION = re.compile(
    r"\b(?:contact|phone|mobile|whatsapp|email|address|street|road|floor|apartment|"
    r"warehouse|plot|pincode|private|secret)\b|[a-z]{2,}\.[a-z]{2,}", re.I,
)


def _facts(source: dict) -> dict | None:
    """Apply the same public boundary on index writes and historical reads."""
    raw = source.get("attributes")
    attrs = raw if isinstance(raw, dict) else {}
    if any(prohibited_trade(value) for value in (
        source.get("product_name"), source.get("unit"), source.get("supplier_name"),
        *attrs.keys(), *attrs.values(),
    )):
        return None
    delivery = public_attributes(attrs)
    return {
        **{k: source.get(k) for k in PUBLIC_FIELDS},
        "attributes": {k: v for k, v in delivery.items() if not _PRIVATE_LOCATION.search(v)},
    }


def _key(*parts: str) -> str:
    return sha256("\0".join(parts).encode()).hexdigest()


def _seller(wid: str, sid: str) -> str:
    return "seller_" + _key(wid, sid)


def record_affiliations(tx: Transaction, uid: str, suppliers: set[str]):
    """Keep the buyer exclusion after a supplier changes workspace or role."""
    if suppliers:
        market = tx.marketplace()
        prior = market.get("affiliations", uid) or {}
        ids = set(prior.get("sellers", ()))
        ids.update(_seller(tx.wid, sid) for sid in suppliers)
        market.put("affiliations", uid, {"sellers": sorted(ids)})


def existing_affiliates(tx: Transaction, sid: str) -> list[str]:
    return sorted(_key(uid) for uid in tx.supplier_accounts(sid))


def sync(tx: Transaction, source: dict):
    """Write a small allowlist of supplier facts in the publication transaction."""
    oid = "market_" + _key(tx.wid, source["offer_id"])
    facts = _facts(source) if source.get("marketplace") else None
    if facts is None:
        tx.remove_listing(oid)
        return
    actors = {_key(uid) for uid in (source.get("published_by"), source.get("drafted_by"),
                                    source["listed_by"]) if uid}
    actors.update(source.get("listed_affiliates", ()))
    tx.marketplace().put("listings", oid, {
        "id": oid, "origin": _key(tx.wid), "actors": sorted(actors),
        "seller": _seller(tx.wid, source["supplier_id"]),
        "revision": _key(oid, source["source_revision"]),
        "facts": facts,
    })


def _get(collection: str, key: str, tx: Transaction | None):
    if tx is not None:
        return tx.marketplace().get(collection, key)
    return store.get(INDEX, collection, key)


def _excluded(ctx: RequestContext, tx: Transaction | None = None) -> set[str]:
    from .access import personal

    prior = _get("affiliations", ctx.uid, tx) or {}
    ids = set(prior.get("sellers", ()))
    # Owners manage their primary business, not all the suppliers they invite.
    personal_id = personal(ctx.uid)
    ids.add(_seller(personal_id, "demo" if personal_id == "local" else "primary"))
    return ids


def _public(ctx: RequestContext, doc: dict, excluded: set[str], now: datetime) -> dict | None:
    if (doc["origin"] == _key(ctx.workspace_id) or doc["seller"] in excluded
            or _key(ctx.uid) in doc["actors"]):
        return None
    facts = _facts(doc["facts"])
    if (facts is None or Decimal(facts["quantity"]) <= 0
            or datetime.fromisoformat(facts["published_at"]) > now
            or facts.get("observed_at") and datetime.fromisoformat(facts["observed_at"]) > now
            or facts.get("expires_at") and datetime.fromisoformat(facts["expires_at"]) <= now):
        return None
    return {
        **facts,
        "marketplace": True, "offer_id": doc["id"], "supplier_id": doc["seller"],
        "source_revision": doc["revision"], "evidence_ids": [],
        "evidence_revisions": {},
    }


def discover(ctx: RequestContext) -> list[dict]:
    if "buyer" not in ctx.roles:
        return []
    docs = store.list(INDEX, "listings")
    if not docs:
        return []
    excluded = _excluded(ctx)
    now = datetime.now(UTC)
    return [item for doc in docs if (item := _public(ctx, doc, excluded, now)) is not None]


def resolve(ctx: RequestContext, oid: str, tx: Transaction | None) -> dict | None:
    """Recheck visibility and freshness, including inside review and confirmation."""
    doc = _get("listings", oid, tx)
    if not doc or "buyer" not in ctx.roles:
        return None
    return _public(ctx, doc, _excluded(ctx, tx), datetime.now(UTC))
