"""Local retrieval experiment using a read-only Telegram snapshot and paired templates.

Run from the original repository root with redtraces-core and scripts on PYTHONPATH.
Optional fitted heads use only approved labels. Keep checkpoints private.
"""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

import numpy as np
from import_platform_pairs import TEMPLATES, masked
from ml.stack_v7.cohort import canon, inputs, markers
from sklearn.feature_extraction.text import HashingVectorizer
from social_v11 import evaluate
from social_v13 import semantic

POLICY = {
    "near_overlap": 0.86,
    "routing_band": 0.20,
    "max_neighbors": 5,
    "minimum_similarity": 0.13,
    "second_pass_only": True,
    "fitted_parameters": 0,
    "test_scored": False,
    "production_changed": False,
}
VOTE = {"relevant": 1, "low_relevance": -1}


def digest(value):
    return hashlib.sha256(value).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def ro(path):
    return closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    )


def telegram(data, audit, private_cache=None, through=None):
    with ro(private_cache or data / "channel-review-20261227/scores.sqlite3") as db:
        cached = dict(db.execute("select key,label from predictions_v4"))
    with ro(data / "atlas-20261226/social/telegram_news.sqlite3") as db:
        for (body,) in db.execute("select body from posts where (? is null or seen <= ?) order by id", (through, through)):
            audit["telegram_total"] += 1
            label = cached.get(digest(body.encode("utf-8")))
            if label in VOTE:
                audit["telegram_scored"] += 1
                yield body, VOTE[label], -1


def synthetic(data, audit):
    info = load(Path("outputs/dashboard-static/synthetic-pairs.json"))
    if info["templates"] != list(TEMPLATES) or len(info["template_scores"]) != 7:
        raise ValueError("Unexpected templates")
    votes = []
    for entry in info["template_scores"]:
        score = entry["score"]
        if not 0 <= score <= 1 or (score >= 0.53) != (entry["label"] == "relevant"):
            raise ValueError("Invalid frozen template decision")
        votes.append(VOTE[entry["label"]])
    with ro(data / "social-v13-20261227/synthetic.sqlite3") as db:
        sql = "select original,cleaned from pairs where verified=1 order by record_id"
        for raw, clean in db.execute(sql):
            first, second = json.loads(raw), json.loads(clean)
            if first["id"] != second["id"] or any(
                r["synthetic"].lower() != "true" for r in [first, second]
            ):
                raise ValueError("Invalid pair")
            t = TEMPLATES.index(masked(second["message"]))
            audit["synthetic_verified"] += 1
            yield masked(first["message"]).replace("<obs>", " observable "), votes[t], t


def char_features():
    return HashingVectorizer(
        analyzer="char_wb",
        ngram_range=(4, 4),
        n_features=2**21,
        alternate_sign=False,
        dtype=np.float32,
    )


def screen(rows, blocked, protected, vec, audit, name):
    chosen = {}
    for text, vote, group in rows:
        key = canon(text)
        if not key or len(key.split()) < 4:
            audit[name + "_short"] += 1
        elif key in chosen:
            audit[name + "_duplicate"] += 1
            if chosen[key][1] != vote:
                chosen[key] = (key, 0, group)
        elif not blocked.isdisjoint(markers(text)):
            audit[name + "_protected"] += 1
        else:
            chosen[key] = (key, vote, group)
    candidates = [row for row in chosen.values() if row[1]]
    retained = []
    for i in range(0, len(candidates), 64):
        batch = candidates[i : i + 64]
        similarities = vec.transform(r[0] for r in batch) @ protected
        peak = similarities.max(axis=1).toarray().ravel()
        retained += [
            r
            for r, similarity in zip(batch, peak)
            if similarity < POLICY["near_overlap"]
        ]
    audit[name + "_near"] = len(candidates) - len(retained)
    audit[name + "_retained"] = len(retained)
    return retained


def lexical(text):
    terms = re.findall(r"[a-z][a-z0-9]{2,}", text.lower())
    return " ".join(
        t
        for t in terms
        if t
        not in {
            "url",
            "user",
            "email",
            "redacted",
            "observable",
            "via",
            "http",
            "https",
        }
    )


def retrieve(bank, texts, grouping):
    """One frozen vote per synthetic template. Telegram uses similarity-weighted neighbors."""
    vec = HashingVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        alternate_sign=False,
        n_features=2**20,
        dtype=np.float32,
    )
    probes = vec.transform(map(lexical, texts))
    index = vec.transform(lexical(r[0]) for r in bank)
    sims = (probes @ index.T).toarray()
    votes = np.array([r[1] for r in bank])
    if grouping:
        group = np.asarray([r[2] for r in bank])
        labels, peaks = [], []
        for template in np.unique(group):
            hit = group == template
            if len(set(votes[hit])) != 1:
                raise ValueError("Conflicting template votes")
            labels.append(votes[hit][0])
            peaks.append(sims[:, hit].max(axis=1))
        votes = np.array(labels)
        sims = np.column_stack(peaks)
    k = min(POLICY["max_neighbors"], len(votes))
    top = np.argpartition(-sims, k - 1, axis=1)[:, :k]
    weights = np.take_along_axis(sims, top, axis=1)
    weights = np.where(weights >= POLICY["minimum_similarity"], weights**2, 0)
    return (weights * votes[top]).sum(axis=1) / (0.08 + weights.sum(axis=1))


def predict(margins, news, templates, qwen, nli):
    band = np.abs(margins) <= POLICY["routing_band"]
    primary = margins >= 0
    joint = 0.8 * news + 0.2 * templates
    agree = (qwen == np.sign(joint)) & (qwen != 0)
    consensus = (qwen == nli) & agree
    adjustments = {
        "News control": 0.07 * news,
        "Template control": 0.07 * templates,
        "Dual retrieval": 0.07 * joint,
        "Dual retrieval and Qwen": np.where(agree, 0.1 * joint, 0),
        "Dual retrieval and agreement": np.where(consensus, 0.12 * joint, 0),
        "Dual retrieval with negative guard": np.where(
            agree & (joint < 0), 0.10 * joint, 0
        ),
        "Dual retrieval with threat guard": np.where(
            consensus & (joint > 0), 0.10 * joint, 0
        ),
    }
    outputs = {"Frozen v6": primary}
    for name, shift in adjustments.items():
        if not np.isfinite(shift).all() or shift.shape != margins[band].shape:
            raise ValueError("Invalid second pass")
        candidate = primary.copy()
        candidate[band] = margins[band] + shift >= 0
        outputs[name] = candidate
    return outputs


def supervised(paths, out, texts, margins, news, synthetic_votes, qwen, nli):
    """Fit on approved labels only. Live posts and template votes stay inference-only."""
    import joblib
    from ml.stack_v7.fit import aligned
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion
    from sklearn.linear_model import LogisticRegression
    from social_v13 import GENERAL

    tr, va, folds, held = aligned(*paths)
    if len(tr) != 4438 or len(va) != 2215 or (
        {r["group_id"] for r in folds} & {r["group_id"] for r in held}
    ):
        raise ValueError("Training cohort mismatch")
    corpus = [r["text"] for r in tr]
    feats = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=85000)),
    ])
    x = feats.fit_transform(corpus)
    z = feats.transform(texts)
    labels = np.array([r["label"] for r in tr])
    # Give training negatives about promotions, jobs or finance their own subclass.
    # This uses a frozen text rule, never the validation business annotation.
    subclass = np.array([2 if y == 0 and GENERAL.search(t) else y for t, y in zip(corpus, labels)])
    band = np.abs(margins) <= POLICY["routing_band"]
    joint = 0.8 * news + 0.2 * synthetic_votes
    result = {}
    for name, target in (("Binary", labels), ("Three classes", subclass)):
        model = LogisticRegression(C=6.0, random_state=173, max_iter=500)
        model.fit(x, target)
        score = model.predict_proba(z)[:, list(model.classes_).index(1)] * 2 - 1
        joblib.dump((feats, model), out / (name + ".joblib"), compress=3)
        mixed = 0.10 * score + 0.05 * joint
        agreement = (np.sign(score) == np.sign(joint)) & (np.sign(score) == qwen)
        for suffix, shift in (
            ("text only", 0.10 * score),
            ("with retrieval", mixed),
            ("agreement", np.where(agreement, mixed, 0)),
            ("semantic guard", np.where(agreement & (nli == qwen), mixed, 0)),
        ):
            p = margins >= 0
            if not np.isfinite(shift).all() or shift.shape != margins[band].shape:
                raise ValueError("Invalid fitted scores")
            p[band] = margins[band] + shift >= 0
            result[name + " " + suffix] = p
    return result, int((subclass == 2).sum())


def run(data, out, private_cache=None, through=None, fit_text=False):
    out.mkdir(parents=True, exist_ok=False)
    protocol = dict(POLICY, code_hash=digest(Path(__file__).read_bytes()))
    if fit_text:
        protocol.pop("fitted_parameters")
        protocol.update(approved_train=4438, heads=2, C=6.0, through=through, live_training=False)
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2))
    paths = (
        Path("outputs/social-v2"),
        data / "pilot-v5",
        data / "validation-v6",
        data / "stack-v7",
    )
    training, validation, protected, _ = inputs(*paths)
    cfg = load(paths[2] / "frozen.json")
    path = paths[1] / "validation.npz"
    if digest(path.read_bytes()) != cfg["feature_sha256"]:
        raise ValueError("Frozen feature hash mismatch")
    x = np.load(path, allow_pickle=False)["x"]
    margins = x[:, :4] @ cfg["candidate"]["weights"] - cfg["candidate"]["threshold"]
    band = np.abs(margins) <= POLICY["routing_band"]
    if len(validation) != 2215 or len(margins) != 2215 or band.sum() != 533:
        raise ValueError("Unexpected evaluation counts")
    texts = [r["text"] for r, flag in zip(validation, band) if flag]
    qwen, nli = semantic(data / "social-v9/run", texts)
    audit = Counter()
    extra = protected + [r["text"] for r in training + validation]
    blocked = {tag for t in extra for tag in markers(t)}
    vec = char_features()
    guard = vec.transform(map(canon, extra)).T.tocsr()
    print("Protected examples", len(extra), flush=True)
    news = screen(telegram(data, audit, private_cache, through), blocked, guard, vec, audit, "news")
    templates = screen(synthetic(data, audit), blocked, guard, vec, audit, "templates")
    print("Retained", len(news), len(templates), flush=True)
    if not news or not templates:
        raise ValueError("No permitted retrieval examples")
    del guard, blocked
    tg = retrieve(news, texts, False)
    syn = retrieve(templates, texts, True)
    audit.update(
        news_hit=int(np.count_nonzero(tg)), template_hit=int(np.count_nonzero(syn))
    )
    predictions = predict(margins, tg, syn, qwen, nli)
    if fit_text:
        fitted, audit["training_subclass"] = supervised(paths, out, texts, margins, tg, syn, qwen, nli)
        predictions.update(fitted)
    if any(not np.array_equal(v[~band], predictions["Frozen v6"][~band]) for v in predictions.values()):
        raise ValueError("Unexpected changes outside difficult segment")
    signature = {k: digest(v.astype("uint8").tobytes()) for k, v in predictions.items()}
    (out / "prediction_hashes.json").write_text(json.dumps(signature, indent=2))
    # Reference labels and business category are accessed only for final measurement.
    truth = paths[2] / "helper/validation.csv"
    if digest(truth.read_bytes()) != cfg["reference_sha256"]:
        raise ValueError("Reference hash mismatch")
    with truth.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    y = np.array([int(r["label"]) for r in rows])
    business = np.array([bool(int(r["business"])) for r in rows])
    ref = predictions["Frozen v6"] == y
    if ref.sum() != 1924 or not np.array_equal(y, [r["label"] for r in validation]):
        raise ValueError("Baseline mismatch")
    results = []
    for name, pred in predictions.items():
        m = evaluate(name, y, pred, band, ref, business)
        m.update(origin="refresh" if fit_text else "retrieval")
        results.append(m)
        print(
            name,
            m["correct"],
            m["tp"],
            m["fp"],
            m["fn"],
            m["fixed"],
            m["broken"],
            flush=True,
        )
    report = {"results": results, "screened": audit, "policy": protocol}
    (out / "result.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--private-cache", type=Path)
    parser.add_argument("--through", help="Inclusive UTC cutoff used for scoring")
    parser.add_argument("--fit-text", action="store_true")
    args = parser.parse_args()
    run(args.data, args.out, args.private_cache, args.through, args.fit_text)
