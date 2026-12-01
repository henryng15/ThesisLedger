# Claim verifier

A fine-tuned NLI cross-encoder that decides whether a filing passage supports,
contradicts or is silent on a claim. It replaces the prompted LLM on the
verdict path: set `VERIFIER_BACKEND=nli`.

## Why

The LLM baseline (`llama3.2:3b`, top-5 passages, greedy) answers
`insufficient_evidence` for 96 of 100 test claims and is right on **none** of
the 60 XBRL claims that have gold evidence — including the 32 where the correct
table was already in its prompt. It never predicts `contradicted`. The failure
is reasoning over a retrieved passage, not retrieval and not citation
discipline, so a model trained on exactly that task is the fix.

A cross-encoder also removes two problems by construction:

- **The quote cannot be fabricated.** It is the window of the cited passage the
  model scores highest, copied out of the passage. The LLM path had to generate
  a quote and then be checked for verbatim-ness, and downgraded when it failed.
- **Abstention is a threshold, not a mood.** `insufficient_evidence` is what
  happens below `VERIFIER_ENTAIL_THRESHOLD` / `VERIFIER_CONTRADICT_THRESHOLD`,
  so the precision/coverage trade-off is a dial tuned on dev data.

## Data (`build_data.py`)

| Split | Pairs | entail / neutral / contradict | Companies |
|---|---|---|---|
| train | 5,924 | 1,773 / 2,488 / 1,663 | 19 |
| dev | 1,245 | 380 / 522 / 343 | 4 (PEP, CAT, ORCL, XOM) |

Claims come from the same XBRL generator as the eval set
(`eval/build_xbrl_claims.py`), over 10-Ks of 20 companies downloaded **only**
for training (`train_companies.txt`) plus the eval's own train/dev companies.
Passages are chunked by the app's chunker and normalised as at inference.

| Premise paired with the claim | Label | n |
|---|---|---|
| a chunk containing the claim's gold evidence | entailment / contradiction | 3,436 |
| the top-BM25 chunk that contains none of the claim's values | neutral | 2,192 |
| for a period claim, the chunk reporting that line item in a year the filing does cover | neutral | 296 |

The last two are the hard cases: on topic, often the same line item, and still
not evidence for *this* claim. Without them a model learns "mentions the
subject" rather than "states the fact".

**Companies in the eval test split (AAPL, V) are refused by the builder**, so
the verifier is never trained on a filing it is scored on. Splits come from
`eval/datasets/splits.json`.

## Training (`train.py`)

Starts from [`MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli`](https://huggingface.co/MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli)
(184M parameters, already MNLI+FEVER+ANLI) and adds the domain pairs upsampled
x2 plus 20k [VitaminC](https://huggingface.co/datasets/tals/vitaminc) pairs.
VitaminC is the point: its pairs differ by one edited detail, usually a number,
which is exactly the `contradicted` case the LLM never got right.

The script scores the base checkpoint zero-shot first, keeps the epoch with the
best dev macro-F1, exports both models to ONNX, quantizes to int8, and scores
each graph on dev so the cost of quantization is measured rather than assumed.

Run it on a GPU — never on the dev machine (see CLAUDE.md):

```bash
export RUNPOD_API_KEY=...
python scripts/runpod_job.py \
  --upload ml/__init__.py ml/verifier ml/data/verifier \
  --setup 'pip install -q --break-system-packages -c /tmp/torch.txt "transformers>=4.46,<5" "datasets<4" accelerate sentencepiece protobuf onnx onnxruntime huggingface_hub' \
  --cmd 'mkdir -p ml/artifacts && (python -u ml/verifier/train.py --smoke && python -u ml/verifier/train.py) 2>&1 | tee ml/artifacts/train.log' \
  --fetch ml/artifacts
```

Rebuild the data first with `python ml/verifier/build_data.py` if the corpus or
chunker changed.

## Inference (`backend/apps/rag/verifier.py`)

`onnxruntime` plus `tokenizers`, no torch, so the API image stays small. The
model loads once per process and is shared across claims. For each claim the
retrieved passages are scored in one batch, the verdict comes from the
strongest passage, and a second batch over that passage's windows picks the
quote.

Settings: `VERIFIER_MODEL_DIR`, `VERIFIER_ONNX_FILE` (`model_int8.onnx` by
default), `VERIFIER_MAX_LEN`, `VERIFIER_ENTAIL_THRESHOLD`,
`VERIFIER_CONTRADICT_THRESHOLD`, `VERIFIER_THREADS`.

## Evaluating

```bash
python eval/runner.py --stage verify --config eval/configs/nli_zeroshot.yaml --split dev
python eval/runner.py --stage verify --config eval/configs/nli_finetuned.yaml --split dev
python eval/tune_thresholds.py eval/reports/nli_finetuned__verify__dev.json   # pick thresholds
# then, once, with the chosen thresholds written into the config:
python eval/runner.py --stage e2e --config eval/configs/nli_finetuned.yaml --split test
```

Thresholds are tuned on dev; `tune_thresholds.py` refuses a test-split report.

## Results

Filled in from `ml/artifacts/verifier/metrics.json` and the eval reports once a
full run lands.
