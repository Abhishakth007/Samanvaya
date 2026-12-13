"""Session-local buyer tools. Only the desk can initiate an approval."""

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal, localcontext

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from . import delivery, sourcing, supplier, trade_policy
from .access import require_role
from .evidence_policy import checked_evidence_labels, evidence_label
from .matching import matches_product, product_terms, spoken_unit, units_match
from .ports import RequestContext
from .store import store

_LIMIT = 5
_INPUT_NAMES = {"product": "product_query", "profile": "profile_id", "budget": "budget_minor"}
_FIELDS = {"product", "quantity", "unit", "destination", "deadline", "profile", "currency",
           "budget", "required_evidence"}
_CARD = ("supplier_name", "product_name", "unit", "quantity", "price_minor",
         "currency", "lead_days", "profile_id", "source_revision")
_FACTS = ("document_type", "standard", "certificate_id", "issuer", "issued_on", "expires_on")

# Match the desk's Intl.NumberFormat currency fraction digits (apps/web/src/money.ts).
_DIGITS = {
    **dict.fromkeys(("ADP AFN ALL BIF BYR CLP COP DJF ESP GNF HUF IDR IQD IRR ISK ITL JPY KMF "
                     "KPW KRW LAK LBP LUF MGA MGF MMK MRO PKR PYG RWF SLL SOS STD SYP TMM TRL "
                     "UGX UYI VND VUV XAF XOF XPF YER ZMK ZWD").split(), 0),
    **dict.fromkeys("BHD JOD KWD LYD OMR TND".split(), 3),
    "CLF": 4, "UYW": 4,
}


def minor_units(value: str, currency: str) -> int:
    """Validate decimal text from the buyer or supplier against the desk's money limits."""
    digits = _DIGITS.get(currency, 2)
    whole, _, fraction = value.partition(".")
    if (len(value) > 32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value)
            or len(fraction) > digits):
        raise ValueError(f"Use a decimal amount with up to {digits} fractional digits.")
    amount = int(whole + fraction.ljust(digits, "0"))
    if amount > 2**53 - 1:
        raise ValueError("Amount exceeds the supported range.")
    return amount


def _cost(offer: dict, quantity: str) -> str:
    # Retain fractional minor units for comparison with the manager's exact base cost.
    with localcontext() as ctx:
        ctx.prec = 64
        digits = _DIGITS.get(offer["currency"], 2)
        total = (Decimal(quantity) * offer["price_minor"]).scaleb(-digits)
        whole, _, fraction = format(total, "f").partition(".")
        fraction = fraction.rstrip("0").ljust(digits, "0")
        return whole + "." + fraction if fraction else whole


def _catalogue(ctx: RequestContext, product: str) -> list[dict]:
    terms = product_terms(product)
    now = datetime.now(UTC)
    matches = []
    for row in supplier.catalogue(ctx, sourcing=True):
        if sourcing._own_supply(ctx, row):
            continue
        profile = row.get("profile_id")
        if profile not in ("general", "textiles", "food") or not sourcing._published(
            row, {"profile_id": profile, "profile_version": 1}, ctx.workspace_id,
        ):
            continue
        try:
            if (sourcing._end(row["published_at"]) > now
                    or row.get("observed_at") and sourcing._end(row["observed_at"]) > now
                    or row.get("expires_at") and sourcing._end(row["expires_at"]) <= now
                    or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", row["quantity"])
                    or Decimal(row["quantity"]) <= 0
                    or type(row["price_minor"]) is not int or row["price_minor"] < 0
                    or not matches_product(row, terms)):
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        matches.append(row)
    return matches


def _same(field: str, a: str, b: str) -> bool:
    return units_match(a, b) if field == "unit" else a == b


def _compatible(row: dict, fields: dict) -> bool:
    return all(key not in fields or _same(key, row[_INPUT_NAMES.get(key, key)], fields[key])
               for key in ("unit", "profile", "currency"))


def _validate(fields: dict) -> tuple[sourcing.RequestInput | None, list[str], dict]:
    body = {"profile_version": 1, "budget_minor": None, "required_evidence": []}
    invalid = {}
    for key, value in fields.items():
        if key == "budget":
            if value and fields.get("currency"):
                try:
                    body["budget_minor"] = minor_units(value, fields["currency"])
                except ValueError as exc:
                    invalid["budget"] = str(exc)
        else:
            body[_INPUT_NAMES.get(key, key)] = value
    missing = []
    if "deadline" in fields and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", fields["deadline"]):
        invalid["deadline"] = "Use a calendar date in YYYY-MM-DD format."
    if "product" in fields and not product_terms(fields["product"]):
        invalid["product"] = "Specify the product."
    try:
        request = sourcing.RequestInput.model_validate(body)
    except ValidationError as exc:
        names = {v: k for k, v in _INPUT_NAMES.items()}
        for error in exc.errors(include_input=False, include_url=False):
            key = error["loc"][0]
            field = names.get(key, key)
            if error["type"] == "missing":
                missing.append(field)
            else:
                invalid.setdefault(field, error["msg"])
        request = None
    return None if invalid else request, missing, invalid


def _evidence(ctx: RequestContext, offer: dict, versions: dict | None) -> list[dict]:
    """Disclose only reviewed facts from current, linked, covered revisions."""
    records = []
    for fid in offer["evidence_ids"]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", fid):
            continue
        file = store.get(ctx.workspace_id, "files", fid)
        if not sourcing._evidence(file, fid, offer["supplier_id"], ctx.workspace_id):
            continue
        revision = file["source_revision"]
        if ("evidence_revisions" in offer and offer["evidence_revisions"].get(fid) != revision
                or versions is not None and versions.get(fid) != revision):
            continue
        labels = checked_evidence_labels(file, offer, datetime.now(UTC))
        if labels is None:
            continue
        fields = file["fields"]
        facts = {k: fields[k] for k in _FACTS if k in fields and len(fields[k]) <= 160}
        # A supplier can use a reviewed title or an alias such as "certificate type".
        extra = labels - {evidence_label(v) for v in facts.values()}
        records.append({
            "scope": file["scope"], "source_revision": revision,
            "published_at": file.get("published_at"), "fields": facts,
            "additional_labels": sorted(label for label in extra if len(label) <= 160)[:4],
        })
    return records


def _details(ctx: RequestContext, rows: list[dict], fields: dict, versions=None) -> list[dict]:
    result = []
    for i, offer in enumerate(rows[:_LIMIT], 1):
        records = _evidence(ctx, offer, versions)
        item = {k: offer.get(k) for k in (*_CARD, "observed_at", "published_at", "expires_at")}
        item["attributes"] = delivery.public_attributes(offer.get("attributes", {}))
        item.update(delivery.resolve(offer, fields.get("destination", "")).details())
        if offer.get("marketplace"):
            item["marketplace"] = True
        item.update(unit_price=_cost(offer, "1"), evidence_count=len(records), evidence=records[:2])
        if versions is not None:
            item["offer_number"] = i
        if fields.get("quantity") and units_match(offer["unit"], fields.get("unit", "")):
            item["base_total"] = _cost(offer, fields["quantity"])
            item["sufficient_stock"] = Decimal(offer["quantity"]) >= Decimal(fields["quantity"])
        result.append(item)
    return result


def _preview_summary(offers: list[dict], count: int, fields: dict) -> str:
    if not offers:
        return ("No matching stock in the marketplace or this workspace. "
                "Your own listings are excluded.")
    summary = ("One preliminary listing." if count == 1
               else f"Showing {len(offers)} of {count} preliminary listings.")
    first = offers[0]
    if first.get("sufficient_stock"):
        summary += (f" First listing base total for {fields['quantity']} {fields['unit']} is "
                    f"{first['currency']} {first['base_total']}.")
    elif first.get("sufficient_stock") is False:
        summary += " The first listing has less than the requested quantity."
    if fields.get("destination"):
        summary += " " + delivery.resolve(first, fields["destination"]).summary()
    summary += " Stock is time-sensitive. Confirm availability, freight, taxes and delivery."
    if any(offer["evidence_count"] for offer in offers):
        summary += " Evidence authenticity is unverified."
    if not fields.get("destination"):
        summary += " Which city, state or region, and country should we deliver to?"
    elif not fields.get("deadline"):
        summary += " When does it need to arrive?"
    return summary


class Conversation:
    def __init__(self, ctx: RequestContext, emit: Callable[[dict], Awaitable[None]]):
        self.ctx = ctx
        self.emit = emit
        self._owner = (ctx.workspace_id, ctx.uid)
        self._fields = {}
        self._reviewable = []
        self._basis = {}

    async def call(self, name: str, args: dict) -> dict:
        require_role(self.ctx, "buyer")
        if (self.ctx.workspace_id, self.ctx.uid) != self._owner:
            raise ValueError("Conversation owner changed.")
        if name == "review_offer":
            return await self._review(args)
        if name == "lookup_catalogue" and set(args) != {"product"}:
            raise ValueError("Specify only the product.")
        if name not in {"lookup_catalogue", "search_offers"} or not args.keys() <= _FIELDS:
            raise ValueError("Invalid conversation tool or fields.")
        lookup = name == "lookup_catalogue"
        self._reviewable = []
        if sourcing._prohibited_request(args):
            self._fields.clear()
            self._basis.clear()
            await self.emit({"type": "notice", "message": trade_policy.REFUSAL})
            return {"status": "refused", "summary": trade_policy.REFUSAL,
                    "error": trade_policy.REFUSAL, "offers": [], "match_count": 0,
                    "missing": [], "invalid": {"product": trade_policy.REFUSAL}}
        patch = {}
        for key, value in args.items():
            if key == "required_evidence":
                patch[key] = value
                continue
            if not isinstance(value, str):
                return {"status": "needs_input", "missing": [], "invalid": {key: "Use text."},
                        "summary": f"Please clarify {key}.", "offers": [], "match_count": 0}
            value = value.strip()
            if key == "profile":
                value = value.lower()
            elif key == "currency":
                value = value.upper()
            elif key == "unit":
                value = spoken_unit(value)
            patch[key] = value
        if lookup and "product" in self._fields and (
            product_terms(patch["product"]) != product_terms(self._fields["product"])
        ):
            self._fields.clear()
            self._basis.clear()
        self._fields.update(patch)
        for dimension, amount in (("unit", "quantity"), ("currency", "budget")):
            if amount in patch or dimension in patch:
                self._basis.pop(dimension, None)

        product = self._fields.get("product", "")
        # A fully specified search already reads the catalogue through the manager.
        if not lookup and {"unit", "profile", "currency"} <= self._fields.keys():
            body, _, _ = _validate(self._fields)
            if body:
                return await self._search(body)
        rows = []
        if 0 < len(product) <= 500 and product_terms(product):
            rows = await run_in_threadpool(_catalogue, self.ctx, product)
        destination = self._fields.get("destination", "")
        available = [row for row in rows if delivery.resolve(row, destination).status != "unsupported"]
        unsupported = bool(rows and not available)
        rows = available
        candidates = [row for row in rows if _compatible(row, self._fields)]
        fields = self._infer(candidates)
        body, missing, invalid = _validate(fields)
        if not lookup and body:
            return await self._search(body)
        if not lookup:
            rows = candidates
        if "quantity" in invalid:
            fields.pop("quantity", None)
        offers = await run_in_threadpool(_details, self.ctx, rows, fields)
        summary = _preview_summary(offers, len(rows), fields)
        if unsupported:
            summary = ("The matching suppliers don’t deliver to this destination. "
                       "Is there another delivery location you can use?")
        if not product or "product" in invalid:
            summary = "Which product do you need?"
        else:
            cards = [{k: item[k] for k in (*_CARD, "evidence_count", "marketplace") if k in item}
                     for item in offers]
            for card, row, item in zip(cards, rows, offers):
                if item["attributes"]:
                    card.update({k: item[k] for k in (
                        "attributes", "delivery_route", "delivery_status", "delivery_days",
                    )})
                if card.get("marketplace"):
                    card["offer_id"] = row["offer_id"]
            await self.emit({"type": "catalogue", "product": product, "offers": cards,
                             "summary": summary})
        return {"status": "catalogue" if lookup and not invalid else "needs_input",
                "summary": summary, "offers": offers, "match_count": len(rows),
                "missing": missing, "invalid": invalid}

    def _infer(self, candidates: list[dict]) -> dict:
        """Recompute consensus over all current matches, even those outside the preview."""
        fields = self._fields.copy()
        if not candidates:
            return fields
        for field in ("unit", "profile", "currency"):
            key = _INPUT_NAMES.get(field, field)
            value = candidates[0][key]
            if all(_same(field, row[key], value) for row in candidates):
                fields.setdefault(field, value)
        # Never silently turn 20 kg into 20 bags or INR into USD after a revision.
        for dimension, amount in (("unit", "quantity"), ("currency", "budget")):
            if fields.get(amount) and dimension in fields:
                prior = self._basis.setdefault(dimension, fields[dimension])
                if not _same(dimension, prior, fields[dimension]):
                    del fields[dimension]
        return fields

    async def _review(self, args: dict) -> dict:
        number = args.get("offer_number")
        if (set(args) != {"offer_number"} or type(number) is not int
                or not 1 <= number <= len(self._reviewable)):
            return {"status": "invalid_offer", "summary": "Choose an offer from the latest search."}
        await self.emit({"type": "review_offer", **self._reviewable[number - 1]})
        return {"status": "review_requested", "summary": "Review requested. Nothing approved."}

    async def _search(self, body: sourcing.RequestInput) -> dict:
        req = await run_in_threadpool(sourcing.create_request, body, self.ctx)
        run = await run_in_threadpool(sourcing.create_run, sourcing.RunInput(
            request_id=req["request_id"], requirement_version=req["requirement_version"],
            idempotency_key=req["request_id"],
        ), self.ctx)
        rid = run["run_id"]
        await self.emit({"type": "search_started", "run_id": rid, "requirement": req})
        proposal = await sourcing.execute(rid, sourcing.Input(), self.ctx)
        rows = proposal["offers"]
        offers = await run_in_threadpool(_details, self.ctx, rows, req, proposal["source_versions"])
        summary = proposal["public_summary"]
        if offers:
            first = offers[0]
            summary += (f" First offer base total for {req['quantity']} {req['unit']} is "
                        f"{first['currency']} {first['base_total']}. Stock is time-sensitive.")
            if "evidence authenticity" in proposal["unresolved_fields"]:
                summary += " Evidence authenticity is unverified."
        # The voice event also carries the entire shortlist, including rows beyond
        # the spoken preview. Keep arbitrary supplier attributes off this channel.
        public_rows = [
            {**row, "attributes": delivery.public_attributes(row.get("attributes", {}))}
            for row in rows
        ]
        await self.emit({"type": "search_result", "requirement": req,
                         "proposal": {**proposal, "offers": public_rows},
                         "summary": summary})
        self._reviewable = [{"run_id": rid, "offer_id": row["offer_id"]} for row in rows]
        return {"status": "completed", "summary": summary, "offers": offers,
                "match_count": len(rows), "unresolved_fields": proposal["unresolved_fields"],
                "missing": [], "invalid": {}}
