"""Local, read-only second checks on the authorized Live tool response."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import HTTPException

from ..product import trade_policy
from ..product.certification import CERTIFICATION_KEYS, checked_certifications
from ..product.conversation import minor_units
from ..product.delivery import public_attributes
from ..product.evidence_policy import requires_verified_certificate
from ..product.matching import units_match

_ORIGIN = ("origin_city", "origin_state", "origin_country")
_FIELDS = {
    "supplier_name": "the business name", "product_name": "the product", "product": "the product",
    "quantity": "quantity", "unit": "the unit", "price": "the unit price", "currency": "currency",
    "budget": "the budget", "destination": "the delivery destination", "deadline": "the delivery date",
    "lead_days": "local delivery time", "origin_city": "the dispatch city",
    "origin_state": "the dispatch state or region", "origin_country": "the dispatch country",
    "interstate": "interstate coverage", "interstate_days": "interstate delivery time",
    "international": "international coverage", "international_days": "international delivery time",
    "export_countries": "the countries served", "profile": "the product profile",
    "profile_id": "the product profile", "expires_on": "the expiry date",
    "required_evidence": "the evidence needed",
    "certified": "whether any certifications apply", "certifications": "the certification types",
    "upload_ready": "willingness to upload certificates for review",
}


def _next_question(result: dict) -> str:
    # Never copy arbitrary keys or validation messages into a public activity.
    for group, action in (("invalid", "Clarify"), ("missing", "Ask for")):
        for key in result.get(group) or ():
            if isinstance(key, str) and key in _FIELDS:
                if key == "certified" and group == "missing":
                    return f" Ask {_FIELDS[key]} next."
                return f" {action} {_FIELDS[key]} next."
    return ""


def _stock(row: dict) -> bool:
    value = row.get("quantity")
    return (isinstance(value, str) and len(value) <= 32
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) is not None
            and Decimal(value) > 0)


def _catalogue(result: dict) -> str:
    rows = result["offers"]
    if not rows:
        return "No offers returned." + _next_question(result)
    stocked = sum(_stock(row) for row in rows)
    short = sum(row.get("sufficient_stock") is False for row in rows)
    finding = f"{stocked} of {len(rows)} shown list positive stock."
    if short:
        finding += f" {short} below requested quantity."
    if any(not row.get("observed_at") for row in rows):
        finding += " Stock freshness incomplete."
    return finding + _next_question(result)


def _listing(result: dict) -> str:
    fields = result["fields"]
    question = _next_question(result)
    if question:
        return "Draft incomplete." + question
    if not _stock(fields):
        return "No positive stock recorded in draft."
    if result.get("status") == "ready_for_review":
        return "Draft ready for supplier review. Unpublished."
    return "Draft in progress."


def _price(row: dict, draft: bool) -> int | None:
    currency, unit = row.get("currency"), row.get("unit")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        return None
    if not isinstance(unit, str) or not unit.strip():
        return None
    value = row.get("price" if draft else "unit_price")
    minor = row.get("price_minor")
    if isinstance(value, str):
        try:
            amount = minor_units(value, currency)
        except ValueError:
            return None
        if "price_minor" in row and (type(minor) is not int or amount != minor):
            return None
        return amount
    if value is None and type(minor) is int and 0 <= minor < 2**53:
        return minor
    return None


def _pricing(result: dict) -> str:
    if "fields" in result:
        if _price(result["fields"], True) is None:
            return "Unit price, selling unit or currency needs clarification."
        return "Unit price fits the stated currency precision."
    rows = result["offers"]
    prices = [_price(row, False) for row in rows]
    if None in prices:
        return "Missing or inconsistent unit pricing. Confirm before comparing."
    first = rows[0]
    if any(row["currency"] != first["currency"] or not units_match(row["unit"], first["unit"])
           for row in rows[1:]):
        return "Different units or currencies. No direct price comparison."
    if len(rows) == 1:
        return "One valid unit price. Confirm freight and taxes."
    lowest = min(prices)
    if prices.count(lowest) > 1:
        return "Lowest shown unit price is tied. Confirm freight and taxes."
    index = prices.index(lowest)
    caveat = (" Below requested stock." if rows[index].get("sufficient_stock") is False
              else " Confirm freight and taxes.")
    return f"Lowest unit price among shown offers is #{index + 1}." + caveat


def _route(data: dict, route: str) -> str:
    flag = data.get(route)
    timing = data.get(route + "_days")
    countries = data.get("export_countries") if route == "international" else None
    if flag == "no":
        return "conflicting details" if timing or countries else "unavailable"
    if flag != "yes":
        return "unknown"
    if route == "international" and not countries:
        return "needs countries" if timing else "needs countries and timing"
    return "timing listed" if timing else "needs timing"


def _matches_estimate(row: dict) -> bool:
    """Compare the route estimate with its own source, never with a different route."""
    days, route = row.get("delivery_days"), row.get("delivery_route")
    if type(days) is not int or not 0 <= days <= 36500:
        return False
    if route == "local":
        return type(row.get("lead_days")) is int and days == row["lead_days"]
    data = public_attributes(row.get("attributes", {}))
    return (route in ("interstate", "international") and data.get(route) == "yes"
            and (route != "international" or "export_countries" in data)
            and int(data.get(route + "_days", "-1")) == days)


def _delivery_profile(row: dict, draft: bool) -> tuple[str, ...]:
    data = public_attributes(row.get("attributes") or row)
    lead = row.get("lead_days")
    if draft and isinstance(lead, str) and re.fullmatch("[0-9]{1,5}", lead):
        lead = int(lead)
    local = type(lead) is int and 0 <= lead <= 36500
    return (
        "listed" if all(k in data for k in _ORIGIN) else "incomplete", "listed" if local else "unknown",
        _route(data, "interstate"), _route(data, "international"),
    )


def _delivery(result: dict) -> str:
    draft = "fields" in result
    rows = [result["fields"]] if draft else result["offers"]
    if not rows:
        return "Lead time unresolved."
    if not draft:
        count = sum(row.get("delivery_status") == "unsupported" for row in rows)
        if count:
            return f"{count} of {len(rows)} shown do not serve the requested route."
        estimates = [row for row in rows if row.get("delivery_status") == "estimated"]
        if estimates:
            if not all(_matches_estimate(row) for row in estimates):
                return "Route estimate inconsistent with listing. Confirm timing with supplier."
            return f"{len(estimates)} of {len(rows)} shown have matching route estimates. Confirm arrival."
    profiles = [_delivery_profile(row, draft) for row in rows]
    parts = []
    for label, values in zip(("Origin", "local lead time", "interstate", "international"),
                             zip(*profiles)):
        parts.append(f"{label} {values[0] if len(set(values)) == 1 else 'varies'}")
    return ", ".join(parts) + ("." if draft else ". Confirm destination and arrival.")


def _evidence(result: dict) -> str:
    if "required evidence or coverage" in result.get("unresolved_fields", []):
        return "Required evidence or coverage unresolved."
    rows = result["offers"]
    linked = 0
    for row in rows:
        records = row.get("evidence", [])
        count = row.get("evidence_count")
        # Only the first two records are disclosed in the voice preview.
        if type(count) is not int or count < 0 or len(records) > count:
            return "Evidence details incomplete. Confirm with supplier."
        linked += count > 0
    if not linked:
        return "No reviewed evidence shown."
    return f"{linked} of {len(rows)} shown have linked evidence. Authenticity unverified."


def _certifications(result: dict) -> str:
    drafts = result.get("rows", [result])
    claims = incomplete = willing = 0
    for draft in drafts:
        fields = draft["fields"]
        certs = {key: fields[key] for key in CERTIFICATION_KEYS if key in fields}
        claims += certs.get("certified") == "yes"
        try:
            checked_certifications(certs)
        except HTTPException:
            incomplete += 1
            continue
        if not CERTIFICATION_KEYS.isdisjoint(draft.get("invalid") or ()):
            incomplete += 1
        elif certs.get("upload_ready") == "yes":
            willing += 1
    if len(drafts) == 1:
        if incomplete:
            return "Check certification details. Claims remain unverified."
        if not claims:
            return "Supplier reports no certification. Unverified."
        return "Certification claim unverified. " + ("Willing to upload." if willing else "Upload declined.")
    return (f"{claims} of {len(drafts)} claim certification. {willing} willing to upload. "
            f"{incomplete} need clarification. Claims remain unverified.")


def _drafts(result: dict) -> str:
    rows = result["rows"]
    gaps = sum(bool(row.get("missing") or row.get("invalid")) for row in rows)
    stocked = sum(_stock(row["fields"]) for row in rows)
    return f"{gaps} of {len(rows)} drafts need details. {stocked} list positive stock. Unpublished."


def _draft_prices(result: dict) -> str:
    rows = result["rows"]
    priced = sum(_price(row["fields"], True) is not None for row in rows)
    return f"{priced} of {len(rows)} drafts have unit prices that fit the currency."


def _draft_delivery(result: dict) -> str:
    rows = result["rows"]
    complete = 0
    for row in rows:
        origin, local, *routes = _delivery_profile(row["fields"], True)
        if origin == local == "listed" and all(r in {"timing listed", "unavailable"} for r in routes):
            complete += 1
    return f"{complete} of {len(rows)} drafts include origin, local timing and route details."


def _basket_products(result: dict) -> str:
    items = result["items"]
    complete = sum(bool(item.get("product") and item.get("unit") and _stock(item)) for item in items)
    return f"{complete} of {len(items)} items specify a product, positive quantity and unit."


def _basket_delivery(result: dict) -> str:
    items = result["items"]
    today = datetime.now(UTC).date()
    complete = 0
    for item in items:
        try:
            deadline = date.fromisoformat(item.get("deadline", ""))
        except (TypeError, ValueError):
            continue
        if item.get("destination") and deadline.isoformat() == item["deadline"] and deadline >= today:
            complete += 1
    return f"{complete} of {len(items)} items have a destination and a date of today or later."


def _basket_budgets(result: dict) -> str:
    budgets = [item for item in result["items"] if item.get("budget")]
    valid = 0
    for item in budgets:
        currency = item.get("currency", "")
        if re.fullmatch("[A-Z]{3}", currency):
            try:
                minor_units(item["budget"], currency)
            except ValueError:
                continue
            valid += 1
    return f"{valid} of {len(budgets)} item budgets fit the stated currency precision."


def _basket_evidence(result: dict) -> str:
    items = result["items"]
    if any(requires_verified_certificate(item) for item in items):
        return "Issuer verification requested but unavailable. Claims remain unverified."
    count = sum(bool(item.get("required_evidence")) for item in items)
    return f"{count} of {len(items)} items request evidence. Coverage still needs checking."


def _checks(name: str, result: dict, rows: list[dict]) -> dict:
    if name == "prepare_basket":
        checks = {
            "catalogue": ("Checking requested products and quantities", _basket_products),
            "delivery": ("Checking destinations and dates", _basket_delivery),
            "evidence": ("Checking evidence requirements", _basket_evidence),
        }
        if any(item.get("budget") for item in rows):
            checks["pricing"] = ("Checking item budgets and currencies", _basket_budgets)
    elif name in ("fill_listing", "fill_listings"):
        batch = name == "fill_listings"
        checks = {
            "listing": ("Checking stock and missing details", _drafts if batch else _listing),
            "pricing": ("Checking units and price precision", _draft_prices if batch else _pricing),
            "delivery": ("Checking origin, coverage and timing", _draft_delivery if batch else _delivery),
        }
        drafts = result["rows"] if batch else [result]
        if any(not CERTIFICATION_KEYS.isdisjoint(draft["fields"])
               or not CERTIFICATION_KEYS.isdisjoint(draft.get("invalid") or ()) for draft in drafts):
            checks["evidence"] = ("Checking supplier certification claims", _certifications)
    else:
        checks = {"catalogue": ("Checking stock and missing requirements", _catalogue)}
        unresolved = result.get("unresolved_fields") or []
        if rows:
            checks["pricing"] = ("Checking units and price precision", _pricing)
        if rows or "lead time" in unresolved:
            checks["delivery"] = ("Checking origin, coverage and timing", _delivery)
        if rows or "required evidence or coverage" in unresolved:
            checks["evidence"] = ("Checking evidence coverage", _evidence)
    return checks


def _review_rows(name: str, result: dict) -> list[dict] | None:
    if name == "fill_listing":
        return [result["fields"]] if isinstance(result.get("fields"), dict) else None
    if name in ("lookup_catalogue", "search_offers"):
        rows = result.get("offers")
    else:
        rows = result.get("rows" if name == "fill_listings" else "items")
        if not isinstance(rows, list) or not 2 <= len(rows) <= 12:
            return None
        if name == "fill_listings":
            rows = [row.get("fields") if isinstance(row, dict) else None for row in rows]
    return rows if isinstance(rows, list) and all(isinstance(row, dict) for row in rows) else None


async def _dispatch(name: str, result: dict, activity) -> dict:
    if name not in ("fill_listing", "fill_listings", "prepare_basket", "lookup_catalogue", "search_offers"):
        return result
    refused = result.get("status") == "refused"
    rows = [] if refused else _review_rows(name, result)
    if rows is None:
        return result

    await activity("manager", "started", "Assigning specialist checks")
    batch = name in ("fill_listings", "prepare_basket")
    # Screen only the flat inputs, including evidence labels, never draft summaries.
    texts = []
    for row in rows:
        for value in row.values() if batch else [row.get("product_name")]:
            if isinstance(value, str) and value:
                texts.append(value)
            elif isinstance(value, list):
                texts.extend(v for v in value if isinstance(v, str))
    if refused or texts:
        await activity("safety", "started", "Checking trade restrictions")
        if refused or any(trade_policy.prohibited_trade(text) for text in texts):
            await activity("safety", "blocked", "Trade restricted")
            await activity("manager", "blocked", "Stopped before commercial review")
            return {"status": "refused", "summary": trade_policy.REFUSAL, "error": trade_policy.REFUSAL,
                    "specialist_checks": {"safety": trade_policy.REFUSAL}}
        await activity("safety", "completed", "Batch details screened" if batch else "Product names screened")

    async def run(agent, check):
        try:
            return agent, await asyncio.to_thread(check, result)
        except Exception:
            # Failure of an advisory check must not leak record contents or hide other findings.
            return agent, None

    findings = {}
    tasks = []
    async with asyncio.TaskGroup() as group:
        for agent, (label, check) in _checks(name, result, rows).items():
            await activity(agent, "started", label)
            tasks.append(group.create_task(run(agent, check)))
        for task in asyncio.as_completed(tasks):
            agent, finding = await task
            findings[agent] = finding or "Check unavailable."
            await activity(agent, "completed" if finding else "failed", findings[agent])
    await activity("manager", "completed", "Collected specialist findings." + _next_question(result))
    return {**result, "specialist_checks": findings}


async def review_result(name: str, result: dict, emit: Callable[[dict], Awaitable[None]]) -> dict:
    """Serialize socket writes and close outstanding activity on a voice interruption."""
    active = []

    async def activity(agent: str, state: str, label: str):
        await emit({"type": "activity", "agent": agent, "tool": name, "state": state, "label": label})
        if state == "started":
            active.append(agent)
        else:
            active.remove(agent)

    try:
        return await _dispatch(name, result, activity)
    except asyncio.CancelledError:
        for agent in reversed(active.copy()):
            await activity(agent, "failed", "Check interrupted")
        raise
