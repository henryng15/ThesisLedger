# Period gate · stopped

**Rule (variant A).** A passage cannot entail or contradict a claim when both sides are
explicit about mismatched periods:

- the claim names a fiscal year ("for fiscal year N", "from fiscal year A to fiscal year B"), and
- the passage is from a 10-Q, says "three/six/nine months ended", and carries no full-year
  marker (`years ended`, `twelve months ended`, `fiscal (year) N`, `full year`, `annual`).

A passage whose period is not stated is never blocked. The rule is in `periods.py`.
`sim_gate.py` recomputes every verdict from the logged passage scores, and asserts that
the ungated recomputation reproduces the report, so the numbers below are exact for
variant A. They are not an estimate.

**Criterion, set before the run, judged on dev + train:** fixed ≥ 3x broken, no class
F1 down more than 0.03, and no correct supported/contradicted verdict made wrong.

| split | macro-F1 base → gate | fixed | broken | role |
|---|---|---|---|---|
| dev (44) | 0.618 → 0.611 | 2 | 2 | selection |
| train (90) | 0.707 → 0.634 | 0 | 6 | selection (rule check) |
| test (100) | 0.615 → 0.695 | 10 | 1 | exploratory: already read |

**Decision: stopped.** It fails the criterion on dev and train. The test gain is not
evidence for it: the idea came from reading test errors, which is exactly the case where
a test number flatters.

**Manual check of every blocked passage (dev + train, 27 unique chunks).** None was
blocked wrongly. Each holds only three-, six- or nine-month figures. A few also carry
period-end balances (statements of equity, a debt maturity table), but the gate applies
only to fiscal-year flow claims, which those balances cannot support either.

**Why it broke correct verdicts.** All 8 broken claims (2 dev + 6 train) had been right
*on the label* while citing a quarterly table that does not hold the gold evidence. One
example: NVIDIA's Q1 FY2027 income statement "supporting" net income rising from FY2024
to FY2025. Blocking that passage leaves no evidence, so the verdict becomes
`insufficient_evidence` and is scored wrong. The gate does what it says. The verdict
metric does not reward it, because it scores a right label on wrong evidence as
correct. That is a property of the eval, worth fixing separately. It is not a reason to
pick the metric under which the gate wins after the fact.

**Not tried:** variant B (filtering at retrieval), which the plan reserved for the case
where A passed. A retrain with 10-Q neutral pairs is the root-cause fix for
interim-period contradictions. It would need a GPU job. It is left as a proposal.
