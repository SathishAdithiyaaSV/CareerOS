"""Benchmark pinned local email classifier variants on synthetic examples.

Run from the repository root after installing dependencies. These examples are
not a substitute for a representative, independently labelled validation set.
"""
from pathlib import Path
from time import perf_counter
import json

import numpy as np
import onnxruntime as ort
from huggingface_hub import snapshot_download
from transformers import AutoTokenizer

MODEL = "mattohan/job-tracker-email-classifier"
REVISION = "96c6093041828f00af9c2bfe42e27a72759742d3"
EXAMPLES = [
    (True, "Subject: Application received\nThank you for applying for the Software Engineer role. Our team will review your application."),
    (True, "Subject: Interview invitation\nWe would like to schedule an interview for the data analyst position next week."),
    (True, "Subject: Your application\nUnfortunately we have decided not to move forward with your application."),
    (True, "Subject: Offer of employment\nWe are pleased to offer you the position of Product Engineer."),
    (True, "Subject: Coding assessment\nPlease complete the online assessment for the backend developer role."),
    (True, "Subject: Next steps\nThe hiring team would like to invite you to a technical interview."),
    (True, "Subject: Your candidacy\nWe appreciate your interest, but another applicant has been selected."),
    (True, "Subject: Recruiting update\nYour application for the internship is under review."),
    (False, "Subject: Bank statement\nYour monthly account statement is available in online banking."),
    (False, "Subject: Package delivery\nYour order will arrive tomorrow. Track your parcel online."),
    (False, "Subject: Weekend plans\nWould you like to meet for lunch on Saturday?"),
    (False, "Subject: Monthly newsletter\nRead our latest technology articles and product updates."),
    (False, "Subject: Invoice available\nYour electricity bill for this month is ready."),
    (False, "Subject: Promotional offer\nSave 20 percent on a new pair of shoes this week."),
    (False, "Subject: Flight confirmation\nYour trip is booked. Your boarding details are attached."),
    (False, "Subject: Security alert\nA new device signed in to your account. Review activity."),
]


def run():
    root = Path(snapshot_download(MODEL, revision=REVISION, allow_patterns=["config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "vocab.txt", "onnx/model.onnx", "onnx/model_quantized.onnx"]))
    labels = json.loads((root / "config.json").read_text())["id2label"]
    tokenizer = AutoTokenizer.from_pretrained(str(root), local_files_only=True, trust_remote_code=False)
    results = {}
    for filename in ("model.onnx", "model_quantized.onnx"):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        session = ort.InferenceSession(str(root / "onnx" / filename), sess_options=options, providers=["CPUExecutionProvider"])
        predictions, elapsed = [], []
        for _, text in EXAMPLES:
            inputs = tokenizer(text, return_tensors="np", truncation=True, max_length=512)
            start = perf_counter()
            logits = session.run(None, {item.name: inputs[item.name] for item in session.get_inputs()})[0][0]
            elapsed.append(perf_counter() - start)
            predictions.append(labels[str(int(np.argmax(logits)))])
        tp = sum(expected and pred != "not_job" for (expected, _), pred in zip(EXAMPLES, predictions, strict=True))
        fn = sum(expected and pred == "not_job" for (expected, _), pred in zip(EXAMPLES, predictions, strict=True))
        fp = sum(not expected and pred != "not_job" for (expected, _), pred in zip(EXAMPLES, predictions, strict=True))
        tn = sum(not expected and pred == "not_job" for (expected, _), pred in zip(EXAMPLES, predictions, strict=True))
        results[filename] = predictions
        print(f"{filename}: size={((root / 'onnx' / filename).stat().st_size / 1_000_000):.1f}MB, mean_inference_ms={1000 * sum(elapsed) / len(elapsed):.1f}, TP={tp}, FN={fn}, FP={fp}, TN={tn}")
    print("Label parity:", sum(a == b for a, b in zip(*results.values(), strict=True)), "/", len(EXAMPLES))


if __name__ == "__main__":
    run()
