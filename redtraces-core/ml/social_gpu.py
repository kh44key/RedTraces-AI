"""Run with %run social_gpu.py in Colab after uploading social_v2.jsonl.gz."""
from pathlib import Path
import gzip, json, re, random, shutil
import numpy as np
import torch
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, confusion_matrix
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

def key(r):
    return re.sub(r"\W+", " ", r["text"].casefold()).strip()

def read_splits(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        data = [json.loads(s) for s in f]
    tr,va,te = ([r for r in data if r["split"]==s] for s in ("train","validation","test"))
    protected = set(map(key, te))
    va = [r for r in va if key(r) not in protected]
    assert not set(map(key,tr)) & (protected | set(map(key,va)))
    assert len(te)==2550 and len(tr)>9000 and len(va)>2000
    return tr,va,te

def evaluate(y,probs,t):
    p=probs>=t
    return dict(threshold=float(t),accuracy=float(accuracy_score(y,p)),precision=float(precision_score(y,p,zero_division=0)),
                recall=float(recall_score(y,p)),macro_f1=float(f1_score(y,p,average="macro")),
                confusion=confusion_matrix(y,p,labels=[0,1]).tolist())

def run():
    torch.manual_seed(42)
    random.seed(42)
    np.random.seed(42)
    assert torch.cuda.is_available(), "Select GPU in Colab"
    tr,va,te=read_splits("social_v2.jsonl.gz")
    checkpoint="ehsanaghaei/SecureBERT"
    print("Social v2 |",torch.cuda.get_device_name(0),"| train, tuning, test:",len(tr),len(va),len(te),flush=True)
    tok=AutoTokenizer.from_pretrained(checkpoint)
    net=AutoModelForSequenceClassification.from_pretrained(checkpoint,num_labels=2).cuda()
    net.config.id2label={0:"LOW_RELEVANCE",1:"RELEVANT"}
    net.config.label2id={v:k for k,v in net.config.id2label.items()}
    def encode(rows):
        return [(ids,r["label"]) for ids,r in zip(tok([r["text"] for r in rows],max_length=112,truncation=True)["input_ids"],rows)]
    def batches(rows,n=32):
        for i in range(0,len(rows),n):
            ids,labels=zip(*rows[i:i+n])
            x=tok.pad({"input_ids":list(ids)},padding=True,pad_to_multiple_of=8,return_tensors="pt")
            yield x.to("cuda"),torch.tensor(labels,device="cuda")
    @torch.no_grad()
    def predict(rows):
        net.eval()
        with torch.autocast("cuda",dtype=torch.float16):
            probs=torch.cat([net(**x).logits.float().softmax(1)[:,1] for x,_ in batches(rows,64)])
        return np.array([r[1] for r in rows]),probs.cpu().numpy()
    train,valid=encode(tr),encode(va)
    opt=torch.optim.AdamW(net.parameters(),lr=2e-5,weight_decay=.01)
    steps=((len(train)+31)//32)*3
    schedule=get_linear_schedule_with_warmup(opt,int(.08*steps),steps)
    scaler=torch.amp.GradScaler("cuda")
    folder=Path("rt_social_securebert_v2")
    folder.mkdir(exist_ok=True)
    best=(-1,-1)
    report={"domain":"CyberTweets 2018; not Telegram or forum accuracy","source":checkpoint,
            "rows":[len(tr),len(va),len(te)],"validation":[]}
    for epoch in range(1,4):
        random.shuffle(train)
        net.train()
        for i,(x,y) in enumerate(batches(train)):
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda",dtype=torch.float16):
                loss=net(**x,labels=y).loss
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            scaler.step(opt)
            scaler.update()
            schedule.step()
            if i%100==0: print("epoch",epoch,"batch",i,"loss",round(loss.item(),4),flush=True)
        y,pr=predict(valid)
        grid=[evaluate(y,pr,t) for t in np.linspace(.2,.8,61)]
        chosen=max([m for m in grid if m["recall"]>=.80] or grid,key=lambda m:(m["accuracy"],m["macro_f1"]))
        report["validation"].append(chosen)
        print("VALIDATION",epoch,chosen,flush=True)
        if (chosen["accuracy"],chosen["macro_f1"])>best:
            best=(chosen["accuracy"],chosen["macro_f1"])
            report.update(epoch=epoch,threshold=chosen["threshold"])
            net.save_pretrained(folder)
            tok.save_pretrained(folder)
    net=AutoModelForSequenceClassification.from_pretrained(folder).cuda()
    y,pr=predict(encode(te))
    report["test"]=evaluate(y,pr,report["threshold"])
    (folder/"results.json").write_text(json.dumps(report,indent=2))
    print("FINAL_SOCIAL_V2",json.dumps(report),flush=True)
    shutil.make_archive(str(folder),"zip",folder)
    print("Saved rt_social_securebert_v2.zip",flush=True)

if __name__=="__main__":
    run()
