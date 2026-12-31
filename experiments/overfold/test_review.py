"""Round 1 independent review counterexamples, with bindings recomputed."""
import json
import shutil
import pytest
from .study import default_run,simulate,write,sha
from .audit import replay,check,transcript
from .report import export


def small():
    r=default_run();r['mesh'].update(n=16,m=8);r['loads']=[0.]
    return r


def rebind(p,key,file):
    b=json.loads((p/'binding.json').read_text());b[key]=sha(p/file);write(p/'binding.json',b)


def test_loose_force_cannot_be_displayed(tmp_path):
    r=small();r['loads']=[0.,.04,.24];r['solver'].update(maxiter=1,gradient_accept=1.)
    p=tmp_path/'case';simulate(r,p,tmp_path/'native');replay(p,tmp_path/'replay')
    frames=export(tmp_path)['runs'][0]['frames']
    assert frames[0]['P'] is not None
    assert frames[-1]['force']>1e-7 and not frames[-1]['candidate'] and frames[-1]['P'] is None


@pytest.mark.parametrize('field,value',[('guard',{'double_area_floor':2}),('activation',.00003+1e-6),('stiffness',99),('certified_clearance',.00005)])
def test_rebound_semantic_lie_refused(tmp_path,field,value):
    p=tmp_path/'case';simulate(small(),p,tmp_path/'native')
    c=json.loads((p/'config.json').read_text())
    if field=='guard':c['guard'].update(value)
    else:c[field]=value
    write(p/'config.json',c);rebind(p,'config','config.json')
    with pytest.raises(ValueError,match='safety parameter'):replay(p,tmp_path/'replay')
    assert not (p/'replay.json').exists()


def test_replay_compares_reconstructed_config(tmp_path,monkeypatch):
    import sys
    audit=sys.modules[replay.__module__]
    p=tmp_path/'case';simulate(small(),p,tmp_path/'native');original=audit.simulate
    def different(*args,**kw):
        result=original(*args,**kw);f=args[1]/'config.json';c=json.loads(f.read_text());c['guard']['double_area_floor']=2;write(f,c);return result
    monkeypatch.setattr(audit,'simulate',different)
    with pytest.raises(ValueError,match='configuration mismatch'):replay(p,tmp_path/'replay')
    assert not (p/'replay.json').exists()


def test_swapped_evidence_cannot_receive_receipt(tmp_path,monkeypatch):
    import sys
    audit=sys.modules[replay.__module__]
    p=tmp_path/'case';simulate(small(),p,tmp_path/'native');original=audit.simulate
    def swap(*args,**kw):
        result=original(*args,**kw)
        rows=[json.loads(x) for x in (p/'trials.jsonl').read_text().splitlines()];del rows[2]
        for i,r in enumerate(rows):r['index']=i
        (p/'trials.jsonl').write_text(''.join(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n' for r in rows))
        receipt,*_=transcript(rows,.00004);m=json.loads((p/'history.json').read_text());m['transcript']=receipt;write(p/'history.json',m)
        b=json.loads((p/'binding.json').read_text());b.update(receipt,history=sha(p/'history.json'),trials=sha(p/'trials.jsonl'));write(p/'binding.json',b)
        return result
    monkeypatch.setattr(audit,'simulate',swap)
    with pytest.raises(ValueError,match='evidence changed during replay'):replay(p,tmp_path/'replay')
    assert not (p/'replay.json').exists()


def test_credential_event_count_is_required(tmp_path):
    p=tmp_path/'case';simulate(small(),p,tmp_path/'native');replay(p,tmp_path/'replay')
    f=p/'replay.json';r=json.loads(f.read_text());r['events']=0;write(f,r)
    with pytest.raises(ValueError,match='stale replay credential'):export(tmp_path)
