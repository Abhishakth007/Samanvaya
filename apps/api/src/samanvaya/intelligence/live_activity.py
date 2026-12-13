"""Local, read-only second checks on the authorized Live tool response."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from decimal import Decimal

from ..product import trade_policy
from ..product.conversation import minor_units
from ..product.delivery import public_attributes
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
}


def _next_question(result: dict) -> str:
    # Never copy arbitrary keys or validation messages into a public activity.
    for group, action in (("invalid", "Clarify"), ("missing", "Ask for")):
        for key in result.get(group) or ():
            if isinstance(key, str) and key in _FIELDS:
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
    profiles = []
    for row in rows:
        data = public_attributes(row.get("attributes") or row)
        lead = row.get("lead_days")
        if draft and isinstance(lead, str) and re.fullmatch("[0-9]{1,5}", lead):
            lead = int(lead)
        local = type(lead) is int and 0 <= lead <= 36500
        profiles.append((
            "listed" if all(k in data for k in _ORIGIN) else "incomplete", "listed" if local else "unknown",
            _route(data, "interstate"), _route(data, "international"),
        ))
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


async def _dispatch(name: str, result: dict, activity) -> dict:
    if name not in ("fill_listing", "lookup_catalogue", "search_offers"):
        return result
    refused = result.get("status") == "refused"
    draft = name == "fill_listing"
    if draft:
        rows = [result["fields"]] if isinstance(result.get("fields"), dict) else None
    else:
        rows = result.get("offers")
    if not refused and not isinstance(rows, list):
        return result

    await activity("manager", "started", "Assigning specialist checks")
    products = [] if refused else [
        row["product_name"] for row in rows if isinstance(row, dict) and row.get("product_name")
    ]
    if refused or products:
        await activity("safety", "started", "Checking trade restrictions")
        if refused or any(trade_policy.prohibited_trade(product) for product in products):
            await activity("safety", "blocked", "Trade restricted")
            await activity("manager", "blocked", "Stopped before commercial review")
            return {"status": "refused", "summary": trade_policy.REFUSAL, "error": trade_policy.REFUSAL,
                    "specialist_checks": {"safety": trade_policy.REFUSAL}}
        await activity("safety", "completed", "Product names screened")

    if draft:
        checks = {"listing": ("Checking draft and missing details", _listing)}
    else:
        checks = {"catalogue": ("Checking stock and missing requirements", _catalogue)}
    unresolved = result.get("unresolved_fields") or []
    if rows:
        checks["pricing"] = ("Checking units and price precision", _pricing)
    if rows or "lead time" in unresolved:
        checks["delivery"] = ("Checking origin, coverage and timing", _delivery)
    if not draft and (rows or "required evidence or coverage" in unresolved):
        checks["evidence"] = ("Checking evidence coverage", _evidence)

    async def run(agent, check):
        try:
            return agent, await asyncio.to_thread(check, result)
        except Exception:
            # Failure of an advisory check must not leak record contents or hide other findings.
            return agent, None

    findings = {}
    tasks = []
    async with asyncio.TaskGroup() as group:
        for agent, (label, check) in checks.items():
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
