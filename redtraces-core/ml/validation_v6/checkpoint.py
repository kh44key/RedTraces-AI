"""Private, immutable snapshot of linked components and operating points."""
from pathlib import Path
import sys,shutil
from ml.pilot.commonio import sha,dump
from .export import load
def run(root,prev,out):
    cfg=load(out/'frozen.json')
    folder=out/'checkpoint'
    folder.mkdir(exist_ok=False)
    pins={}
    def copy(src,rel,expected):
        if sha(src)!=expected:raise ValueError('Changed input')
        dst=folder/rel
        dst.parent.mkdir(exist_ok=True,parents=True)
        if dst.exists():raise FileExistsError(dst)
        shutil.copyfile(src,dst)
        if sha(dst)!=expected:raise ValueError('Failed copy')
        pins[rel]=expected
    for k,h in cfg['model_files'].items():
        if k.startswith('runtime/rt_social_v3/') or k in ('runtime/social.joblib','runtime/review-v1.joblib','runtime/kwon-v4.joblib'):
            copy(root/k,k,h)
    for f in ['frozen.json','bank_masks.json','configs.json']:
        copy(out/f,f,sha(out/f))
    copy(prev/'mask.json','mask.json',cfg['prior_mask_sha256'])
    dump(folder/'sha256.json',pins)
    print(len(pins),'verified snapshot files')
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
