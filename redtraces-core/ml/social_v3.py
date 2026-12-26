"""Colab: run next to social_gpu.py, social_v2.jsonl.gz, and the v2 checkpoint."""
import json
import random
from pathlib import Path

import numpy as np
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup
from social_gpu import evaluate, read_splits


def choose(y, scores):
    # Vectorized validation threshold search with a recall floor.
    ts = np.arange(.20, .801, .01)
    pred = scores[:, None] >= ts
    acc = (pred == y[:, None]).mean(0)
    recall = pred[y == 1].mean(0)
    i = np.argmax(np.where(recall >= .8, acc, -1))
    return evaluate(y, scores, float(ts[i]))


def main():
    assert torch.cuda.is_available()
    random.seed(137)
    torch.manual_seed(137)
    np.random.seed(137)
    out = Path("rt_social_v3")
    out.mkdir(exist_ok=True)
    train, valid, test = read_splits("social_v2.jsonl.gz")
    print("V3: unchanged labels; train/validation/test", len(train), len(valid), len(test), flush=True)
    tok = AutoTokenizer.from_pretrained("rt_social_securebert_v2")
    def encode(rows):
        ids = tok([r["text"] for r in rows], max_length=112, truncation=True)["input_ids"]
        return [(x, r["label"]) for x, r in zip(ids, rows)]
    def batches(rows, size=32):
        for i in range(0, len(rows), size):
            x,y = zip(*rows[i:i+size])
            yield tok.pad({"input_ids":list(x)}, padding=True, pad_to_multiple_of=8,
                          return_tensors="pt").to("cuda"), torch.tensor(y,device="cuda")
    @torch.no_grad()
    def predict(model, data):
        model.eval()
        with torch.autocast("cuda",dtype=torch.float16):
            return torch.cat([model(**x).logits.float().softmax(1)[:,1]
                              for x,_ in batches(data,64)]).cpu().numpy()
    def load(name):
        return AutoModelForSequenceClassification.from_pretrained(name,num_labels=2).cuda()
    train_ids, valid_ids = encode(train), encode(valid)
    y = np.array([r["label"] for r in valid])
    net = load("ehsanaghaei/SecureBERT")
    net.config.id2label = {0:"LOW_RELEVANCE",1:"RELEVANT"}
    net.config.label2id = {v:k for k,v in net.config.id2label.items()}
    opt = torch.optim.AdamW(net.parameters(), lr=1.3e-5, weight_decay=.02)
    steps = ((len(train)+31)//32)*4
    schedule = get_linear_schedule_with_warmup(opt, int(.06*steps), steps)
    scaler = torch.amp.GradScaler("cuda")
    best = (-1,-1)
    history = []
    for epoch in range(1,5):
        random.shuffle(train_ids)
        net.train()
        for i,(x,target) in enumerate(batches(train_ids)):
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda",dtype=torch.float16):
                logits = net(**x).logits
                loss = torch.nn.functional.cross_entropy(logits, target, label_smoothing=.06)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            scaler.step(opt)
            scaler.update()
            schedule.step()
            if i%140==0:
                print("epoch",epoch,"batch",i,"loss",round(loss.item(),4),flush=True)
        scores = predict(net,valid_ids)
        result = choose(y,scores)
        history.append(result)
        print("VALIDATION",epoch,result,flush=True)
        rank = result["accuracy"],result["macro_f1"]
        if rank>best:
            best=rank
            best_epoch=epoch
            best_valid=scores
            net.save_pretrained(out)
            tok.save_pretrained(out)
    del opt, schedule, net
    svm = Pipeline([("features",FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=3,sublinear_tf=True,max_features=100000))])),
        ("classifier",LinearSVC(C=.15,random_state=42,dual=True,max_iter=4000))])
    svm.fit([r["text"] for r in train],[r["label"] for r in train])
    def lexical(rows):
        return 1/(1+np.exp(-3*svm.decision_function([r["text"] for r in rows])))
    prev = load("rt_social_securebert_v2")
    base = predict(prev,valid_ids)
    lex = lexical(valid)
    grid = []
    for a in range(0,11):
        for b in range(0, min(5,10-a)+1):
            weights = [a/10, (10-a-b)/10, b/10]
            stats = choose(y, np.dot(weights, [base,best_valid,lex]))
            if stats["recall"]>=.8:
                grid.append((stats,weights))
    val, weights = max(grid,key=lambda p:(p[0]["accuracy"],p[0]["macro_f1"]))
    print("LOCKED",best_epoch,weights,val,flush=True)
    te = encode(test)
    yt = np.array([r["label"] for r in test])
    p = predict(load(out),te)
    q = np.dot(weights,[predict(prev,te),p,lexical(test)])
    report = dict(domain="CyberTweets 2018, reused benchmark; not independent deployment validation",
        validation=history,epoch=best_epoch,weights_v2_v3_svm=weights,ensemble_validation=val,
        standalone_test=evaluate(yt,p,history[best_epoch-1]["threshold"]),
        ensemble_test=evaluate(yt,q,val["threshold"]))
    (out/"results.json").write_text(json.dumps(report,indent=2))
    print("FINAL V3",report["standalone_test"],"COMBINED",report["ensemble_test"],flush=True)


if __name__=="__main__":
    main()
