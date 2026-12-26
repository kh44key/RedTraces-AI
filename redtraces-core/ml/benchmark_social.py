"""Offline replay. No training on, or cutoff selection from, the test split."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, f1_score

from ml.train_social_cpu import metrics, key


def parts(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        data = [json.loads(line) for line in f]
    train, valid, test = ([r for r in data if r["split"] == k] for k in ("train","validation","test"))
    frozen = set(map(key, test))
    valid = [r for r in valid if key(r) not in frozen]
    assert not set(map(key, train)) & (frozen | set(map(key, valid)))
    assert (len(train), len(valid), len(test)) == (9229, 2215, 2550)
    return train, valid, test


def quality(rows):
    grouped = defaultdict(set)
    for r in rows:
        grouped[key(r)].add(r["label"])
    return dict(balance=Counter(r["label"] for r in rows), repeated=len(rows)-len(grouped),
                conflicting_keys=sum(len(v)>1 for v in grouped.values()))


def near(train, held):
    # Fit vocabulary and IDF only on training. Report overlaps without modifying the benchmark.
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(4,4), dtype=np.float32)
    a = vec.fit_transform([key(r) for r in train])
    b = vec.transform([key(r) for r in held])
    matches = []
    for start in range(0,len(held),64):
        scores = (b[start:start+64] @ a.T).toarray()
        for i,j in enumerate(scores.argmax(1)):
            if scores[i,j] >= .9:
                matches.append((start+i, int(j)))
    return dict(rows=len(matches), conflicting_nearest=sum(held[i]["label"] != train[j]["label"] for i,j in matches))


def evaluate(root, deep, cache=None):
    path = root/"social_v2.jsonl.gz"
    tr, va, te = parts(path)
    report = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), source="CyberTweets 2018", language="en",
                  quality={k:quality(v) for k,v in zip(("train","validation","test"),(tr,va,te))})
    if deep:
        from common.social_checkpoint import ROOT, load_checkpoint
        if ROOT.resolve() != (root/"runtime/rt_social_v3").resolve():
            raise ValueError("Set CTI_SOCIAL_DIRECTORY to the specified experiment runtime directory")
        bundle = load_checkpoint()
        if bundle is None:
            raise RuntimeError("Missing v3 checkpoint")
        size = (root/"runtime/rt_social_v3/model.safetensors").stat().st_size
    else:
        file = root/"runtime/social.joblib"
        bundle = joblib.load(file)
        size = file.stat().st_size
        report["train_near_overlap"] = {k:near(tr,v) for k,v in (("validation",va),("test",te))}
    fn = bundle["pipeline"].decision_function
    threshold = bundle["report"]["threshold"]

    if cache:
        # Bind resume data to the exact text, weights, tokenizer and installed inference stack.
        import importlib.metadata
        signature = hashlib.sha256(path.read_bytes())
        signature.update(Path(__file__).read_bytes())
        if deep:
            from common import social_checkpoint
            signature.update(Path(social_checkpoint.__file__).read_bytes())
        files = sorted((root/"runtime/rt_social_v3").glob("*")) if deep else [file]
        for artifact in files:
            if artifact.is_file():
                with artifact.open("rb") as f:
                    for b in iter(lambda:f.read(1024*1024),b""):
                        signature.update(b)
        for module in (["torch","transformers","tokenizers"] if deep else ["scikit-learn"]):
            signature.update(importlib.metadata.version(module).encode())
        cache = cache/signature.hexdigest()
        cache.mkdir(exist_ok=True,parents=True)

    def score(rows, split):
        # Preserve original benchmark texts, including short examples.
        indices = sorted(range(len(rows)), key=lambda i:len(rows[i]["text"]))
        scores = np.zeros(len(rows))
        for start in range(0,len(rows),32):
            batch = indices[start:start+32]
            dest = cache/f"{split}-{start}.json" if cache else None
            if dest and dest.is_file():
                values = json.loads(dest.read_text())
            else:
                values = list(fn([rows[i]["text"] for i in batch]))
                if dest:
                    tmp = dest.with_suffix(".partial")
                    tmp.write_text(json.dumps(values,allow_nan=False))
                    tmp.replace(dest)
            if len(values)!=len(batch) or not np.isfinite(values).all():
                raise ValueError("Invalid saved margins")
            scores[batch] = values
            if start%320 == 0:
                print(split,start+len(batch),len(rows),flush=True)
        return scores, np.array([r["label"] for r in rows])

    latency = []
    for row in va[:41]:
        start = perf_counter()
        fn([row["text"]])
        latency.append(1000*(perf_counter()-start))
    scores, y = score(va,'validation')
    hard = [int(i) for i in np.argsort(-scores) if not y[i] and scores[i] >= threshold]
    # Validation error review only. No re-use as training data.
    report["validation_hard_negative_indices"] = hard[:30]
    calibrator = LogisticRegression().fit(scores[:,None],y)
    start = perf_counter()
    scores, y = score(te,'test')
    predicted = scores >= threshold
    test = metrics(y,predicted)
    (tn,fp),(fn_count,tp) = test["confusion"]
    test.update(fpr=fp/(tn+fp), fnr=fn_count/(tp+fn_count),
                per_class_f1=f1_score(y,predicted,average=None).tolist())
    calibrated = calibrator.predict_proba(scores[:,None])[:,1]
    report.update(test=test,threshold=threshold,bytes=size,model=bundle.get("name","Social v2 LinearSVC"),
                  elapsed_test_seconds_including_cache=perf_counter()-start, warm_ms_p50_p95=np.percentile(latency[1:], [50,95]).tolist(),
                  saved_matrix_matches=test["confusion"]==bundle["report"]["test"]["confusion"],
                  validation_sigmoid=dict(slope=calibrator.coef_[0,0],intercept=calibrator.intercept_[0],
                        test_brier=float(brier_score_loss(y,calibrated))),
                  error_by_length={k:dict(n=int(m.sum()),fp=int((m & predicted & (y==0)).sum()),
                                        fn=int((m & ~predicted & (y==1)).sum()))
                                    for k,m in [("under_80",np.array([len(r["text"])<80 for r in te])),
                                                ("80_plus",np.array([len(r["text"])>=80 for r in te]))]})
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/experiment"))
    parser.add_argument("--cache",type=Path)
    parser.add_argument("--deep", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.root,args.deep,args.cache)
    with args.out.open("x",encoding="utf8") as f:
        json.dump(result,f,indent=2)
    print(result["test"], result["saved_matrix_matches"])
