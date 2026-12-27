"""Alternative, fixed text hypotheses on the v6 uncertainty region. Local inference only."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from ml.benchmark_social import parts
from social_v11 import evaluate
from social_v13 import digest, read, semantic

HYPOTHESES = [
    "Someone reports a specific online attack, a data leak, malicious software, a scam or a security flaw.",
    "This is about a security product, business, advice, a job, training or an event.",
    "The subject is unrelated to computer security.",
]
MODEL_SHA = "605e40d2020f4c66666db3e98a4bc277b6214565eac95f35c1a5027a93ee0ef0"


def infer(texts, folder, out):
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false",
    )
    with (folder / "model.safetensors").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL_SHA:
            raise ValueError("Local model fingerprint changed")
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(4)
    tok = AutoTokenizer.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False
    )
    net = AutoModelForSequenceClassification.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()
    assert net.config.label2id == {"entailment": 0, "not_entailment": 1}
    with torch.inference_mode():
        for start in range(0, len(texts), 4):
            path = out / f"chunk-{start}.npy"
            if path.is_file():
                continue
            group = texts[start : start + 4]
            x = tok(
                [t for t in group for _ in HYPOTHESES],
                HYPOTHESES * len(group),
                padding=True,
                truncation="only_first",
                max_length=256,
                return_tensors="pt",
            )
            z = net(**x).logits.softmax(1)[:, 0].view(len(group), -1).cpu().numpy()
            tmp = path.with_suffix(".tmp.npy")
            np.save(tmp, z)
            tmp.replace(path)
            if start % 40 == 0:
                print("NLI", start + len(group), flush=True)
    return np.vstack(
        [
            np.load(out / f"chunk-{i}.npy", allow_pickle=False)
            for i in range(0, len(texts), 4)
        ]
    )


def run(data, folder):
    out = folder / "semantic"
    out.mkdir(exist_ok=True)
    cfg = read(data / "validation-v6/frozen.json")
    path = data / "pilot-v5/validation.npz"
    assert digest(path.read_bytes()) == cfg["feature_sha256"]
    x = np.load(path, allow_pickle=False)["x"]
    base = x[:, :4] @ cfg["candidate"]["weights"] - cfg["candidate"]["threshold"]
    reference = base >= 0
    band = np.abs(base) <= 0.2
    _, va, _ = parts(Path("outputs/social-v2/social_v2.jsonl.gz"))
    texts = [r["text"] for r, include in zip(va, band) if include]
    assert len(texts) == 533 and len(va) == 2215
    q, old = semantic(data / "social-v9/run", texts)
    protocol = {
        "model": MODEL_SHA,
        "hypotheses": HYPOTHESES,
        "inputs": digest(json.dumps(texts).encode()),
        "max_length": 256,
        "weights": [0.07, 0.12],
        "code": digest(Path(__file__).read_bytes()),
    }
    lock = out / "plan.json"
    cached = sorted(out.glob("chunk-*.npy"))
    if cached and not lock.exists():
        raise ValueError("Unbound inference cache")
    if lock.exists():
        saved = read(lock)
        # The original run predates code formatting. Require the full input,
        # checkpoint and hypothesis manifest as well as the pinned revision.
        if (
            saved.get("code")
            == "1d9a638744ee1858da44804e531c96fc57bf33e3331cb20ab6a8ad34c2aad2c2"
        ):
            saved["code"] = protocol["code"]
        if saved != protocol:
            raise ValueError("Use a fresh folder for changed protocol")
    else:
        lock.write_text(json.dumps(protocol, indent=2))
    if len(cached) == 134:
        scores = np.vstack(
            [
                np.load(out / f"chunk-{i}.npy", allow_pickle=False)
                for i in range(0, len(texts), 4)
            ]
        )
    else:
        scores = infer(texts, data / "social-v9/verified_nli", out)
    assert scores.shape == (533, 3) and np.isfinite(scores).all()
    diff = scores[:, 0] - scores[:, 1:].max(axis=1)
    support = (np.sign(diff) == q) & (abs(diff) > 0.40)
    agree = (np.sign(diff) == old) & support
    plans = {
        "Contrastive NLI": 0.07 * diff,
        "NLI with Qwen": np.where(support, 0.12 * diff, 0),
        "Three votes": np.where(agree, 0.12 * diff, 0),
        "General discussion": np.where(support & (diff < 0), 0.07 * diff, 0),
        "Reported attack": np.where(agree & (diff > 0), 0.07 * diff, 0),
    }
    preds = {}
    for name, adjustment in plans.items():
        pred = reference.copy()
        pred[band] = base[band] + adjustment >= 0
        preds[name] = pred
    np.savez_compressed(out / "predictions.npz", **preds)
    truth = data / "validation-v6/helper/validation.csv"
    assert digest(truth.read_bytes()) == cfg["reference_sha256"]
    with truth.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    y = np.array([int(r["label"]) for r in rows])
    business = np.array([bool(int(r["business"])) for r in rows])
    assert (y == reference).sum() == 1924 and np.array_equal(
        y, [r["label"] for r in va]
    )
    results = []
    for name, pred in preds.items():
        result = evaluate(name, y, pred, band, reference == y, business)
        result.update(origin="v13")
        results.append(result)
        print(name, result["correct"], result["tp"], result["fp"], result["fn"])
    (out / "result.json").write_text(json.dumps({"results": results}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    run(args.data, args.folder)
