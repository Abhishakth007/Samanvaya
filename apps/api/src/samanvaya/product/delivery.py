"""Resolve supplier delivery claims without geocoding or assuming universal coverage."""

import re
import unicodedata
from dataclasses import dataclass


DELIVERY_KEYS = frozenset({
    "origin_city", "origin_state", "origin_country", "interstate", "interstate_days",
    "international", "international_days", "export_countries",
})
_PRIVATE_LOCATION = re.compile(
    r"\b(?:contact|phone|mobile|whatsapp|email|address|street|road|floor|apartment|"
    r"warehouse|plot|pincode|private|secret)\b|[a-z]{2,}\.[a-z]{2,}", re.I,
)


def _place(value: str) -> bool:
    return (0 < len(value) <= 100 and any(c.isalpha() for c in value)
            and not _PRIVATE_LOCATION.search(value)
            and all(c.isalpha() or unicodedata.category(c).startswith("M")
                    or c in " .'-’&" for c in value)
            and value.casefold() not in {"unknown", "unspecified", "unconfirmed", "none", "tbd"})


def public_attributes(attributes: dict) -> dict[str, str]:
    """Only pass location names, explicit flags and bounded whole days to public cards."""
    result = {}
    for key in DELIVERY_KEYS:
        raw = attributes.get(key)
        if not isinstance(raw, str):
            continue
        value = raw.strip()
        if key.startswith("origin_"):
            if _place(value):
                result[key] = value
        elif key.endswith("_days"):
            if re.fullmatch("[0-9]{1,5}", value) and int(value) <= 36500:
                result[key] = value
        elif key == "export_countries":
            if len(value) <= 1000 and all(_place(part.strip()) for part in value.split(",")):
                result[key] = value
        elif value.casefold() in {"yes", "no"}:
            result[key] = value.casefold()
    return result


def _key(name: str) -> str:
    return " ".join(name.casefold().replace(".", "").split())


_ALIASES = {
    "usa": "united states", "us": "united states", "united states of america": "united states",
    "uk": "united kingdom", "uae": "united arab emirates", "bharat": "india",
}


def _country(name: str) -> str:
    name = _key(name)
    return _ALIASES.get(name, name)


# A deliberately small offline vocabulary for short destinations. A bare, unfamiliar
# name is neither evidence of a different state nor evidence of a foreign country.
_COUNTRIES = set(_ALIASES.values()) | set(
    "india|nepal|bhutan|bangladesh|pakistan|sri lanka|maldives|myanmar|china|japan|singapore|"
    "malaysia|indonesia|thailand|vietnam|south korea|saudi arabia|oman|qatar|kuwait|australia|"
    "new zealand|canada|mexico|brazil|germany|france|spain|italy|netherlands|switzerland|"
    "south africa|kenya|nigeria|egypt".split("|")
)
_INDIAN_STATES = set(
    "andhra pradesh|arunachal pradesh|assam|bihar|chhattisgarh|goa|gujarat|haryana|"
    "himachal pradesh|jharkhand|karnataka|kerala|madhya pradesh|maharashtra|manipur|"
    "meghalaya|mizoram|nagaland|odisha|punjab|rajasthan|sikkim|tamil nadu|telangana|"
    "tripura|uttar pradesh|uttarakhand|west bengal|delhi|chandigarh|puducherry|"
    "jammu and kashmir|ladakh|lakshadweep|andaman and nicobar islands".split("|")
)
_CITY_STATES = {
    "pune": "maharashtra", "mumbai": "maharashtra", "nagpur": "maharashtra",
    "bengaluru": "karnataka", "bangalore": "karnataka", "mysuru": "karnataka",
    "chennai": "tamil nadu", "coimbatore": "tamil nadu", "tiruppur": "tamil nadu",
    "surat": "gujarat", "ahmedabad": "gujarat", "new delhi": "delhi",
    "jaipur": "rajasthan", "kolkata": "west bengal", "kochi": "kerala",
    "hyderabad": "telangana", "lucknow": "uttar pradesh", "gurugram": "haryana",
    "noida": "uttar pradesh", "indore": "madhya pradesh",
}


def _route(attrs: dict, destination: str, exports: set[str]) -> tuple[str, str]:
    parts = [_key(part) for part in destination.split(",")]
    if not all(parts) or len(parts) > 3:
        return "unknown", ""
    home = _country(attrs.get("origin_country", ""))
    state = _key(attrs.get("origin_state", ""))
    city = _key(attrs.get("origin_city", ""))
    country = _country(parts[-1])
    if (len(parts) == 3 or country == home or country in _COUNTRIES
            or country in exports - {"all"}):
        if not _place(parts[-1]):
            return "unknown", ""
        parts.pop()
        if home and country != home:
            return "international", country
    else:
        country = ""
    if not parts:
        return "unknown", ""
    region = parts[-1]
    if region == state:
        return "local", country
    if len(parts) == 1 and region == city:
        return "local", country
    if home == "india" and len(parts) == 1:
        region = _CITY_STATES.get(region, region)
    if home == "india" and region in _INDIAN_STATES:
        state = state or _CITY_STATES.get(city)
        if state in _INDIAN_STATES:
            return ("local" if region == state else "interstate"), home
    if len(parts) == 2 and state and country and home == country and _place(region):
        return "interstate", home
    return "unknown", country


@dataclass(frozen=True)
class Delivery:
    route: str
    status: str
    days: int | None = None

    def details(self) -> dict:
        return {"delivery_route": self.route, "delivery_status": self.status,
                "delivery_days": self.days}

    def summary(self) -> str:
        if self.days is None:
            return "Delivery coverage or timing is unconfirmed."
        duration = "1 day" if self.days == 1 else f"{self.days} days"
        return f"The supplier estimates {duration} for {self.route} delivery."


def resolve(offer: dict, destination: str) -> Delivery:
    attrs = public_attributes(offer.get("attributes", {}))
    exports = {_country(name) for name in attrs.get("export_countries", "").split(",") if name}
    route, country = _route(attrs, destination, exports)
    if route == "local":
        days = offer.get("lead_days")
        if type(days) is int and 0 <= days <= 36500:
            return Delivery(route, "estimated", days)
    elif route in {"interstate", "international"}:
        if attrs.get(route) == "no":
            return Delivery(route, "unsupported")
        if route == "international":
            if not exports:
                return Delivery(route, "unconfirmed")
            if exports != {"all"} and country not in exports:
                return Delivery(route, "unsupported")
        days = attrs.get(route + "_days")
        if attrs.get(route) == "yes" and days is not None:
            return Delivery(route, "estimated", int(days))
    return Delivery(route, "unconfirmed")
