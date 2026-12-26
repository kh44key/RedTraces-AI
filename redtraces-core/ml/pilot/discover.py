"""Collect public catalogue and file metadata. No API keys, cookies or checkpoint downloads."""
import argparse,json,urllib.request,urllib.error,concurrent.futures,datetime
from pathlib import Path

repos=['behzadanksu/cybertweets','PEASEC/msexchange-server-cti-dataset','HudaLughbi/CybAttT','PEASEC/CySecAlert','jiancui-research/tweezers','viczong/cybersecurity_threat_severity_analysis','sergej-schultenkaemper/phishing-corpus','bigbases/CTI-ANN','ndionysus/twitter-cyberthreat-detection']
models=['ehsanaghaei/SecureBERT','vinai/bertweet-base','microsoft/deberta-v3-base','FacebookAI/roberta-base']
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'RedTraces-academic-inventory/1.0'}),timeout=24) as f:
        return json.load(f)
def inspect(name):
    r={'source':name,'retrieved':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        if name in models:
            m=get('https://huggingface.co/api/models/'+name)
            r.update(revision=m['sha'],license=m.get('cardData',{}).get('license'),files=[a['rfilename'] for a in m['siblings']])
        else:
            m=get('https://api.github.com/repos/'+name)
            r.update(canonical=m['full_name'],date_created=m['created_at'],branch=m['default_branch'],license=(m.get('license') or {}).get('spdx_id'))
            tree=get('https://api.github.com/repos/'+m['full_name']+'/git/trees/'+r['branch']+'?recursive=1')
            r.update(revision=tree['sha'],truncated=tree['truncated'],files=[(a['path'],a.get('size',0),a['sha']) for a in tree['tree'] if a['type']=='blob' and a['path'].lower().endswith(('.csv','.tsv','.zip','.json','.xlsx','.md','.txt','.jsonl','.gz','.pkl','.parquet','.rar','license'))][:400])
    except Exception as e:r['error']=str(e)[:120]
    print(name,r.get('error','ok'),flush=True)
    return r
if __name__=='__main__':
    import sys
    with Path(sys.argv[1]).open('x',encoding='utf8') as f,concurrent.futures.ThreadPoolExecutor(4) as pool:
        json.dump(list(pool.map(inspect,repos+models)),f,indent=2)
