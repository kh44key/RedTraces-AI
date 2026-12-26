"""Local English CTI relevance pilot (linear SVM with word/character TF-IDF).

This is a review aid, not a maliciousness verdict. The held-out evaluation is
from formal CTI reports, so its metrics must not be presented as Telegram or
dark-forum performance.
"""

from __future__ import annotations

import json
import logging
import math
import os
import unicodedata
from functools import lru_cache
from threading import Lock
from pathlib import Path
from typing import Any

import joblib
from scipy.sparse import hstack


DEFAULT_MODEL = Path(__file__).resolve().parents[1] / "ml" / "outputs" / "relevance-cpu-2026-10-12" / "model.joblib"
SOCIAL_DIR = Path(os.getenv("CTI_SOCIAL_DIRECTORY", "/opt/social-model"))
COMPATIBLE_MODEL = SOCIAL_DIR / "report-1.9.1/model.joblib"


@lru_cache(maxsize=1)
def _social():
    # Only the operator's local training output; never load user uploads.
    try:
        from common.social_checkpoint import load_checkpoint
        checkpoint = load_checkpoint()
        if checkpoint is not None:
            return checkpoint
    except Exception as exc:
        logging.getLogger(__name__).warning("SecureBERT unavailable (%s); trying social SVM", type(exc).__name__)
    return _fallback()


@lru_cache(maxsize=1)
def _fallback():
    try:
        artifact = joblib.load(SOCIAL_DIR / "social.joblib")
        if callable(artifact["pipeline"].decision_function) and artifact["report"]["test"]["accuracy"] is not None:
            return artifact
    except Exception as exc:
        logging.getLogger(__name__).warning("Social fallback unavailable (%s)", type(exc).__name__)
        return None


_social_load_lock = Lock()


def social_status():
    # Concurrent cold requests must not allocate multiple transformer copies.
    with _social_load_lock:
        artifact = _social() if model_status()["enabled"] else None
    info = {"model": "Social v2 · LinearSVC", "available": artifact is not None, "auto_filter": False}
    return _describe(info, artifact)


def _describe(info, artifact):
    if artifact:
        report = artifact["report"]
        info.update(model=artifact.get("name", info["model"]), evaluation_domain=report["domain"], test_rows=report["rows"]["test"],
                    test_accuracy=report["test"]["accuracy"], test_relevant_recall=report["test"]["recall"],
                    threshold=report["threshold"])
    return info


def classify_social(text: str, language: str):
    info = social_status()
    result = dict(info, label="unavailable", margin=None)
    if not info["available"]:
        return result
    from ml.social_dataset import normalize
    content = normalize(text)
    if language != "en" or len(content) < 12:
        return dict(result, label="not_evaluated")
    artifact = _social()
    for attempt in range(2):
        try:
            margin = float(artifact["pipeline"].decision_function([content])[0])
            if not math.isfinite(margin):
                raise ValueError("invalid inference margin")
            return dict(result, label="relevant" if margin >= result["threshold"] else "low_relevance", margin=margin)
        except Exception as exc:
            logging.getLogger(__name__).warning("Social inference failed (%s)", type(exc).__name__)
            if attempt or not artifact.get("name", "").startswith("SecureBERT"):
                break
            artifact = _fallback()
            if artifact is None:
                break
            result = _describe(dict(model="Social v2 · LinearSVC", available=True, auto_filter=False,
                                    fallback=True), artifact)
    return dict(result, available=False, label="unavailable", margin=None)


def _model_path() -> Path:
    default = COMPATIBLE_MODEL if COMPATIBLE_MODEL.is_file() else DEFAULT_MODEL
    return Path(os.getenv("CTI_RELEVANCE_MODEL_PATH", str(default))).expanduser()


@lru_cache(maxsize=2)
def _load(path: str) -> dict[str, Any] | None:
    model_path = Path(path)
    if not model_path.is_file():
        return None
    try:
        artifact = joblib.load(model_path)
        if not all(key in artifact for key in ("model", "word_vectorizer", "char_vectorizer", "threshold")):
            return None
        return artifact
    except Exception:
        # A missing or incompatible artifact must never interrupt collection.
        return None


def model_status() -> dict[str, Any]:
    path = _model_path()
    artifact = _load(str(path))
    result: dict[str, Any] = {
        "enabled": os.getenv("CTI_RELEVANCE_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"},
        "available": artifact is not None,
        "model": "TF-IDF word+character features + LinearSVC",
        "scope": "English text only; research triage aid",
        "auto_filter": os.getenv("CTI_RELEVANCE_FILTER_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"},
        "evaluation_domain": "SMAH-CTI formal report sentences; not Telegram/dark-forum conversations",
        "test_accuracy": 0.7684,
        "test_relevant_precision": 0.6980,
        "test_relevant_recall": 0.6114,
        "test_macro_f1": 0.7392,
        "test_rows": 2431,
        "test_split_used_for_threshold": False,
    }
    evaluation_path = Path(os.getenv("CTI_RELEVANCE_EVALUATION_PATH", str(path.with_name("evaluation.json"))))
    try:
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
        score = evaluation["test"]
        result.update({
            "test_accuracy": score["accuracy"],
            "test_relevant_precision": score["precision_relevant"],
            "test_relevant_recall": score["recall_relevant"],
            "test_macro_f1": score["macro_f1"],
            "test_rows": evaluation["rows"]["test"],
        "test_split_used_for_threshold": False,
        })
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if artifact is not None:
        result["threshold"] = float(artifact["threshold"])
        result["features"] = artifact.get("features", "word_char")
    if not result["enabled"]:
        result["available"] = False
        result["reason"] = "disabled by CTI_RELEVANCE_ENABLED"
    elif artifact is None:
        result["reason"] = "model artifact missing or could not be loaded"
    return result


def classify_relevance(text: str | None, language: str = "en") -> dict[str, Any]:
    """Return a validation-threshold label and raw SVM margin when applicable."""
    status = model_status()
    if not status["enabled"] or not status["available"]:
        return {"label": "unavailable", "margin": None, "model": status["model"]}
    if language != "en":
        return {"label": "not_evaluated", "margin": None, "model": status["model"]}
    normalized = unicodedata.normalize("NFKC", text or "").strip()
    if len(normalized) < 12:
        return {"label": "not_evaluated", "margin": None, "model": status["model"]}
    artifact = _load(str(_model_path()))
    if artifact is None:
        return {"label": "unavailable", "margin": None, "model": status["model"]}
    try:
        word = artifact["word_vectorizer"].transform([normalized])
        char = artifact["char_vectorizer"].transform([normalized])
        margin = float(artifact["model"].decision_function(hstack([word, char], format="csr"))[0])
        threshold = float(artifact["threshold"])
        return {
            "label": "relevant" if margin >= threshold else "low_relevance",
            "margin": margin,
            "threshold": threshold,
            "model": "redtraces-english-linear-svm-pilot-v1",
        }
    except Exception:
        return {"label": "unavailable", "margin": None, "model": status["model"]}
