"""Conservative interpretation of a separately configured local classifier."""
import math
import json
from functools import lru_cache
from pathlib import Path
from dataclasses import dataclass
from typing import Literal

import numpy as np

MODEL_ID = "mattohan/job-tracker-email-classifier"
MODEL_REVISION = "96c6093041828f00af9c2bfe42e27a72759742d3"
MODEL_KEY = f"{MODEL_ID}@{MODEL_REVISION}"
EXPECTED_LABELS = {"0": "confirmation", "1": "rejection", "2": "interview", "3": "offer", "4": "not_job"}


@dataclass(frozen=True)
class Classification:
    category: Literal["JOB_RELATED", "NOT_JOB_RELATED", "UNCERTAIN"]
    label: str | None
    score: float | None


def interpret_local_output(label: object, score: object, *, threshold: float | None = None) -> Classification:
    """Do not skip email without an empirically validated confidence threshold.

    No threshold is configured until evaluation on held-out data is complete.
    An unavailable model or malformed result always requires review.
    """
    if not isinstance(label, str) or isinstance(score, bool) or not isinstance(score, (float, int)):
        return Classification("UNCERTAIN", None, None)
    score = float(score)
    label = label.strip().casefold()
    if not math.isfinite(score) or not 0 <= score <= 1:
        return Classification("UNCERTAIN", label, None)
    if label not in {"confirmation", "rejection", "interview", "offer", "not_job"}:
        return Classification("UNCERTAIN", label, score)
    if threshold is None or not math.isfinite(threshold) or not 0 <= threshold <= 1 or score < threshold:
        return Classification("UNCERTAIN", label, score)
    return Classification("NOT_JOB_RELATED" if label == "not_job" else "JOB_RELATED", label, score)


@lru_cache(maxsize=1)
def _load_classifier():
    import onnxruntime as ort
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer
    from app.core.config import get_settings

    settings = get_settings()
    if settings.email_classifier_model_id != MODEL_ID or settings.email_classifier_runtime != "onnx":
        raise ValueError("Unsupported email classifier configuration")
    path = Path(snapshot_download(MODEL_ID, revision=MODEL_REVISION, allow_patterns=[
        "config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "vocab.txt", "onnx/model_quantized.onnx"
    ]))
    labels = json.loads((path / "config.json").read_text(encoding="utf-8")).get("id2label")
    if labels != EXPECTED_LABELS:
        raise ValueError("Unrecognized email classifier labels")
    tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True, trust_remote_code=False)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(path / "onnx" / "model_quantized.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    if {item.name for item in session.get_inputs()} != {"input_ids", "attention_mask"}:
        raise ValueError("Unrecognized classifier model inputs")
    return tokenizer, session


def classify_email(subject: str | None, body: str | None) -> Classification:
    """Run locally; missing text, failures and negative predictions stay reviewable.

    The synthetic benchmark has a false negative, so no not_job prediction is
    trusted to discard a message. A positive label is only a Gemini-routing
    hint, not a verified event or a calibrated probability.
    """
    if not body or not body.strip():
        return Classification("UNCERTAIN", None, None)
    try:
        tokenizer, session = _load_classifier()
        text = f"Subject: {subject or ''}\nEmail: {body[:12000]}"
        inputs = tokenizer(text, return_tensors="np", truncation=True, max_length=512)
        logits = np.asarray(session.run(None, {item.name: inputs[item.name] for item in session.get_inputs()})[0][0], dtype=np.float64)
        if logits.shape != (5,) or not np.all(np.isfinite(logits)):
            return Classification("UNCERTAIN", None, None)
        probabilities = np.exp(logits - logits.max())
        probabilities /= probabilities.sum()
        index = int(np.argmax(probabilities))
        label, score = EXPECTED_LABELS[str(index)], float(probabilities[index])
        if label == "not_job" or score < 0.9:
            return Classification("UNCERTAIN", label, score)
        return Classification("JOB_RELATED", label, score)
    except Exception:
        # No message text or model error is logged or sent to a cloud fallback.
        return Classification("UNCERTAIN", None, None)
