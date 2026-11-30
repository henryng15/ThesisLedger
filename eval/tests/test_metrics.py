"""Metric definitions are easy to get subtly wrong; pin them with small cases."""

import pytest

from eval import metrics


def test_retrieval_scores_first_hit_at_rank_two():
    s = metrics.retrieval_scores([False, True, False, True, False], n_relevant=3, ks=[1, 5])

    assert s["mrr"] == pytest.approx(0.5)
    assert s["success@1"] == 0.0
    assert s["success@5"] == 1.0
    assert s["recall@5"] == pytest.approx(2 / 3)
    # dcg = 1/log2(3) + 1/log2(5); ideal = 1 + 1/log2(3) + 1/log2(4)
    expected = (1 / 1.5849625 + 1 / 2.3219281) / (1 + 1 / 1.5849625 + 0.5)
    assert s["ndcg@5"] == pytest.approx(expected, rel=1e-6)


def test_retrieval_scores_with_no_relevant_retrieved():
    s = metrics.retrieval_scores([False] * 5, n_relevant=2, ks=[5])

    assert s == {"mrr": 0.0, "success@5": 0.0, "recall@5": 0.0, "ndcg@5": 0.0}


def test_classification_scores_collapsed_classifier_gets_low_macro_f1():
    gold = ["supported", "contradicted", "insufficient_evidence"] * 2
    pred = ["insufficient_evidence"] * 6

    s = metrics.classification_scores(gold, pred)

    assert s["accuracy"] == pytest.approx(1 / 3)
    assert s["per_class"]["insufficient_evidence"]["recall"] == 1.0
    assert s["per_class"]["supported"]["f1"] == 0.0
    assert s["macro_f1"] == pytest.approx((0 + 0 + 0.5) / 3)
    assert s["confusion"]["supported"]["insufficient_evidence"] == 2


def test_unknown_prediction_counts_as_insufficient():
    s = metrics.classification_scores(["supported"], ["error"])

    assert s["confusion"]["supported"]["insufficient_evidence"] == 1


def test_bootstrap_ci_brackets_the_mean_and_is_deterministic():
    values = [1.0] * 6 + [0.0] * 9  # 40%, like 6 of 15

    lo, hi = metrics.mean_ci(values, seed=1)

    assert lo < 0.4 < hi
    assert metrics.mean_ci(values, seed=1) == (lo, hi)
    assert hi - lo > 0.3  # 15 items cannot pin accuracy down


def test_percentile_interpolates():
    assert metrics.percentile([1, 2, 3, 4], 50) == pytest.approx(2.5)
    assert metrics.percentile([5], 95) == 5


# --- dataset helpers -----------------------------------------------------------

from eval import dataset  # noqa: E402


def _claim(i, label):
    return dataset.EvalClaim(
        claim_id=f"c{i}", ticker="AAPL", text="t", label=label, source="xbrl", split="test"
    )


def test_relevance_matches_across_table_newlines_and_needs_every_pattern():
    chunk = "Total net sales\n$\n416,161 \n6 \n%\n$\n391,035"

    assert dataset.is_relevant(chunk, ["416,161"])
    assert dataset.is_relevant(chunk, ["416,161", "391,035"])
    assert not dataset.is_relevant(chunk, ["416,161", "383,285"])
    assert not dataset.is_relevant(chunk, [])


def test_unknown_label_is_rejected():
    with pytest.raises(ValueError):
        _claim(0, "maybe")


def test_stratified_sample_keeps_label_mix_and_is_deterministic():
    claims = [_claim(i, "supported") for i in range(60)] + [
        _claim(100 + i, "insufficient_evidence") for i in range(30)
    ]

    sample = dataset.stratified_sample(claims, 30, seed=3)

    labels = [c.label for c in sample]
    assert labels.count("supported") == 20
    assert labels.count("insufficient_evidence") == 10
    assert sample == dataset.stratified_sample(claims, 30, seed=3)
