"""Read-only signposting to regulator tools. Never infer a supplier's legal status."""
from google.genai import types

from .trade_policy import REFUSAL, prohibited_trade

_TOOL = "explain_certification"
_FIELDS = {
    "country": "Country of business operation as explicitly stated. Never infer from language or currency.",
    "product": "The goods or service the question concerns.",
    "category": "Use food only for food for human consumption. Use rice for edible rice.",
    "activity": "Supplier's stated business activity. Do not guess.",
    "exporting": "Is this supplier exporting this product from the stated country?",
}
_ENUMS = {
    "category": ["rice", "food", "other_goods", "services", "unknown"],
    "activity": ["grower", "processor", "packer", "manufacturer", "retailer", "wholesaler", "other", "unknown"],
    "exporting": ["yes", "no", "unknown"],
}
_INTRO = ("A certificate shows that a business or product meets a standard. "
          "A licence gives permission to do a particular activity. Buyers may also ask for optional proof.")


def declaration():
    return types.FunctionDeclaration(
        name=_TOOL,
        description="Explain certificates and identify official next steps. No changes to any listing.",
        parameters=types.Schema(type="OBJECT", properties={
            key: types.Schema(type="STRING", description=label, enum=_ENUMS.get(key))
            for key, label in _FIELDS.items()
        }),
    )


def guidance(args: dict) -> dict:
    if (not isinstance(args, dict) or not args.keys() <= _FIELDS.keys()
            or any(not isinstance(v, str) or len(v) > 200 for v in args.values())
            or any(k in _ENUMS and v and v not in _ENUMS[k] for k, v in args.items())):
        raise ValueError("Check the business details.")
    if any(prohibited_trade(value) for value in args.values()):
        return {"status": "refused", "error": REFUSAL}
    country = args.get("country", "").casefold().strip()
    category = args.get("category")
    food = category in ("rice", "food")
    sources = []
    notes = [_INTRO]
    question = ""
    if country in ("", "unknown"):
        question = "Which country does your business operate in?"
    elif country not in ("india", "in", "ind", "भारत", "भारतवर्ष"):
        notes.append("I don't have a checked guide for that country. Confirm with your local business regulator.")
    else:
        if food:
            sources.append("foscos")
            notes.append("In India, use FSSAI’s FoSCoS eligibility checker with your business activity "
                         "to check food registration or licensing.")
            if category == "rice" and args.get("exporting") == "yes":
                sources.append("apeda")
                notes.append("For rice exports from India, also check APEDA’s rice export requirements "
                             "and destination rules.")
        elif category == "other_goods":
            sources.append("bis")
            notes.append("Check whether the exact product is on the Bureau of Indian Standards compulsory list.")
        sources.append("nsws")
        notes.append("India’s Know Your Approvals questionnaire can suggest further state and central approvals.")
        if not category or category == "unknown":
            question = "What do you sell?"
        elif args.get("activity", "unknown") in ("", "unknown"):
            question = ("Do you grow, process, pack or resell it?" if food else "What does your business do?")
        elif category == "rice" and args.get("exporting", "unknown") in ("", "unknown"):
            question = "Do you export the rice from India?"
    notes.append("Confirm with the issuing authority before selling. You can leave certification unknown here.")
    return {"status": "guidance", "summary": " ".join(notes), "sources": sources, "question": question}


async def explain(args, emit):
    async def update(agent, state, label):
        await emit(dict(type="activity", agent=agent, state=state, tool=_TOOL, label=label))

    await update("manager", "started", "Asking the evidence specialist for certification guidance")
    await update("evidence", "started", "Matching the product and region to official guides")
    try:
        result = guidance(args)
    except ValueError:
        await update("evidence", "failed", "Business details unclear")
        await update("manager", "failed", "Clarification needed")
        raise
    if result.get("error"):
        await update("evidence", "blocked", "Restricted trade")
        await update("manager", "blocked", "Guidance stopped")
        return result
    await emit({"type": "certification_help", "summary": result["summary"], "sources": result["sources"]})
    await update("evidence", "completed", "Official guides selected" if result["sources"] else "General guidance only")
    await update("manager", "completed", "Guidance ready. Listing unchanged.")
    return result
