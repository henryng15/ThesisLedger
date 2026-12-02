"""Claim verification with a fine-tuned NLI cross-encoder, run on CPU via ONNX.

Takes the LLM out of the verdict path. For each retrieved passage the model
gives P(entailment), P(neutral), P(contradiction) for the claim; the verdict
comes from the strongest passage against thresholds tuned on dev data. The
quote is the entire selected passage, preserving context short windows can omit.

The model is trained in ml/verifier/train.py; this module needs only
onnxruntime and tokenizers (no torch). Passages are whitespace-normalised
exactly as in training.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from django.conf import settings

if TYPE_CHECKING:
    from apps.ledger.models import Chunk

logger = logging.getLogger(__name__)

LABELS = ("entailment", "neutral", "contradiction")


def normalize(text: str) -> str:
    return " ".join(text.split())


@dataclass
class Verdict:
    status: str
    confidence: float
    chunk: "Chunk | None"
    quote: str
    p_entail: float
    p_contradict: float


class NLIVerifier:
    def __init__(self, model_dir: Path, onnx_file: str, max_len: int):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        # Truncate the passage, never the claim - as in training.
        self.tokenizer.enable_truncation(max_length=max_len, strategy="only_first")
        self.tokenizer.enable_padding()
        config = json.loads((model_dir / "config.json").read_text())
        label2id = {k.lower(): int(v) for k, v in config["label2id"].items()}
        self.order = [label2id[label] for label in LABELS]
        options = ort.SessionOptions()
        options.intra_op_num_threads = getattr(settings, "VERIFIER_THREADS", 0)
        self.session = ort.InferenceSession(str(model_dir / onnx_file), options,
                                            providers=["CPUExecutionProvider"])

    def probabilities(self, premises: list[str], hypothesis: str, batch_size: int = 8) -> np.ndarray:
        """Rows of (P(entailment), P(neutral), P(contradiction)), one per premise."""
        out = []
        for i in range(0, len(premises), batch_size):
            encs = self.tokenizer.encode_batch([(p, hypothesis) for p in premises[i:i + batch_size]])
            ids = np.array([e.ids for e in encs], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
            logits = self.session.run(["logits"], {"input_ids": ids, "attention_mask": mask})[0]
            logits = logits[:, self.order]
            exp = np.exp(logits - logits.max(axis=1, keepdims=True))
            out.append(exp / exp.sum(axis=1, keepdims=True))
        return np.concatenate(out) if out else np.zeros((0, 3))


_verifier: NLIVerifier | None = None
_lock = threading.Lock()


def get_verifier() -> NLIVerifier:
    """Load the model once per process (Celery worker or eval run)."""
    global _verifier
    with _lock:
        if _verifier is None:
            model_dir = Path(settings.VERIFIER_MODEL_DIR)
            logger.info("Loading verifier from %s/%s", model_dir, settings.VERIFIER_ONNX_FILE)
            _verifier = NLIVerifier(model_dir, settings.VERIFIER_ONNX_FILE, settings.VERIFIER_MAX_LEN)
    return _verifier


def score_passages(claim: str, chunks: list["Chunk"]) -> np.ndarray:
    """(P(entailment), P(neutral), P(contradiction)) for each chunk, in order."""
    return get_verifier().probabilities([normalize(c.text) for c in chunks], claim)


def decide(claim: str, chunks: list["Chunk"], probs: np.ndarray | None = None) -> Verdict:
    """Verdict, cited chunk and quote for a claim over its retrieved chunks.

    `probs` lets a caller that already scored the chunks (the eval logs every
    passage's scores) reuse them instead of running the model twice.
    """
    if probs is None:
        probs = score_passages(claim, chunks)
    e_idx, c_idx = int(probs[:, 0].argmax()), int(probs[:, 2].argmax())
    p_entail, p_contra = float(probs[e_idx, 0]), float(probs[c_idx, 2])

    # The verdict is decided on the raw probabilities; only the confidence shown
    # to the user is temperature-scaled (see display_probabilities).
    shown = display_probabilities(probs)
    if p_entail >= settings.VERIFIER_ENTAIL_THRESHOLD and p_entail >= p_contra:
        status, idx, confidence = "supported", e_idx, float(shown[e_idx, 0])
    elif p_contra >= settings.VERIFIER_CONTRADICT_THRESHOLD:
        status, idx, confidence = "contradicted", c_idx, float(shown[c_idx, 2])
    else:
        best = max(float(shown[:, 0].max()), float(shown[:, 2].max())) if len(shown) else 0.0
        return Verdict("insufficient_evidence", 1 - best, None, "", p_entail, p_contra)

    return Verdict(status, confidence, chunks[idx], chunks[idx].text, p_entail, p_contra)


def display_probabilities(probs: np.ndarray) -> np.ndarray:
    """Temperature-scaled probabilities, for the confidence a user sees.

    softmax(logits / T) equals p ** (1 / T) renormalised, so the raw
    probabilities suffice. At T=1 this is the identity. T is fitted on held-out
    10-K pairs (eval/analysis/calibration.md); it changes no argmax, and the
    decision thresholds keep using the raw probabilities, so no verdict moves.
    """
    t = float(getattr(settings, "VERIFIER_DISPLAY_TEMPERATURE", 1.0))
    if t == 1.0 or len(probs) == 0:
        return probs
    scaled = np.power(np.clip(probs, 1e-12, 1.0), 1.0 / t)
    return scaled / scaled.sum(axis=1, keepdims=True)
