"""Fail closed on schema drift and preserve all kit protections when the OOF comparator is unavailable."""
import sys,tempfile,importlib.util,subprocess
from pathlib import Path
from .kit_run import adapter,KIT,verify
from ml.pilot.commonio import dump

def run(out):
    kit=out/'kit'
    src=kit/'try_stack.py'
    copy=kit/'try_stack_compatible.py'
    verify(src,KIT)
    original=src.read_text(encoding='utf8')
    if adapter(original)!=copy.read_text(encoding='utf8'):raise ValueError('Unreviewed adapter changes')
    spec=importlib.util.spec_from_file_location('local_checked_adapter',copy)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    a='id,group_id,split,fold,label,v6,use_status,p_a,p_b\na,x,oof,0,1,,train_approved,.1,.2\nb,y,oof,1,0,,train_approved,.9,.7\n'
    b=a.replace(',oof,0,',',validation,heldout,').replace(',oof,1,',',validation,heldout,').replace('train_approved','evaluation_approved')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        p=Path(tmp)/'fixture.csv'
        def check(text,role='oof',blocked=()):
            p.write_text(text,encoding='utf8')
            return mod.load(p,2,role,set(blocked))
        train=check(a)
        valid=check(b.replace(',,',',1,'),'validation')
        malformed=[(b,'validation',()),(a,'oof',{'a'}),(a.replace(',,',',1,'),'oof',()),
            (a.replace('train_approved','review_only'),'oof',()),(a.replace('.1','nan'),'oof',()),
            (a.replace('b,y','b,x'),'oof',()),(a.replace('a,x',',x'),'oof',()),
            (a.replace('.7',''),'oof',()),(a.replace('b,y','a,y'),'oof',()),
            (a.replace('0,1,,','0,uncertain,,'),'oof',()),(a.replace('x,oof','x,validation'),'oof',())]
        for args in malformed:
            try:check(*args)
            except ValueError:pass
            else:raise ValueError('Adapter accepted invalid fixture')
        try:mod.check_pair(train,valid)
        except ValueError:pass
        else:raise ValueError('Adapter accepted overlapping validation')
    dump(out/'adapter_tests.json',dict(invalid_inputs_rejected=len(malformed)+1,valid_roles=2,unchanged_fit_code=True))
    print('All schema protections validated')
if __name__=='__main__':run(Path(sys.argv[1]))
