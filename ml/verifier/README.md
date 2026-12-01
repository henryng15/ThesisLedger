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

Build the data first. It needs the filings on disk: the eval companies in
`data/raw/` and the 20 training-only companies in `ml/data/filings/`:

```bash
SEC_USER_AGENT="ThesisLedger/0.1 (you@example.com)" python scripts/download_filings.py \
    --tickers $(grep -v '^#' ml/verifier/train_companies.txt) --output-dir ml/data/filings
python ml/verifier/build_data.py
```

Rebuild it whenever the corpus or the chunker changes. The trained model is not
distributed (see the top-level README), so this is also how a fresh clone gets
one.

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

Trained on an A40 for 19.8 minutes (`scripts/runpod_job.py`, $0.69 of pod time).

**On gold-paired premises** (1,245 dev pairs, 4 companies held out of training):

| Model | Accuracy | Macro-F1 |
|---|---|---|
| DeBERTa-v3 NLI, zero-shot | 0.459 | 0.366 |
| **fine-tuned** | **0.873** | **0.862** |
| fine-tuned, ONNX fp32 | 0.868 | 0.853 |
| fine-tuned, ONNX int8 | 0.433 | 0.201 |

int8 dynamic quantization returns *identical* numbers for the base and
fine-tuned graphs, which is what a collapse to near-single-class output looks
like. DeBERTa-v3's disentangled attention is known to quantize badly. The fp32
graph is 190 MB, so it ships instead.

**Through the app's pipeline** (dense retrieval, top-5 passages, test split,
corpus `c1330`, `eval/reports/nli_finetuned__e2e__test__c1330.md`):

| | LLM (`llama3.2:3b`) | NLI fine-tuned |
|---|---|---|
| Accuracy | 0.340 [0.26, 0.44] | **0.720** [0.63, 0.81] |
| Macro-F1 | 0.227 [0.16, 0.30] | **0.717** [0.62, 0.80] |
| Latency per claim (CPU) | 171 s | **3.8 s** |
| Correct `contradicted` | 0 of 35 | 23 of 35 |

The gap between 0.862 on gold-paired premises and 0.717 through the pipeline is
retrieval: the cited chunk holds the gold evidence only 56% of the time.

Fixing most of that turned out not to move the verdict, though. Hybrid retrieval
lifts citation correctness to 0.826 and macro-F1 only to 0.727, so what remains
is the verifier abstaining with the right passage in hand - 16 of 100 claims.
Retrieval was wrong about *where* the evidence was far more often than about
whether the claim held. See [eval/README.md](../../eval/README.md) for the
retrieval ablation and the corpus the numbers belong to.

### Did it learn the task or the templates?

XBRL claims are generated from six sentence templates, and training and test
claims share them, so a high score could mean template memorisation. The 15
hand-written claims in `eval/claims.json` are the control - different wording,
written by a person:

| Claim source | n | Accuracy | Macro-F1 |
|---|---|---|---|
| hand-written | 15 | 0.867 | 0.861 |
| XBRL-generated | 85 | 0.694 | 0.688 |

(corpus `c1330`)

It scores **higher** on the hand-written claims, so the skill transfers past the
templates. The 15-claim sample is small, so treat the exact figure loosely; what
matters is the absence of a drop.

### By claim type

| Claim type | NLI | LLM |
|---|---|---|
| comparison, decreased | 11/16 | 0/16 |
| comparison, increased | 10/16 | 0/16 |
| value perturbed 25-30% | 9/14 | 0/14 |
| value as reported | 5/14 | 0/14 |
| period after the filing | 12/13 | 13/13 |
| period before the filing | 12/12 | 12/12 |

The LLM is only right where answering "insufficient evidence" happens to be
correct. Every type that needs a number read off a table, it gets wrong.

The NLI model is better at catching a *wrong* number (9/14) than confirming a
right one (5/14) - a conservative bias, which is the safer direction for a tool
whose promise is never asserting what it cannot cite.

### Decision thresholds

Tuned on the 44-claim dev split (`eval/tune_thresholds.py`): the best pair beat
the neutral 0.5 / 0.5 by 0.001 macro-F1, less than one claim. That is noise, so
the config keeps 0.5 / 0.5. A larger dev split would be needed to tune these
meaningfully.
