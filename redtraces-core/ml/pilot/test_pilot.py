"""No social posts or real reviewer decisions. Abstract fixtures live only in temporary test paths."""
import json,csv
from pathlib import Path
import pytest
import numpy as np
from .commonio import dump,sha
from .starter import safe,write_csv
from .intake import assign,groups,sanitize,BLIND,extra
from .review import workflow,read
from .metrics import choose,summary,thresholds
from .train import authorized
from .features import clean
from .select import score,linear
from .evaluate import groupstats

def test_thresholds():
    y=np.array([1,0,1,0,1]);p=np.array([.49,.49,.99,.1,.48])
    for r in thresholds(y,p):
        pred=p>=r['threshold']
        assert r['accuracy']==np.mean(y==pred)
        assert r['fn']==np.sum((y==1)&~pred)
    assert choose(y,p,1)['recall']==1
    with pytest.raises(ValueError):thresholds(y,p*np.nan)
    with pytest.raises(ValueError):thresholds(y,[1,0])

def test_no_abstention():
    p=score(linear([.5,.5],[0,1]),np.array([[0,1],[1,0],[1,1],[0,0]]))
    m=summary(np.array([1,0,1,0]),p,.5,np.array([0,0,0,0]))
    assert m['coverage']==1 and m['fixed']==2 and m['broken']==1 and m['net']==1
    with pytest.raises(ValueError):summary(np.array([0,1]),np.array([.3,np.nan]),.5,np.zeros(2))

def test_cleanup():
    assert 'CVE-2024-1234' in clean('rt USER: #CVE-2024-1234')
    assert 'foo@' not in sanitize('foo@example.invalid @foo https://example.invalid')
    assert safe(' =12')=="' =12"

def test_connected_groups():
    fam,excluded=groups(['alpha delta gamma','RT @src: alpha delta gamma','second family','unrelated input'],
                       ['','incident','incident',''],[dict(text='alpha delta gamma')])
    assert fam[0]==fam[1]==fam[2] and fam[0] in excluded and fam[3] not in excluded
    fam,b=groups(['one CVE-2024-1234','two CVE-2024-1234'],['',''],[])
    assert fam[0]==fam[1]

def test_conflicts():
    r=[dict(text='term with punctuation'+t,label=v) for t,v in [('!',0),('!',1),('?',1)]]
    result,_=groupstats('unit',r,[],[],[])
    assert result['normalized']['minimum_errors']==1 and result['text']['conflicting_rows']==2

def test_quota():
    rows=[dict(_eligible=['promotion','disagreement'],sampling_category='',model_confidence=.55,id=i) for i in range(600)]
    picked,s=assign(rows)
    assert len(picked)==len({r['id'] for r in picked})==500
    assert s['random_production']==0 and s['promotion']==250

def test_review_gate(tmp_path):
    q=tmp_path
    dump(q/'provenance.json',[dict(id=str(i),text='fixture '+str(i),source_dataset='fixture') for i in range(3)])
    for k,labels in zip('ab',[['1','0','uncertain'],['1','1','uncertain']]):
        write_csv(q/f'annotation_reviewer_{k}.csv',BLIND,[(str(i),'fixture '+str(i),v,'fixture') for i,v in enumerate(labels)])
    with pytest.raises(ValueError):workflow(q,q/'skip',['same','SAME'])
    stats=workflow(q,q/'r',['x','y'])
    assert stats['disagreements']==1 and stats['uncertain_either']==1 and stats['adjudication_needed']==2
    assert not stats['accepted']
    write_csv(q/'third.csv',BLIND,[('1','fixture 1','0','fixture'),('2','fixture 2','uncertain','fixture')])
    stats=workflow(q,q/'r2',['x','y','z'],q/'third.csv')
    assert stats['unresolved']==1 and not stats['accepted']
    dump(q/'scope.json',{'queue_sha256':sha(q/'provenance.json'),'grants':[dict(training_document='third.csv',training_sha256=sha(q/'third.csv'),
         training_authorized=True,approved_ids=['0','1','2'],english_verified_ids=['0','1','2'],source='fixture')]})
    stats=workflow(q,q/'r3',['x','y','z'],q/'third.csv',q/'scope.json')
    assert stats['accepted']=={'0':1,'1':1}

def test_changed_text(tmp_path):
    f=tmp_path/'bad.csv'
    write_csv(f,BLIND,[('key','altered','1','')])
    with pytest.raises(ValueError):read(f,{'key':{'text':'fixture'}})

def test_rights(tmp_path):
    p=tmp_path/'spec.json'
    dump(p,dict(sources=[dict(format='exchange',review_document='absent',review_authorized=False)]))
    with pytest.raises(ValueError):list(extra(p,tmp_path))
    with pytest.raises(ValueError):authorized(p,dict(scope=dict(document='spec.json',sha256=sha(p),approved=False)),'scope')

def test_no_overwrite(tmp_path):
    p=tmp_path/'data.json';dump(p,{})
    with pytest.raises(FileExistsError):dump(p,{'change':1})
    assert json.loads(p.read_text())=={}

def test_keep_vulnerability_identifiers():
    assert 'CVE-2024-12345' in sanitize('CVE-2024-12345 patch')
    assert '123456789' not in sanitize('call 123456789')

def test_forum_holdout():
    from .forum import forum_rows
    rows,refs=forum_rows()
    assert len(rows)==2124 and len(refs)==487
    assert all(not row[5] and not row[-1] for row in rows)
    assert all(set(r)=={'text'} for r in refs)

def test_redact_routes():
    for t in ['test.onion','test.us','test.in','https://test.invalid','foo@bar.net']:
        assert t not in sanitize(t)

def test_duplicate_id(tmp_path):
    f=tmp_path/'duplicate.csv'
    write_csv(f,BLIND,[('id','fixture','1',''),('id','fixture','1','')])
    with pytest.raises(ValueError):read(f,{'id':{'text':'fixture'}})
