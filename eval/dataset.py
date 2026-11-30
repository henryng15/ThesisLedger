"""Eval dataset schema, loading and gold-evidence matching.

Claims are stored as JSONL, one object per line:

    {"claim_id": "...", "ticker": "AAPL", "text": "...",
     "label": "supported|contradicted|insufficient_evidence",
     "evidence_patterns": ["416,161"], "source": "xbrl|text|human",
     "split": "train|dev|test", "claim_type": "...", "meta": {...}}

Gold evidence is a set of strings that a relevant passage must contain, not a
list of chunk ids. Chunk ids change every time the corpus is re-chunked; the
text of the filing does not, so these labels survive a new chunker.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from eval.metrics import VERDICTS

DATASET_DIR = Path(__file__).resolve().parent / "datasets"
SPLITS_FILE = DATASET_DIR / "splits.json"


@dataclass
class EvalClaim:
    claim_id: str
    ticker: str
    text: str
    label: str
    source: str
    split: str
    evidence_patterns: list[str] = field(default_factory=list)
    claim_type: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.label not in VERDICTS:
            raise ValueError(f"{self.claim_id}: unknown label {self.label!r}")

    @property
    def has_gold_evidence(self) -> bool:
        return bool(self.evidence_patterns)


def normalize(text: str) -> str:
    """Collapse whitespace; table cells come out of the HTML one per line."""
    return " ".join(text.split())


def is_relevant(chunk_text: str, patterns: Sequence[str]) -> bool:
    """A chunk is relevant when it contains every gold pattern.

    Comparison claims carry two values and need a passage showing both.
    """
    haystack = normalize(chunk_text)
    return bool(patterns) and all(normalize(p) in haystack for p in patterns)


def load_splits() -> dict[str, str]:
    return json.loads(SPLITS_FILE.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[EvalClaim]:
    claims = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            claims.append(EvalClaim(**json.loads(line)))
        except (TypeError, ValueError) as e:
            raise ValueError(f"{path}:{line_no}: {e}") from e
    return claims


def write_jsonl(path: Path, claims: Iterable[EvalClaim]) -> int:
    rows = [json.dumps(asdict(c), ensure_ascii=False) for c in claims]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return len(rows)


def load_claims(
    paths: Sequence[Path],
    *,
    splits: Sequence[str] | None = None,
    sources: Sequence[str] | None = None,
    tickers: Sequence[str] | None = None,
) -> list[EvalClaim]:
    claims: list[EvalClaim] = []
    for path in paths:
        claims.extend(read_jsonl(path))

    seen: set[str] = set()
    for c in claims:
        if c.claim_id in seen:
            raise ValueError(f"duplicate claim_id {c.claim_id}")
        seen.add(c.claim_id)

    upper = {t.upper() for t in tickers} if tickers else None
    return [
        c
        for c in claims
        if (splits is None or c.split in splits)
        and (sources is None or c.source in sources)
        and (upper is None or c.ticker.upper() in upper)
    ]


def stratified_sample(claims: Sequence[EvalClaim], n: int, seed: int = 0) -> list[EvalClaim]:
    """Take about n claims with the label mix preserved, deterministically.

    For the slow LLM stages a full run takes hours on CPU; a stratified sample
    keeps per-class numbers meaningful at a fraction of the cost.
    """
    if n >= len(claims):
        return list(claims)
    by_label: dict[str, list[EvalClaim]] = defaultdict(list)
    for c in claims:
        by_label[c.label].append(c)
    rng = random.Random(seed)
    picked: list[EvalClaim] = []
    for label in VERDICTS:
        group = sorted(by_label.get(label, []), key=lambda c: c.claim_id)
        take = round(n * len(group) / len(claims))
        picked.extend(rng.sample(group, min(take, len(group))))
    return sorted(picked, key=lambda c: c.claim_id)


HUMAN_CLAIMS_FILE = Path(__file__).resolve().parent / "claims.json"


def load_human_claims(path: Path = HUMAN_CLAIMS_FILE) -> list[EvalClaim]:
    """The hand-written claims in claims.json, as test-split EvalClaims.

    They carry verdict labels but no gold evidence strings, so they count
    towards verification metrics only, never retrieval.
    """
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    claims = []
    for thesis in data.get("thesis_claims", []):
        for c in thesis["claims"]:
            claims.append(EvalClaim(
                claim_id=c["claim_id"], ticker=thesis["ticker"], text=c["text"],
                label=c["expected_verdict"], source="human", split="test",
                claim_type=c.get("evidence_type", ""), meta={"thesis_id": thesis["thesis_id"]},
            ))
    return claims
