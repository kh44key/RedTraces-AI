import json,hashlib,csv
from pathlib import Path
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dump(path,value):
    with Path(path).open('x',encoding='utf8') as f:json.dump(value,f,indent=2,ensure_ascii=False,allow_nan=False,default=lambda o:o.item())
def table(path,rows,header=None):
    with Path(path).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=header or list(rows[0]))
        w.writeheader()
        w.writerows(rows)
