"""Evaluation metrics, free of Django so they can be unit-tested and reused.

Retrieval is scored against gold evidence (binary relevance per retrieved
chunk), classification against gold verdicts. Every headline number can be
given a bootstrap confidence interval, because the eval sets are small enough
that a point estimate on its own invites over-reading.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from typing import Any

VERDICTS = ("supported", "contradicted", "insufficient_evidence")


# --- retrieval ----------------------------------------------------------------


def _dcg(relevance: Sequence[bool]) -> float:
    return sum(1.0 / math.log2(i + 2) for i, rel in enumerate(relevance) if rel)


def retrieval_scores(relevance: Sequence[bool], n_relevant: int, ks: Sequence[int]) -> dict[str, float]:
    """Per-claim retrieval scores.

    Args:
        relevance: whether each retrieved chunk, in rank order, is relevant
        n_relevant: how many relevant chunks exist in the searchable corpus
        ks: cut-offs to report

    Returns:
        success@k (any relevant chunk in the top k), recall@k, MRR, nDCG@k
    """
    scores: dict[str, float] = {}
    first = next((i for i, rel in enumerate(relevance) if rel), None)
    scores["mrr"] = 0.0 if first is None else 1.0 / (first + 1)

    for k in ks:
        top = list(relevance[:k])
        hits = sum(top)
        scores[f"success@{k}"] = 1.0 if hits else 0.0
        scores[f"recall@{k}"] = hits / n_relevant if n_relevant else 0.0
        ideal = _dcg([True] * min(n_relevant, k))
        scores[f"ndcg@{k}"] = _dcg(top) / ideal if ideal else 0.0
    return scores


def mean_scores(per_claim: Sequence[dict[str, float]]) -> dict[str, float]:
    if not per_claim:
        return {}
    keys = per_claim[0].keys()
    return {k: sum(s[k] for s in per_claim) / len(per_claim) for k in keys}


# --- classification -------------------------------------------------------------


def classification_scores(gold: Sequence[str], pred: Sequence[str]) -> dict[str, Any]:
    """Accuracy, macro-F1, per-class P/R/F1 and a confusion matrix.

    Macro-F1 averages over the three verdicts, so a classifier that collapses
    everything to one class cannot hide behind a skewed label distribution.
    """
    if len(gold) != len(pred):
        raise ValueError("gold and pred differ in length")
    n = len(gold)
    confusion = {g: {p: 0 for p in VERDICTS} for g in VERDICTS}
    for g, p in zip(gold, pred):
        confusion[g][p if p in VERDICTS else "insufficient_evidence"] += 1

    per_class = {}
    for v in VERDICTS:
        tp = confusion[v][v]
        fp = sum(confusion[g][v] for g in VERDICTS if g != v)
        fn = sum(confusion[v][p] for p in VERDICTS if p != v)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[v] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}

    present = [v for v in VERDICTS if per_class[v]["support"]]
    return {
        "n": n,
        "accuracy": sum(g == p for g, p in zip(gold, pred)) / n if n else 0.0,
        "macro_f1": sum(per_class[v]["f1"] for v in present) / len(present) if present else 0.0,
        "per_class": per_class,
        "confusion": confusion,
    }


def macro_f1(gold: Sequence[str], pred: Sequence[str]) -> float:
    return classification_scores(gold, pred)["macro_f1"]


# --- uncertainty and latency ----------------------------------------------------


def bootstrap_ci(
    n: int,
    statistic: Callable[[list[int]], float],
    *,
    resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap interval for a statistic over n paired items.

    ``statistic`` receives a list of resampled indices, so metrics that need
    the whole sample at once (macro-F1) are handled the same way as means.
    """
    if n == 0:
        return (0.0, 0.0)
    rng = random.Random(seed)
    values = sorted(statistic([rng.randrange(n) for _ in range(n)]) for _ in range(resamples))
    lo = values[int((alpha / 2) * resamples)]
    hi = values[min(resamples - 1, int((1 - alpha / 2) * resamples))]
    return (lo, hi)


def mean_ci(values: Sequence[float], **kwargs: Any) -> tuple[float, float]:
    return bootstrap_ci(len(values), lambda idx: sum(values[i] for i in idx) / len(idx), **kwargs)


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)
