"""Controlled TF-IDF variants. Select and calibrate on validation only. Never save a serving model."""
import json
import sys
from pathlib import Path
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.svm import LinearSVC

from ml.benchmark_social import parts, metrics


def main(dataset, out):
    train, validation, test = parts(dataset)
    def xy(rows):
        return [r["text"] for r in rows], np.array([r["label"] for r in rows])
    x,y = xy(train)
    v,truth = xy(validation)
    results = []
    best = None
    for analyzer, weighting in (("char_wb",None), ("char",None), ("char_wb","balanced")):
        features = FeatureUnion([
            ("w",TfidfVectorizer(ngram_range=(1,2), min_df=2,sublinear_tf=True)),
            ("c",TfidfVectorizer(analyzer=analyzer, ngram_range=(3,5),min_df=3,
                                  max_features=100000, sublinear_tf=True))])
        m = features.fit_transform(x)
        model = LinearSVC(C=.15,dual=True,class_weight=weighting,random_state=42,max_iter=4000).fit(m,y)
        scores = model.decision_function(features.transform(v))
        grid = [dict(metrics(truth,scores>=t), threshold=float(t)) for t in np.arange(-.3,.31,.02)]
        chosen = max((r for r in grid if r["recall"]>=.8),key=lambda r:(r["accuracy"],r["macro_f1"]))
        results.append(dict(analyzer=analyzer,weighting=weighting,validation=chosen))
        rank = chosen["accuracy"],chosen["macro_f1"]
        if best is None or rank > best[0]:
            best = rank, model, features, scores, len(results)-1
        print(analyzer, weighting, chosen["accuracy"],flush=True)
    _, model, features, scores, index = best
    calibrator = LogisticRegression().fit(scores[:,None],truth)
    # Lock decisions before computing any test prediction.
    threshold = results[index]["validation"]["threshold"]
    texts,labels = xy(test)
    margins = model.decision_function(features.transform(texts))
    result = metrics(labels,margins>=threshold)
    result.update(brier=brier_score_loss(labels,calibrator.predict_proba(margins[:,None])[:,1]))
    with out.open("x",encoding="utf8") as stream:
        json.dump(dict(sklearn=sklearn.__version__,candidates=results,chosen=index,test=result),stream,indent=2)


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
