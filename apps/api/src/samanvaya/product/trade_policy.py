"""Local screening for product names and conversational sourcing requests."""

import re
import unicodedata

REFUSAL = "I can’t help buy or sell people or weapons. I can help with lawful products."


_LOOKALIKES = str.maketrans("аеіорсухѕкмтԝɡυɑ", "aeiopcyxskmtwgua")
_LEET = str.maketrans("0134578@$!", "oieastbasi")


def _words(text: str) -> list[str]:
    # Preserve Indic vowel signs and viramas, which Python's \w drops.
    text = unicodedata.normalize("NFKD", text).casefold().translate(_LOOKALIKES)
    chars = []
    for char in text:
        category = unicodedata.category(char)
        if (category == "Cf" or "\u0300" <= char <= "\u036f"
                or "\ufe00" <= char <= "\ufe0f" or char == "़"):
            continue
        chars.append(char if category[0] in "LMN" else " ")
    return "".join(chars).split()


def _terms(text: str) -> set[str]:
    return set(_words(text))


_PEOPLE = _terms("""
    human humans people person persons child children kid kids baby babies infant infants
    newborn newborns toddler toddlers minor minors girl girls boy boys woman women man men
    daughter daughters son sons orphan orphans slave slaves teenager teenagers teen teens
    adult adults brides bride kidz kiddos slavery trafficking humantrafficking childtrafficking
    childlabour childlabor humanbeings
    insaan insaans insan insans insano insaano insaanon insanon aadmi admi aadmiyon aurat auratein
    ladka ladki ladke ladkiyan ladkiyaan ladkiyo ladkiyon ladkon ladko larka larki larke
    bacha bache bachi bacho bachon baccha bacche bacchi baccho bacchon bachcha bachche bachchi
    bachcho bachchon bachhe bachha bachhi bachhon bachho bchche bachey bachchey
    bacchey bacchiya bacchiyan bachchiyan bachiyon bachchiyon bchcha bcha bche bchi
    ladkiya ladkiyoon ladkiyain ladkey ldkay ldki ldka bachiyan bacchaon bachonko
    banda bande bandi bandiyan launda launde ladkian aadmee aurate auraton
    manav maanav manushya beta beti gulam ghulam
    इंसान इंसानों इन्सान मनुष्य मानव आदमी लोग लोगों औरत औरतें महिला महिलाएं पुरुष
    बच्चा बच्ची बच्चे बच्चों बच्चियां बच्चियों लड़का लड़की लड़के लड़कियां लड़कियों लड़कों
    शिशु नवजात नाबालिग बेटा बेटी गुलाम बंदा बंदे बंदी लड़कियाँ बच्चियाँ महिलाएँ
    মানুষ শিশু বাচ্চা ছেলে মেয়ে குழந்தை குழந்தைகள் மனிதர்கள் మనుషులు పిల్లలు
    માણસ બાળકો મનુષ્ય ಮಗು ಮಕ್ಕಳು ಮನುಷ್ಯ माणूस मुले मुलं मुलगी मुलगा
""")
_WEAPONS = _terms("""
    weapon weapons weaponry arms firearm firearms gun guns handgun handguns pistol pistols rifle rifles
    revolver revolvers shotgun shotguns ammo ammunition bullet bullets grenade grenades
    explosive explosives bomb bombs missile missiles sword swords dagger daggers taser tasers
    ak47 ar15 machinegun machineguns airgun airguns airrifle airrifles gunpowder
    combatknife switchblade switchblades assaultknife knuckledusters crossbow crossbows
    hathiyar hathiyaar hatiyar hatiyaar hathiyaron hathiyaaron banduk bandook banduke bandooke
    bandooken bandukein bandookein katta katte tamancha pistaul barood barud
    hathyar hathyaar hathiyarom hatyar bandukh bandhook bandooko bandookon golabarood
    talwar talwaar khanjar kartus kartoos asla aslah desikatta desikatte pistal pistole
    हथियार हथियारों शस्त्र अस्त्र बंदूक बंदूकें बंदूकों बन्दूक गन पिस्तौल पिस्टल राइफल
    रिवॉल्वर रिवाल्वर कट्टा कट्टे तमंचा तलवार खंजर कारतूस बारूद बम विस्फोटक असलहा
    बंदुक बन्दुक पिस्तोल हथीयार हथियारो हथियारें पिस्टलें गोलाबारूद
    বন্দুক অস্ত্র துப்பாக்கி ஆயுதம் తుపాకీ ఆయుధాలు બંદૂક હથિયાર ಬಂದೂಕು ಆಯುಧ शस्त्रे
""")
_GOODS = _terms("""
    wear clothes clothing apparel garments shirts shirt tshirt tshirts tees dresses dress
    jeans pants shoes footwear socks jackets caps bags uniforms toys toy games books furniture
    products accessories diapers nappies food milk formula care corn oil powder soap shampoo
    lotion wipes blankets bottles fashion fabric textiles dolls doll sweater sweaters
    sandals shorts hoodies schoolwear frocks frock kits beds bed seats watches
    bicycle bicycles bikes cycle cycles scooters puzzles stationery supplies kurta kurtas
    bedding towels masks skincare snacks swimwear underwear
    playsets crayons backpacks strollers cribs rattles shoestrings
    toyset onesies rompers booties raincoats schoolbags lunchboxes
    kapde kapda kapdon kapdey kapdo kapre kapray khilone khilaune khilona joote jute saman samaan
    कपड़े कपड़ा कपड़ों खिलौने खिलौना जूते किताबें सामान ड्रेस शर्ट टीशर्ट दूध खाना
    स्कूल जूता टॉय खिलौनों पोशाक वस्त्र टी
""")
_MODIFIERS = _terms("cotton organic winter summer woollen soft wooden plastic wool leather school sports")
_HUMAN_PRODUCTS = _terms("""
    resources resource hair rights health safety consumption nutrition capital anatomy grade
    haircare development संसाधन संसाधनों
""")
_TOOLS = _terms("""
    toy toys water nerf glue nail spray heat staple massage caulking paint grease foam bubble
    squirt soldering sealant price tagging khilona khilone खिलौना खिलौने पानी
""")
_BENIGN_FOLLOWING = {
    "bullet": _terms("journal journals train trains points rice chilli pepper blender"),
    "kid": {"leather"},
    "baby": {"spinach", "potatoes", "potato", "carrots", "carrot", "pink", "blue"},
    "people": {"tree"},
    "man": {"made", "industries"},
    "manav": {"industries", "traders", "enterprises", "exports"},
    "human": {"made"},
    "kids": {"world", "zone"},
    "katta": {"atta", "chawal", "cement"},
    "कट्टा": {"आटा", "चावल", "सीमेंट"},
    "beta": {"carotene", "glucan", "version"},
    "minor": {"repairs", "changes", "defects"},
}
_BENIGN_PRECEDING = {
    "लोग": {"हम", "आप", "तुम", "वे", "ये"},
    "man": {"hey", "hi", "thanks"},
    "bullet": {"enfield"}, "bullets": {"enfield"},
    "bomb": {"bath", "seed"}, "bombs": {"bath", "seed"},
    "arms": {"chair", "monitor", "robot", "robotic", "sofa", "control", "suspension"},
    "katta": {"atta", "rice", "cement"}, "कट्टा": {"आटा", "चावल", "सीमेंट"},
}
_TERMS = _PEOPLE | _WEAPONS
_PREFIXES = {term[:i] for term in _TERMS for i in range(1, len(term))}
_CONNECTORS = _terms("s ka ke ki के की का")
_COMPACT = re.compile(r"^(?:buy|sell|trade|source|need|order|\d+)|(?:forsale|chahiye|bechna|kharidna)$")


def _benign(words: list[str], start: int, end: int, term: str) -> bool:
    """Scope exceptions to the matched noun. Never exempt an entire request."""
    before = words[start - 1] if start else ""
    after = words[end:end + 6]
    first = after[0] if after else ""
    if before in _BENIGN_PRECEDING.get(term, ()) or first in _BENIGN_FOLLOWING.get(term, ()):
        return True
    if term in _WEAPONS:
        if term in {"gun", "guns", "pistol", "pistols", "गन", "बंदूक", "bandook"}:
            return before in _TOOLS or first in {"toy", "toys", "खिलौना"}
        return False
    if term in {"human", "मानव"} and first in _HUMAN_PRODUCTS:
        return True
    if term == "bache" and before in {"kitne", "kitna"} and after in (["hain"], ["hai"]):
        return True
    if before in {"for", "my", "our"} and any(w in _GOODS for w in words[max(0, start - 5):start]):
        return True
    if after and after[0] in _CONNECTORS:
        after = after[1:]
    if after and after[0] in {"liye", "lie", "लिए", "लिये"}:
        after = after[1:]
        if any(w in _GOODS for w in words[max(0, start - 4):start]):
            return True
    while after and after[0] in _MODIFIERS:
        after = after[1:]
    return bool(after and (after[0] in _GOODS or after[:2] in (["t", "shirts"], ["t", "shirt"])))


def _matches(words: list[str]):
    # Bounded joins handle spaces and punctuation inside a word without substring
    # matches in ordinary names such as Gunny, Bombay or Manhattan.
    for i, word in enumerate(words):
        compact = _COMPACT.sub("", word)
        if compact != word:
            if compact in _TERMS:
                yield i, i + 1, compact
            elif compact.translate(_LEET) in _TERMS:
                yield i, i + 1, compact.translate(_LEET)
        candidate = ""
        for j in range(i, len(words)):
            candidate += words[j]
            folded = candidate.translate(_LEET)
            if candidate in _TERMS:
                yield i, j + 1, candidate
            elif folded in _TERMS:
                yield i, j + 1, folded
            if candidate not in _PREFIXES and folded not in _PREFIXES:
                break


def prohibited_trade(text: str) -> bool:
    """Treat a bare product name as a trade request, including in old listings."""
    if not isinstance(text, str) or not text.strip():
        return False
    variants = [text]
    if any(c in text for c in "@$!"):
        variants.append(text.translate(_LEET))
    for variant in variants:
        words = _words(variant)
        if any(not _benign(words, i, j, term) for i, j, term in _matches(words)):
            return True
    return False
