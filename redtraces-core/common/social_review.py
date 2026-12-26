"""Optional local review assistant, using the validation policy locked by social_review_trial."""
from functools import lru_cache
import hashlib
import logging
from threading import Lock

import joblib
import numpy as np
from scipy.special import expit

from common.relevance_ai import SOCIAL_DIR, _fallback, classify_social, social_status
from ml.social_dataset import normalize

NAME = "SecureBERT + LinearSVC + neighbors"
LOCK = Lock()


@lru_cache(maxsize=1)
def load_review():
    # Check all files once per worker. Runtime directory is operator-controlled and read-only.
    path = SOCIAL_DIR/"review-v1.joblib"
    if not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != "353bfb452efa0139daf2123e3a100fd49e6f9ffd3bc23edf9fc28b633705b86d":
                raise ValueError("Unexpected review artifact")
            f.seek(0)
            pack = joblib.load(f)
        for file, digest in pack["checks"].items():
            with (SOCIAL_DIR/file).open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                    raise ValueError("Review component mismatch")
        if pack["bank"].shape[0] != len(pack["labels"]) or len(pack["labels"]) != 9229:
            raise ValueError("Unexpected neighbors")
        return pack
    except Exception as exc:
        logging.getLogger(__name__).warning("Review unavailable (%s)",type(exc).__name__)
        return None


def review_status():
    status = social_status()
    with LOCK:
        available = bool(status["available"] and status["model"].startswith("SecureBERT")
                         and load_review() and _fallback())
    return dict(available=available, model=NAME, auto_filter=False)


def decide(score,threshold,radius):
    if not np.isfinite(score):
        raise ValueError("Invalid review score")
    if abs(score-threshold) < radius:
        return "manual_review"
    return "relevant" if score >= threshold else "low_relevance"


V4_NAME = "Social v4 · SecureBERT ensemble"


@lru_cache(maxsize=1)
def load_auxiliary():
    path = SOCIAL_DIR/"kwon-v4.joblib"
    if not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest() != "e095c34c2177d132441fff9bdc741262f965b77a3c91e2a4e152ff2ca1d2b61c":
                raise ValueError("Wrong auxiliary model")
            f.seek(0)
            return joblib.load(f)
    except Exception as exc:
        logging.getLogger(__name__).warning("Auxiliary classifier unavailable (%s)",type(exc).__name__)
        return None


def v4_status():
    ready=review_status()["available"]
    with LOCK:
        available=ready and load_auxiliary() is not None
    return dict(available=available,model=V4_NAME,auto_filter=False,threshold=.53,
                test_accuracy=2166/2550,test_rows=2550,test_relevant_recall=1032/1218,
                test_precision=1032/1230,domain="CyberTweets 2018 English, reused benchmark")


def blend_v4(bert,svm,local,aux):
    return float(.55*expit(bert)+.20*expit(3*svm)+.20*local+.05*expit(3*aux))


def classify_review(text,language,v4=False):
    result=dict(model=V4_NAME if v4 else NAME,auto_filter=False,available=False,margin=None,label="unavailable")
    content=normalize(text)
    if language!="en" or len(content)<12:
        return dict(result,label="not_evaluated")
    try:
        if not (v4_status() if v4 else review_status())["available"]:
            return result
        bert=classify_social(text,language)
        if not bert["model"].startswith("SecureBERT") or bert["margin"] is None:
            return result
        pack=load_review()
        with LOCK:
            svm=float(_fallback()["pipeline"].decision_function([content])[0])
            sims=(pack["vec"].transform([content]) @ pack["bank"].T).toarray()[0]
            ind=np.argpartition(sims,-9)[-9:]
            weights=sims[ind]**4
            local=(float((weights*pack["labels"][ind]).sum())+.05)/(float(weights.sum())+.1)
            if v4:
                vec,_,classifier=load_auxiliary()
                aux=float(classifier.decision_function(vec.transform([content]))[0])
                score=blend_v4(bert["margin"],svm,local,aux)
                return dict(result,label=decide(score,.53,0),available=True,margin=score-.53,threshold=.53)
            score=float(np.dot(pack["weights"],[expit(bert["margin"]),expit(3*svm),local]))
            t=pack["threshold"]
            return dict(result,label=decide(score,t,pack["radius"]),available=True,
                        margin=score-t,threshold=t,review_radius=pack["radius"])
    except Exception as exc:
        logging.getLogger(__name__).warning("Review prediction failed (%s)",type(exc).__name__)
        return result
