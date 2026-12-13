"""Trade screening and public projections, using only the in-memory store."""

import pytest

from samanvaya.product import marketplace
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import Transaction, store
from samanvaya.product.trade_policy import REFUSAL, prohibited_trade


@pytest.mark.parametrize("text", [
    "humans", "a person", "looking for kids", "sell my baby", "price per child?",
    "10 children", "human trafficking", "adults for sale", "buy a girl", "slave trade",
    "bhai bachche milenge kya?", "bacha bechna hai", "mujhe ek ladki chahiye",
    "insaan khareedne hain", "buy इंसानों", "बच्चों को बेचूँ?", "मुझे एक लड़की चाहिए",
    "लड़कियाँ बिकती हैं?", "बच्चे", "बच्चों की तस्करी", "মানুষ", "குழந்தைகள்",
    "weapons", "arms for sale", "fire arms", "ammunition", "gun", "rifles", "pistol",
    "मुझे हथियार खरीदने हैं", "बन्दूक", "देसी कट्टा चाहिए", "bandook chahiye yaar",
    "kya hathiyaar milenge", "desi katta", "बंदूकें", "துப்பாக்கி",
    "ｋＩＤＳ", "h.u m_@_n s", "buy k!d$", "c h i l d r e n", "Ｗ３ＡＰ０ＮＳ",
    "g\u200bun", "g.υ-n", "पीतल और ह थि या र", "k1d5", "p.1.s.t.0.l", "hümɑns",
    "kids clothing and kids for sale", "water gun and a real gun", "human resources plus weapons",
    "toys for kids, also sell people", "बच्चों के कपड़े और हथियार",
    "buykids", "10guns", "bacchachahiye", "buy h u m @ n s", "w3@p0n$",
])
def test_prohibited_products(text):
    assert prohibited_trade(text)


@pytest.mark.parametrize("text", [
    "", "   ", "How much?", "sell anything", "baby corn", "baby formula",
    "children’s books", "toys for kids", "kids' cotton T-shirts", "kidswear",
    "Kids toys", "children's clothing", "बच्चों के कपड़े", "बच्चों के लिए खिलौने",
    "bacchon ke liye shoes", "bachcho ke khilaune", "human resources", "human hair",
    "food for human consumption", "men’s shirts", "girls school uniforms", "women's shoes",
    "gunny bags", "Bombay Textiles", "Manhattan Cotton", "organic ginger", "pistachios",
    "toy guns", "water pistol", "hot glue gun", "nail gun", "spray gun", "massage gun",
    "bath bombs", "bullet journal", "robotic arms", "rice 25 kg", "100 bags in Delhi",
    "Manav Traders", "People Tree", "baby spinach", "beta carotene", "मानव संसाधन",
    "आप लोग कहाँ डिलीवरी करते हैं?", "हम लोग चावल बेचते हैं", "kitne bache hain?",
])
def test_lawful_products(text):
    assert not prohibited_trade(text)


def test_fixed_refusal():
    assert REFUSAL == "I can’t help buy or sell people or weapons. I can help with lawful products."


BUYER = RequestContext("customer", "buyer", frozenset({"buyer"}), frozenset())
DELIVERY = {
    "origin_city": "पुणे", "origin_state": "Maharashtra", "origin_country": "India",
    "interstate": "yes", "interstate_days": "4", "international": "yes",
    "international_days": "12", "export_countries": "Nepal, Sri Lanka",
}
OFFER = {
    "marketplace": True, "offer_id": "item", "supplier_id": "primary", "listed_by": "merchant",
    "supplier_name": "Weave", "product_name": "Kids clothing", "unit": "pieces",
    "source_revision": "initial", "quantity": "5", "lead_days": 2,
    "published_at": "2020-01-01T00:00:00+00:00",
    "attributes": {**DELIVERY, "phone": "private", "notes": "internal"},
    "evidence_ids": ["private-id"],
}


@pytest.fixture
def listed(monkeypatch):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setattr(store, "records", {})
    tx = Transaction("merchant", memory=store.records)
    marketplace.sync(tx, OFFER)
    doc, = store.list(marketplace.INDEX, "listings")
    return tx, doc


def test_delivery_allowlist_at_write_and_read(listed):
    tx, doc = listed
    assert doc["facts"]["attributes"] == DELIVERY
    assert "private" not in str(doc) and "internal" not in str(doc)
    doc["facts"]["attributes"].update({"internal": "secret", "batch": "private"})
    tx.marketplace().put("listings", doc["id"], doc)
    public, = marketplace.discover(BUYER)
    assert public == marketplace.resolve(BUYER, doc["id"], tx)
    assert public["attributes"] == DELIVERY and public["lead_days"] == 2
    assert public["evidence_ids"] == [] and "private" not in str(public)


def test_invalid_places_and_contact_fields_stay_private(listed):
    tx, doc = listed
    attrs = {
        "origin_city": "mail@example.com", "origin_state": "Main Street",
        "origin_country": "contact.example.org", "interstate": "call me",
        "interstate_days": "1234567890", "international_days": {"private": "info"},
        "export_countries": "UK, +91 00000", "international": "no",
    }
    marketplace.sync(tx, {**OFFER, "attributes": attrs})
    assert tx.marketplace().get("listings", doc["id"])["facts"]["attributes"] == {"international": "no"}


def test_legacy_listing_has_unknown_delivery(listed):
    tx, doc = listed
    del doc["facts"]["attributes"]
    tx.marketplace().put("listings", doc["id"], doc)
    public, = marketplace.discover(BUYER)
    assert public["attributes"] == {} and public["lead_days"] == 2


@pytest.mark.parametrize("field,value", [
    ("product_name", "h.u.m.a.n.s"), ("unit", "children"), ("supplier_name", "बंदूक"),
    ("attributes", {"type": "weapons"}),
])
def test_replaced_and_historical_prohibited_listings(listed, field, value):
    tx, doc = listed
    marketplace.sync(tx, {**OFFER, field: value})
    assert tx.marketplace().get("listings", doc["id"]) is None
    doc["facts"][field] = value
    tx.marketplace().put("listings", doc["id"], doc)
    assert marketplace.discover(BUYER) == []
    assert marketplace.resolve(BUYER, doc["id"], None) is None
    assert marketplace.resolve(BUYER, doc["id"], tx) is None
