"""Contextual BIO entity tags, trained separately from document relevance."""
from functools import lru_cache
import re
import joblib

def compact(matrix):
    if max(matrix.shape[1],matrix.nnz) >= 2**31:
        raise ValueError("Batch too large for LinearSVC")
    matrix.indices=matrix.indices.astype("int32",copy=False)
    matrix.indptr=matrix.indptr.astype("int32",copy=False)
    return matrix

LABELS={"ORG":"organization","GROUP":"actor","MALWARE":"malware","TOOL":"tool","TECHNIQUE":"action"}

def features(tokens):
    padded=["<BOS>",*tokens,"<EOS>"]
    for i,word in enumerate(tokens,1):
        w=word.lower()
        shape=re.sub(r"[0-9]","0",re.sub(r"[A-Z]","A",re.sub(r"[a-z]","a",word)))
        prev,nxt=padded[i-1].lower(),padded[i+1].lower()
        yield {"word":w,"shape":shape[:16],"compact":re.sub(r"(.)\1+",r"\1",shape),
               "capital":word.istitle(),"caps":word.isupper(),"digit":any(c.isdigit() for c in word),
               "pre":w[:3],"end":w[-3:],"pre4":w[:4],"end4":w[-4:],
               "before":prev,"after":nxt,"context":prev+"|"+nxt,
               "left":prev+"|"+w,"right":w+"|"+nxt,"first":i==1}

def spans(tags):
    active=None
    for i,tag in enumerate([*tags,"O"]):
        if active and tag!="I-"+active[0]:
            yield (*active,i)
            active=None
        if tag!="O" and active is None:
            active=(tag[2:],i)

@lru_cache(maxsize=1)
def trained():
    try:
        return joblib.load("/opt/social-model/ner.joblib")
    except (OSError,ValueError,ImportError,EOFError):
        return None

def augment(rows):
    bundle=trained()
    if not bundle: return
    for n in range(0,len(rows),60):
        # Model scope is English. Unknown-language records retain catalog-only matches.
        part=[r for r in rows[n:n+60] if r["language"]=="en"]
        words=[re.findall(r"\w+(?:[-.]\w+)*|[^\w\s]",r["_text"])[:250] for r in part]
        if not any(words): continue
        X=bundle["vectorizer"].transform(f for seq in words for f in features(seq))
        tags=bundle["model"].predict(compact(X))
        offset=0
        for row,seq in zip(part,words):
            seen={e["name"].lower() for e in row["entities"]}
            for cls,a,b in spans(tags[offset:offset+len(seq)]):
                name=" ".join(seq[a:b])
                if (len(row["entities"])>=25 or len(name)<3 or len(name)>65 or name.lower() in seen
                        or not any(c.isalpha() for c in name) or re.search(r"[@:/]|\d{6}|https?|\[redacted\]",name,re.I)): continue
                row["entities"].append(dict(kind=LABELS[cls],name=name,basis="AnnoCTR BIO",id=""))
                seen.add(name.lower())
            offset+=len(seq)
