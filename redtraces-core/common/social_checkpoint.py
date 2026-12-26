"""Optional offline inference for the Colab social_v3 standalone checkpoint."""
from pathlib import Path
from threading import Lock
import json
import os
import math

ROOT = Path(os.getenv("CTI_SOCIAL_DIRECTORY", "/opt/social-model")) / "rt_social_v3"


def report_for(checkpoint):
    report = json.loads((checkpoint / "results.json").read_text(encoding="utf-8"))
    test = report["standalone_test"]
    matrix = test["confusion"]
    if len(matrix) != 2 or any(len(row) != 2 for row in matrix):
        raise ValueError("Expected binary confusion matrix")
    if not all(type(v) is int and v >= 0 for row in matrix for v in row):
        raise ValueError("Invalid test counts")
    (tn, fp), (fn, tp) = matrix
    n = tn + fp + fn + tp
    epoch = report["epoch"]
    if (tn + fp, fn + tp) != (1332, 1218) or type(epoch) is not int or not (1 <= epoch <= len(report["validation"])) or not (tp + fn):
        raise ValueError("Wrong evaluation split or missing validation epoch")
    threshold = report["validation"][epoch-1]["threshold"]
    if not (0 < threshold < 1 and threshold == test["threshold"]
            and math.isclose(test["accuracy"], (tn + tp) / n, abs_tol=1e-6)
            and math.isclose(test["recall"], tp / (tp + fn), abs_tol=1e-6)):
        raise ValueError("Inconsistent social evaluation")
    # Use logit difference as a margin for the dashboard, not a calibrated probability.
    return dict(domain=report["domain"], rows={"test": n}, test=test,
                threshold=math.log(threshold / (1 - threshold)))


def load_checkpoint():
    if not (ROOT / "model.safetensors").is_file():
        return None
    report = report_for(ROOT)
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    tokenizer = AutoTokenizer.from_pretrained(ROOT, local_files_only=True, trust_remote_code=False)
    model, details = AutoModelForSequenceClassification.from_pretrained(
        ROOT, local_files_only=True, trust_remote_code=False, use_safetensors=True,
        output_loading_info=True)
    if (model.config.id2label != {0: "LOW_RELEVANCE", 1: "RELEVANT"}
            or details["missing_keys"] or details.get("mismatched_keys")):
        raise ValueError("Invalid classifier checkpoint")
    torch.set_num_threads(min(4, torch.get_num_threads()))
    model.eval()
    lock = Lock()

    class Predictor:
        def decision_function(self, texts):
            with lock, torch.inference_mode():
                batch = tokenizer(texts, truncation=True, max_length=112, padding=True, return_tensors="pt")
                logits = model(**batch).logits.float()
                margins = logits[:, 1] - logits[:, 0]
                if not torch.isfinite(margins).all():
                    raise ValueError("Non-finite model output")
                return margins.tolist()

    classifier = Predictor()
    classifier.decision_function(["Local model readiness check."])
    return dict(pipeline=classifier, report=report, name="SecureBERT · Social v3")
