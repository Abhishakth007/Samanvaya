"""Literal supplier claims shared by catalogue search and transactional review."""

import re
import unicodedata

from .delivery import DELIVERY_KEYS

# Only these spellings are interchangeable. Never case-fold arbitrary SI symbols.
_ALIASES = {"KG": "kg", "L": "l", "M": "m", "GSM": "gsm"}
_UNITS = set("m cm mm nm km ft in g kg mg Mg μg l ml mL ML cl gsm oz lb W mW MW kW V A Hz Pa °C °F".split())
_DIMENSIONS = set("width height length diameter thickness depth weight temperature capacity".split())
_NEGATIVE = {"no", "non", "not", "without", "false", "unknown", "unconfirmed"}
_SUBSTITUTES = {"imitation", "substitute", "substitutes", "replica"}
_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?%?")
_TOKEN = re.compile(r"[+-]?\d+(?:\.\d+)?(?:\s*%)?(?![^\W_])|°[CF]|[^\W_][\w\u0300-\u036f\u0900-\u0dff]*")
_PREFIXES = (
    "please", "can you", "could you", "help me", "help us", "i am looking for",
    "i need", "we need", "i would like to", "we would like to", "i want to",
    "looking for", "find me", "find", "source", "show me", "buy", "order", "purchase", "some",
)


def _unit(value: str) -> str:
    value = value.strip()
    return _ALIASES.get(value, value)


_SPOKEN_UNITS = {
    word: symbol for symbol, words in {
        "kg": "kilogram kilograms kilogramme kilogrammes kgs",
        "g": "gram grams", "m": "metre metres meter meters",
        "l": "litre litres liter liters", "piece": "pieces",
    }.items() for word in words.split()
}


def spoken_unit(value: str) -> str:
    """Normalize full words in a suggested form field. Preserve symbol case."""
    return _SPOKEN_UNITS.get(value.lower(), value)


def units_match(stated: str, requested: str) -> bool:
    return _unit(stated) == _unit(requested)


def _tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).replace("−", "-").replace("×", " x ")
    raw = _TOKEN.findall(text.replace("_", " "))
    result = []
    for word in raw:
        if word[0].isdigit() and not _NUMBER.fullmatch(word):
            # Keep compact specifications (316L, 10MW) distinct from plain numbers.
            result.append(word)
            continue
        if result and _NUMBER.fullmatch(result[-1]) and not result[-1].endswith("%"):
            # Preserve symbol case even for a prefix the catalogue has never seen.
            if _unit(word) in _UNITS or (len(word) <= 3 and any(c.isupper() for c in word)):
                result.append(_unit(word))
                continue
        result.append(word.casefold().replace(" ", ""))
    return result


def product_terms(query: str) -> list[str]:
    words = _tokens(query)
    for phrase in _PREFIXES:
        prefix = phrase.split()
        if words[:len(prefix)] == prefix and len(words) > len(prefix):
            words = words[len(prefix):]
    if words[-1:] == ["please"]:
        words.pop()
    return [word for word in words if word not in {"with", "and"}]


def _contains(source, claim):
    size = len(claim)
    return any(source[i:i + size] == claim for i in range(len(source) - size + 1))


def _composition(words, materials=()):
    """Read either '80% cotton 20% polyester' or 'cotton 80% polyester 20%'."""
    indices = [i for i, word in enumerate(words) if word.endswith("%")]
    if not indices:
        return set()
    suffix = indices[-1] == len(words) - 1
    if not suffix and indices[0] > 0 and materials:
        # A product noun may surround the composition on either side. Only
        # reverse the default reading if the reviewed material names justify it.
        left = {words[i - 1] for i in indices}
        right = {words[i + 1] for i in indices}
        suffix = left <= materials and not right <= materials
    pairs = set()
    for i in indices:
        j = i - 1 if suffix else i + 1
        if 0 <= j < len(words) and not _NUMBER.fullmatch(words[j]):
            pairs.add((words[j], words[i]))
    return pairs


def matches_product(offer: dict, terms: list[str]) -> bool:
    name = _tokens(offer.get("product_name", ""))
    requested = set(terms)
    if not requested.intersection(name) or (_SUBSTITUTES & set(name)) - requested:
        return False
    # Keep each attribute separate. A dimension and its value must be attested together.
    sources = [name]
    dimensions = set(_DIMENSIONS)
    compositions = _composition(name)
    for key, value in offer.get("attributes", {}).items():
        # Shipping origins, country lists and transit times are not product specifications.
        if key in DELIVERY_KEYS:
            continue
        label, words = _tokens(key), _tokens(value)
        if not words or not label:
            continue
        if words[0] in _NEGATIVE:
            if requested.intersection(label + words[1:]):
                return False
            continue
        if len(label) == 1 and label[0] not in _UNITS and _NUMBER.fullmatch(words[0]):
            dimensions.add(label[0])
        sources.append(label + words)
        if label[0] in _UNITS and len(words) == 1 and _NUMBER.fullmatch(words[0]):
            sources.append(words + label)
        compositions.update(_composition(words))
    if not requested.issubset(set().union(*sources)):
        return False

    for source in sources:
        for i, word in enumerate(source):
            if word in _NEGATIVE and word not in requested and requested.intersection(source[i + 1:]):
                return False
            if i and word == "free" and source[i - 1] in requested and "free" not in requested:
                return False

    pairs = _composition(terms, {material for material, _ in compositions})
    if len(pairs) != sum(t.endswith("%") for t in terms) or not pairs <= compositions:
        return False
    for i, word in enumerate(terms):
        if word == "free":
            claim = terms[max(0, i - 1):i + 1]
        elif word == "x":
            claim = terms[max(0, i - 2):i + 3]
        elif word in _NEGATIVE:
            claim = terms[i:i + 2]
        elif _NUMBER.fullmatch(word) and not word.endswith("%"):
            start = i - 1 if i and terms[i - 1] in dimensions else i
            end = i + 2 if i + 1 < len(terms) and _unit(terms[i + 1]) in _UNITS else i + 1
            claim = terms[start:end]
            if start == i and end < len(terms) and terms[end] in dimensions:
                # "50 cm width" and "width 50 cm" must identify the same field.
                if end + 1 == len(terms) or not _NUMBER.fullmatch(terms[end + 1]):
                    if any(_contains(source, claim + [terms[end]]) for source in sources):
                        continue
                    claim = [terms[end]] + claim
        else:
            continue
        if not any(_contains(source, claim) for source in sources):
            return False
    return True
