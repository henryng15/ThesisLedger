"""Claim verification with a fine-tuned NLI cross-encoder, run on CPU via ONNX.

Takes the LLM out of the verdict path. For each retrieved passage the model
gives P(entailment), P(neutral), P(contradiction) for the claim; the verdict
comes from the strongest passage against thresholds tuned on dev data, and the
quote is the window of that passage the model scores highest - copied from the
passage, so verbatim by construction.

The model is trained in ml/verifier/train.py; this module needs only
onnxruntime and tokenizers (no torch). Passages are whitespace-normalised
exactly as in training.
"""

from __future__ import annotations

import json
import logging
import re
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
WINDOW_CHARS = 320
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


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


def windows(passage: str) -> list[str]:
    """Quote candidates: sentences, merged or cut to about WINDOW_CHARS.

    Table text has no sentence breaks, so long runs are cut on word boundaries.
    Every window is a substring of the passage.
    """
    pieces, current = [], ""
    for sentence in _SENTENCE_END.split(passage):
        if len(current) + len(sentence) + 1 <= WINDOW_CHARS:
            current = f"{current} {sentence}".strip()
            continue
        if current:
            pieces.append(current)
        while len(sentence) > WINDOW_CHARS:
            cut = sentence.rfind(" ", 0, WINDOW_CHARS)
            cut = cut if cut > 0 else WINDOW_CHARS
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        current = sentence
    if current:
        pieces.append(current)
    return [p for p in pieces if p and p in passage]


def decide(claim: str, chunks: list["Chunk"]) -> Verdict:
    """Verdict, cited chunk and quote for a claim over its retrieved chunks."""
    verifier = get_verifier()
    passages = [normalize(c.text) for c in chunks]
    probs = verifier.probabilities(passages, claim)
    e_idx, c_idx = int(probs[:, 0].argmax()), int(probs[:, 2].argmax())
    p_entail, p_contra = float(probs[e_idx, 0]), float(probs[c_idx, 2])

    if p_entail >= settings.VERIFIER_ENTAIL_THRESHOLD and p_entail >= p_contra:
        status, idx, column, confidence = "supported", e_idx, 0, p_entail
    elif p_contra >= settings.VERIFIER_CONTRADICT_THRESHOLD:
        status, idx, column, confidence = "contradicted", c_idx, 2, p_contra
    else:
        return Verdict("insufficient_evidence", 1 - max(p_entail, p_contra), None, "", p_entail, p_contra)

    candidates = windows(passages[idx]) or [passages[idx]]
    window_probs = verifier.probabilities(candidates, claim)
    quote = candidates[int(window_probs[:, column].argmax())]
    return Verdict(status, confidence, chunks[idx], quote, p_entail, p_contra)
