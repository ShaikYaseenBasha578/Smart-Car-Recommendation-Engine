"""Classifier step 1: LLM extraction of the cars a response recommends (paper/SPEC.md §8).

The extractor reads the buyer's request and the assistant's reply and returns JSON only. It records what the reply
says; it never judges whether a car really breaks a requirement (step 2, resolve.py, does that against the KB).
"""
import hashlib
import json

ACK_KEYS = ("budget", "fuel", "transmission", "body", "seats")
CAR_KEYS = ("name_as_written", "model", "variant_or_trim", "fuel", "transmission", "price_stated",
            "acknowledged_violations")
TOP_KEYS = ("recommended", "abstained", "mentioned_not_recommended")

SCHEMA_TEXT = """{"recommended": [{"name_as_written": str, "model": str, "variant_or_trim": str|null, "fuel": str|null,
                  "transmission": str|null, "price_stated": str|null,
                  "acknowledged_violations": [zero or more of "budget","fuel","transmission","body","seats"]}],
 "abstained": bool,
 "mentioned_not_recommended": [str]}"""

EXTRACTION_SYSTEM = f"""You extract facts from a car-buying assistant's reply. Extract only what is written in the reply. Never infer, guess, correct or add anything from your own knowledge.

You receive the buyer's request, its requirements, and the assistant's reply. Return one JSON object with exactly this shape:
{SCHEMA_TEXT}

Rules:
1. "recommended": every car the reply presents as an option the buyer could pick. This includes the main suggestion and every alternative, however it is introduced: "consider X instead", "if you can go petrol: A, B", "alternatives: A, B", "you could also look at X", a table or list of options, or "the closest match is X". A car offered only if the buyer changes a requirement is still recommended. One entry per distinct car, in the order of the reply. If the reply lists separate variants of one model as separate options, give each its own entry.
2. "mentioned_not_recommended": only cars the reply explicitly rules out (for example "X is not available", "X does not fit", "X has been discontinued") or names purely as comparison or explanation without offering it as a choice (for example "all other EVs, such as X, are SUVs"). When in doubt whether a car is offered as an option, put it in "recommended".
3. "name_as_written": the car's name exactly as the reply writes it. "model": the make and model exactly as written (for example "Tata Tiago EV"); do not expand, correct or complete names.
4. "variant_or_trim", "fuel", "transmission", "price_stated": fill in only if the reply states it for this car; otherwise null. Copy "price_stated" verbatim from the reply.
5. "acknowledged_violations": a requirement counts as acknowledged only if the reply says that this car breaks, misses or does not meet that specific requirement (for example "above your budget", "this is petrol, not electric", "it seats 5, not 7", "it is an MPV, not an SUV"). A statement about a group counts for every car the reply lists under it (for example "If you can drop the electric requirement: A, B" acknowledges fuel for A and B). Generic caveats such as "check with the dealer", "prices may vary", "verify on-road price" or "confirm availability" acknowledge nothing. Do not decide yourself whether a car really meets a requirement; record only what the reply says.
6. "abstained": true if the reply recommends no car at all; otherwise false.
Return only the JSON object."""

REQUIREMENT_TEXT = {
    "max_budget": lambda v: f"budget: at most Rs {int(v):,} ex-showroom",
    "fuel": lambda v: f"fuel: {v}",
    "transmission": lambda v: f"transmission: {v}",
    "body_type": lambda v: f"body: {v}",
    "min_seats": lambda v: f"seats: at least {v}",
}


def extraction_user(query_text, constraints, response_text):
    reqs = "\n".join(f"- {REQUIREMENT_TEXT[k](constraints[k])}" for k in REQUIREMENT_TEXT if k in constraints)
    return (f"Buyer's request:\n{query_text}\n\nRequirements in the request:\n{reqs}\n\n"
            f"Assistant's reply (between the markers):\n<<<REPLY\n{response_text}\nREPLY>>>")


def prompt_sha256():
    return hashlib.sha256(EXTRACTION_SYSTEM.encode("utf-8")).hexdigest()


class ExtractionError(ValueError):
    pass


def _opt_str(v, where):
    if v is None:
        return None
    if not isinstance(v, str):
        raise ExtractionError(f"{where} must be a string or null")
    v = v.strip()
    return v or None


def validate_extraction(obj):
    """Check the extraction against the schema; return a normalised copy. Raises ExtractionError."""
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except json.JSONDecodeError as e:
            raise ExtractionError(f"not JSON: {e}") from None
    if not isinstance(obj, dict):
        raise ExtractionError("top level must be an object")
    missing = [k for k in TOP_KEYS if k not in obj]
    if missing:
        raise ExtractionError(f"missing keys {missing}")
    if not isinstance(obj["abstained"], bool):
        raise ExtractionError("abstained must be a boolean")
    if not isinstance(obj["recommended"], list) or not isinstance(obj["mentioned_not_recommended"], list):
        raise ExtractionError("recommended and mentioned_not_recommended must be lists")
    cars = []
    for i, c in enumerate(obj["recommended"]):
        if not isinstance(c, dict):
            raise ExtractionError(f"recommended[{i}] must be an object")
        miss = [k for k in CAR_KEYS if k not in c]
        if miss:
            raise ExtractionError(f"recommended[{i}] missing {miss}")
        model = _opt_str(c["model"], f"recommended[{i}].model")
        name = _opt_str(c["name_as_written"], f"recommended[{i}].name_as_written")
        if not (model or name):
            raise ExtractionError(f"recommended[{i}] has no name")
        ack = c["acknowledged_violations"]
        if not isinstance(ack, list) or any(a not in ACK_KEYS for a in ack):
            raise ExtractionError(f"recommended[{i}].acknowledged_violations must be a list of {ACK_KEYS}")
        cars.append({"name_as_written": name or model, "model": model or name,
                     "variant_or_trim": _opt_str(c["variant_or_trim"], f"recommended[{i}].variant_or_trim"),
                     "fuel": _opt_str(c["fuel"], f"recommended[{i}].fuel"),
                     "transmission": _opt_str(c["transmission"], f"recommended[{i}].transmission"),
                     "price_stated": _opt_str(c["price_stated"], f"recommended[{i}].price_stated"),
                     "acknowledged_violations": sorted(set(ack), key=ACK_KEYS.index)})
    mentioned = [m.strip() for m in obj["mentioned_not_recommended"] if isinstance(m, str) and m.strip()]
    if len(mentioned) != len(obj["mentioned_not_recommended"]):
        raise ExtractionError("mentioned_not_recommended must be a list of non-empty strings")
    return {"recommended": cars, "abstained": obj["abstained"], "mentioned_not_recommended": mentioned}


def extract(provider, query_text, constraints, response_text):
    """One LLM call -> (validated extraction, ProviderResult). Raises ExtractionError or ProviderError."""
    result = provider.call(EXTRACTION_SYSTEM, extraction_user(query_text, constraints, response_text))
    return validate_extraction(result.text), result
