"""Private local fine-tuning after documented approvals. No test scores or automatic promotion."""
import argparse,json,sys,time,math,random,os
from collections import Counter
from pathlib import Path
import numpy as np
from .starter import required
from .commonio import sha,dump,table
from .intake import groups
from .metrics import choose,summary
from ml.benchmark_social import parts
from ml.auxiliary_trial import prepare_aux,read_sample

BACKBONES={'securebert':'ehsanaghaei/SecureBERT','bertweet':'vinai/bertweet-base','deberta':'microsoft/deberta-v3-base','roberta':'FacebookAI/roberta-base'}
SEARCH=[dict(lr=1.3e-5,epochs=4,batch=8,accumulate=4,decay=.02,dropout=.1,length=112,weighted=False),
        dict(lr=2e-5,epochs=3,batch=8,accumulate=2,decay=.01,dropout=.2,length=128,weighted=True),
        dict(lr=1e-5,epochs=5,batch=8,accumulate=4,decay=.05,dropout=.1,length=64,weighted=False)]
def authorized(path,plan,scope):
    info=plan[scope]
    doc=path.parent/required(info,'document')
    if not doc.stat().st_size or sha(doc)!=required(info,'sha256') or info.get('approved') is not True:raise ValueError('Missing evidence for '+scope)
    return info

def dataset(root,private,path,plan):
    allow=authorized(path,plan,'base_training_and_evaluation')
    if sha(root/'social_v2.jsonl.gz')!=required(allow,'dataset_sha256'):raise ValueError('Training data changed')
    train,val,test=parts(root/'social_v2.jsonl.gz')
    aux,_=prepare_aux(read_sample(root/'auxiliary-dec22/kwon.xlsx'),train+val+test)
    additions=[]
    for rel in plan['batches']:
        f=path.parent/rel
        log=json.loads((f.parent/'review_log.json').read_text())
        if not log['approval_sha256'] or sha(f)!=log['approved_sha256']:raise ValueError('Unverified batch')
        for r in json.loads(f.read_text(encoding='utf8')):
            if (r['rights_status']!='approved_training' or r['language']!='en' or r['adjudicated_label'] not in ('0','1') or
                r['split']!='candidate' or not r['evidence'] or not r['normalized_text'].strip()):raise ValueError('Unresolved record')
            if r['annotation_method']=='pair_agreement':
                if not r['label_a']==r['label_b']==r['adjudicated_label']:raise ValueError('Unresolved disagreement')
            elif r['annotation_method']!='third_review' or len(set(log['reviewers']))<3:raise ValueError('Third review required')
            additions.append(r)
    if not additions and plan['experiment'] in ('E4','E5','E6','E7'):raise ValueError('No new approved labels')
    for experiment,source in [('E4','exchange'),('E5','cybattt'),('E7','production')]:
        if plan['experiment']==experiment and not any(r['source_dataset']==source for r in additions):raise ValueError('Missing target dataset')
    if plan['experiment']=='E6' and not any(r['adjudicated_label']=='0' for r in additions):raise ValueError('No approved negatives')
    if any(r['source_dataset']=='production' for r in additions):
        check=authorized(path,plan,'holdout_family_clearance')
        if check.get('reserved_sha256')!=sha(private/'reserved_private.json'):raise ValueError('Unverified holdout screen')
        allowed=set(json.loads((private/'reserved_private.json').read_text())['earlier'])
        if any(r['source_record_id'] not in allowed for r in additions if r['source_dataset']=='production'):raise ValueError('Holdout contamination')
    # Original benchmark kept unchanged. Screen additions against all partitions and each other.
    from .forum import forum_rows
    _,reserved_titles=forum_rows()
    fam,blocked=groups([r['text'] for r in additions],[r['incident'] for r in additions],train+val+test+aux+reserved_titles)
    if blocked or len(set(fam))!=len(fam):raise ValueError('Review related additions together before training')
    if plan.get('clean_baseline'):
        mask=json.loads((private/'mask.json').read_text())
        lock=json.loads((private/'selection.json').read_text())
        if sha(private/'mask.json')!=lock['files']['mask.json'] or allow['dataset_sha256']!=lock['environment']['input_sha256']:raise ValueError('Mask changed')
        drop=set(mask['remove'])
        train=[r for i,r in enumerate(train) if i not in drop]
    train.extend(dict(text=r['normalized_text'],label=int(r['adjudicated_label'])) for r in additions)
    return train,val

def run(root,private,path,out,arch,trial,seed):
    plan=json.loads(path.read_text(encoding='utf-8-sig'))
    cfg=SEARCH[trial]
    if plan['experiment'] in ('E3','E4','E5','E6','E7') and arch!='securebert':raise ValueError('Expected SecureBERT')
    if plan['experiment'] in ('E8','E9') and arch!=dict(E8='bertweet',E9='deberta')[plan['experiment']]:raise ValueError('Wrong experiment')
    train,val=dataset(root,private,path,plan)
    import torch,transformers
    from transformers import AutoTokenizer,AutoModelForSequenceClassification,get_linear_schedule_with_warmup
    checkpoint=path.parent/required(plan['snapshots'],arch)
    catalog=json.loads((private/'catalog.json').read_text())
    pinned=next(x for x in catalog if x['source']==BACKBONES[arch])
    if checkpoint.name!=pinned['revision'] or not checkpoint.is_dir():raise ValueError('Use the reviewed local revision from catalog.json')
    transformers.set_seed(seed)
    device='cuda' if torch.cuda.is_available() else 'cpu'
    options=dict(local_files_only=True,trust_remote_code=False)
    if arch=='bertweet':
        from transformers import BertweetTokenizer
        tok=BertweetTokenizer.from_pretrained(checkpoint,normalization=True,**options)
    else:tok=AutoTokenizer.from_pretrained(checkpoint,**options)
    model=AutoModelForSequenceClassification.from_pretrained(checkpoint,num_labels=2,hidden_dropout_prob=cfg['dropout'],attention_probs_dropout_prob=cfg['dropout'],**options).to(device)
    model.config.id2label={0:'LOW_RELEVANCE',1:'RELEVANT'}
    model.config.label2id={v:k for k,v in model.config.id2label.items()}
    out.mkdir(exist_ok=False)
    dump(out/'configuration.json',dict(plan=sha(path),arch=arch,source=pinned,config=cfg,seed=seed,torch=torch.__version__,transformers=transformers.__version__,
      n_train=len(train),n_validation=len(val),device=device,experiment=plan['experiment'],data_sha256=sha(root/'social_v2.jsonl.gz'),
      batches=[sha(path.parent/b) for b in plan['batches']],input_files={f.name:sha(f) for f in checkpoint.iterdir() if f.is_file()}))
    def encode(rs):
        texts=[r['text'] for r in rs]
        if arch=='bertweet':
            import re
            texts=[re.sub(r'\bURL\b','HTTPURL',re.sub(r'\bUSER\b','@USER',s)) for s in texts]
        return tok(texts,padding=True,truncation=True,max_length=cfg['length'],return_tensors='pt')['input_ids']
    a,b=encode(train),encode(val)
    def logits(t):
        t=t.to(device)
        return model(input_ids=t,attention_mask=t.ne(tok.pad_token_id).long()).logits.float()
    n=cfg['batch']
    y=torch.tensor([r['label'] for r in train],dtype=torch.long)
    truth=np.array([r['label'] for r in val])
    prior=np.load(private/'validation.npz')
    if not np.array_equal(prior['y'],truth):raise ValueError('Wrong validation split')
    baseline=(prior['x'][:,:4]@[.55,.20,.20,.05]>=.53).astype(int)
    floor=float(baseline[truth==1].mean())
    weight=(len(train)/(2*y.bincount().float())).to(device) if cfg['weighted'] else None
    opt=torch.optim.AdamW(model.parameters(),lr=cfg['lr'],weight_decay=cfg['decay'])
    steps=cfg['epochs']*math.ceil(len(train)/(n*cfg['accumulate']))
    schedule=get_linear_schedule_with_warmup(opt,int(steps*.06),steps)
    amp=device=='cuda'
    scaler=torch.amp.GradScaler('cuda',enabled=amp)
    hist=[];best=(-1,-1);stale=0
    for epoch in range(cfg['epochs']):
        start=time.perf_counter()
        model.train();losses=[]
        for block in torch.randperm(len(y)).split(n*cfg['accumulate']):
            opt.zero_grad(set_to_none=True)
            for ix in block.split(n):
                with torch.autocast(device,enabled=amp):
                    loss=torch.nn.functional.cross_entropy(logits(a[ix]),y[ix].to(device),weight=weight,reduction='sum')
                losses.append(float(loss.detach()))
                scaler.scale(loss/len(block)).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            scaler.step(opt);scaler.update();schedule.step()
        model.eval()
        inference=time.perf_counter()
        with torch.inference_mode():
            pred=torch.cat([logits(t).softmax(1)[:,1].cpu() for t in b.split(n)]).numpy().astype(float)
        end=time.perf_counter()
        cut=choose(truth,pred,floor)['threshold']
        res=summary(truth,pred,cut,baseline)
        record=dict(epoch=epoch+1,train_loss=sum(losses)/len(y),train_seconds=inference-start,validation_ms_row=1000*(end-inference)/len(val),**res)
        hist.append(record)
        dump(out/f'epoch-{epoch+1}.json',record)
        rank=(res['accuracy'],res['f1'])
        if rank>best:
            # Only write the newly created candidate location. Keep the previous production files untouched.
            model.save_pretrained(out/'candidate',safe_serialization=True)
            tok.save_pretrained(out/'candidate')
            selected=record;best=rank;stale=0
        else:stale+=1
        if stale==2:break
    table(out/'history.csv',hist)
    dump(out/'locked.json',dict(validation=selected,sha256={f.name:sha(f) for f in (out/'candidate').iterdir() if f.is_file()}))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['root','private','path','out']:p.add_argument(k,type=Path)
    p.add_argument('--arch',choices=BACKBONES,default='securebert')
    p.add_argument('--trial',type=int,choices=range(len(SEARCH)),default=0)
    p.add_argument('--seed',type=int,default=137)
    run(**vars(p.parse_args()))
