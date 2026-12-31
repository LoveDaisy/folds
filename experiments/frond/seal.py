"""Hash seal plus raw-coordinate checks for all viewer consumers; works under -O."""
import argparse
import json
from pathlib import Path
import numpy as np
from .study import sha,write,REPO
from .audit import require,close,measure,check
from .plot import load
from .inputs import verified_inputs, derived_close, LEGACY_MANIFEST_SHA256, json_types, certificate_types, frame_types

HERE=Path(__file__).resolve().parent
HISTORICAL=HERE/'historical-sources'
BINDING=HERE/'source-binding.json'


def verify_display(root):
    root=Path(root);display=json.loads((root/'display.json').read_text())
    require(display['schema']=='frond.display/1','display schema')
    paths={p.name:p for p in root.iterdir() if (p/'history.npz').exists()}
    require(bool(paths),'no archives')
    require(set(paths)=={r['id'] for r in display['runs']} and len(paths)==len(display['runs']),'display run set')
    for r in display['runs']:
        path=paths[r['id']];a,m=load(path);mesh,_,_=verified_inputs((path/'config.json').read_bytes(),a)
        require(r['archive_sha256']==sha(path/'history.npz') and r['config_sha256']==sha(path/'config.json'),'display source binding')
        for key,raw in dict(X='X',F='F',fixed='fixed',free='boundary_free',rim='boundary_rim').items():
            json_types(r[key],a[raw].tolist(),'display '+key)
            require(np.array_equal(r[key],a[raw]),'display '+key)
        require(len(r['frames'])==len(a['P']),'display frame count')
        for i,f in enumerate(r['frames']):
            meta=m['frames'][i];frame_types(meta)
            certificate_types(f['geometry'],'display geometry')
            for key,value in dict(frame=i,q=0.,P=a['P'][i].tolist(),force=0.,candidate=True,stability='not_assessed').items():
                json_types(f[key],value,'display '+key)
            require(f['frame']==i and f['q']==meta['q'],'display frame identity')
            require(np.array_equal(f['P'],a['P'][i]),'display P')
            require(f['force']==meta['solver']['free_gradient_inf'],'display force')
            require(f['candidate']==meta['candidate'] and f['geometry']==meta['geometry'] and f['stability']=='not_assessed','display classification')
            verify_measurement(f['measurement'],measure(mesh,a['P'][i]))
    return True


def verify_measurement(actual, expected):
    """Only independently computed continuous readouts get roundoff allowance."""
    require(set(actual)==set(expected),'display measurement fields')
    json_types(actual,expected,'display measurement')
    for key, value in expected.items():
        if key in ('residual_peak_ids','residual_valley_ids'):
            require(type(actual[key]) is list and all(type(v) is int for v in actual[key])
                    and actual[key]==value,'display measurement '+key)
        else:derived_close(actual[key],value,'display measurement '+key)


def source_files():
    return sorted([p for p in HERE.iterdir() if p.is_file()] +
                  [p for p in HISTORICAL.iterdir() if p.is_file()])


def source_map():
    return {p.relative_to(REPO).as_posix():sha(p) for p in source_files()}


def verify_sources():
    """Bind current executable sources independently of historical permission."""
    binding=json.loads(BINDING.read_text())
    current=source_map();current.pop(BINDING.relative_to(REPO).as_posix())
    require(binding==dict(schema='frond.source-binding/1',sources=current),'current source binding changed')
    history=json.loads((HISTORICAL/'manifest.json').read_text())
    require(history['schema']=='frond.historical-sources/1' and history['archive_manifest_sha256']==LEGACY_MANIFEST_SHA256,'historical manifest identity')
    for name,digest in history['sources'].items():
        require(sha(HISTORICAL/(digest+'.txt'))==digest,'historical source snapshot changed: '+name)
    return history


def file_map(root):
    root=Path(root)
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(root.rglob('*'))
            if p.is_file() and p!=root/'manifest.json'}


def manifest(root):
    verify_sources()
    return dict(schema='frond.seal/2',files=file_map(root),sources=source_map())


def verify(root):
    root=Path(root);expected=json.loads((root/'manifest.json').read_text())
    historical=verify_sources()
    if expected.get('schema')=='frond.seal/1':
        # Permission belongs to this exact old seal, never to new archives that
        # happen to cite the same historical source hashes.
        require(sha(root/'manifest.json')==LEGACY_MANIFEST_SHA256,'unrecognized historical manifest')
        require(expected['sources']==historical['sources'],'historical source set')
        require(expected['files']==file_map(root),'manifest changed')
    else:require(expected==manifest(root),'manifest changed')
    verify_display(root)
    return expected


def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--write',action='store_true');a=p.parse_args()
    if a.write:
        require(not (a.root/'manifest.json').exists(),'refuse resealing an existing archive')
        for path in sorted(p for p in a.root.iterdir() if (p/'history.npz').exists()):check(path)
        verify_display(a.root)
        write(a.root/'manifest.json',manifest(a.root))
    result=verify(a.root);print('sealed / verified',len(result['files']),'files and',len(result['sources']),'local sources')


if __name__=='__main__':main()
