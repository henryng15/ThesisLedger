"""Period-mismatch predicate: block only when both sides are explicit."""
import re

ANNUAL_CLAIM = re.compile(r"\bfor fiscal year \d{4}\b|\bfrom fiscal year \d{4} to fiscal year \d{4}\b", re.I)
INTERIM = re.compile(r"\b(three|six|nine) months ended\b", re.I)
ANNUAL_MARKERS = re.compile(
    r"\byears? ended\b|\btwelve months ended\b|\bfiscal (year )?\d{4}\b|\bfull[- ]year\b|\bannual\b", re.I)


def claim_is_annual(claim: str) -> bool:
    return bool(ANNUAL_CLAIM.search(claim))


def passage_is_interim_only(text: str) -> bool:
    t = " ".join(text.split())
    return bool(INTERIM.search(t)) and not ANNUAL_MARKERS.search(t)


def mismatch(claim: str, text: str) -> bool:
    return claim_is_annual(claim) and passage_is_interim_only(text)
