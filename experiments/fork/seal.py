"""Byte integrity only; the physics receipts remain separate and explicit."""
import argparse
import json
from pathlib import Path
from experiments.ruffle.study import sha,write_json,REPO
from .audit import require,input_bindings,verification_sources,ARCHIVE_FILES
from .production import verify as verify_production

HERE=Path(__file__).resolve().parent


def collect():
    files={str(p.relative_to(REPO)):sha(p) for p in sorted(HERE.rglob('*'))
           if p.is_file() and '__pycache__' not in p.parts and p.name!='manifest.json'}
    # Bind all directly/transitively imported physical and archive machinery.
    common=json.loads((HERE/'data/v1/runs/common/history.json').read_text())
    names=set(common['config']['code_sha256'])|{'src/folds/ruffle_check_v1.py','src/folds/__init__.py'}
    historical=json.loads((HERE/'data/v1/historical.json').read_text())
    require(set(historical['source_sha256'])==ARCHIVE_FILES,'historical archive inventory')
    names.update('experiments/ruffle/data/v1/runs/refined/'+name for name in ARCHIVE_FILES)
    dependencies=[REPO/name for name in sorted(names)]
    return dict(files=files,dependencies={str(p.relative_to(REPO)):sha(p) for p in dependencies})


def snapshot_bindings(snapshot,receipts):
    # Validate the exact hashes about to be signed, not an earlier read alone.
    for dataset,receipt in receipts.items():
        for name,digest in receipt['input_sha256'].items():
            require(snapshot['files'].get('experiments/fork/data/'+dataset+'/'+name)==digest,'snapshot differs from audited inputs')


def seal(write=False):
    path=HERE/'manifest.json'
    if write:
        receipts={}
        for dataset,kind in [('v1','fork'),('dense-step','fork'),('planar-v1','planar'),('small-v2','fork')]:
            root=HERE/'data'/dataset
            verify_production(root,kind)
            receipt=json.loads((root/'verification.json').read_text())
            require(receipt.get('verification_code_sha256')==verification_sources(planar=kind=='planar'),'stale verification code')
            require(receipt.get('production_sha256')==sha(root/'production.json'),'stale production receipt')
            if kind=='fork':
                require(receipt['input_sha256']==input_bindings(root,json.loads((root/'index.json').read_text())),'stale audited inputs')
        for receipt,bindings in [('data/v1/verification.json',{'index_sha256':'data/v1/index.json','geometry_sha256':'data/v1/geometry.bin','checker_sha256':'audit.py'}),
             ('data/dense-step/verification.json',{'index_sha256':'data/dense-step/index.json','geometry_sha256':'data/dense-step/geometry.bin','checker_sha256':'audit.py'}),
             ('data/small-v2/verification.json',{'index_sha256':'data/small-v2/index.json','geometry_sha256':'data/small-v2/geometry.bin','checker_sha256':'audit.py'}),
             ('data/planar-v1/verification.json',{'diagnosis_json_sha256':'data/planar-v1/diagnosis.json','diagnosis_npz_sha256':'data/planar-v1/diagnosis.npz','checker_sha256':'audit_planar.py'})]:
            record=json.loads((HERE/receipt).read_text());require(record['status']=='passed','missing passed receipt')
            for key,value in bindings.items():require(record[key]==sha(HERE/value),'stale receipt '+key)
        for dataset in ['v1','dense-step','small-v2']:
            receipt=json.loads((HERE/f'data/{dataset}/verification.json').read_text())
            require(receipt['deep'],'full physics audit required')
            receipts[dataset]=receipt
            root=HERE/f'data/{dataset}'
            for arm in ('common','edge','broad'):
                config=json.loads((root/f'runs/{arm}/history.json').read_text())['config']
                for name,digest in config['code_sha256'].items():require(sha(REPO/name)==digest,'changed physical dependency')
            historical=json.loads((root/'historical.json').read_text())
            for name,digest in historical['source_sha256'].items():require(sha(REPO/historical['archive']/name)==digest,'changed historical dependency')
        for dataset in ['v1','dense-step']:
            browser=json.loads((HERE/f'data/{dataset}/browser/report.json').read_text())
            require(browser['status']=='passed','browser receipt failed')
            for name,digest in browser['source_sha256'].items():require(sha(HERE/name)==digest,'stale browser receipt')
        reproduction=json.loads((HERE/'data/v1/reproduction.json').read_text())
        current=sha(HERE/'data/v1/runs/edge/history.npz');historical=sha(REPO/reproduction['source_archive']/'history.npz')
        require(reproduction['current_npz_sha256']==current and reproduction['source_npz_sha256']==historical,'stale reproduction binding')
        require(reproduction['npz_byte_identical']==(current==historical),'reproduction comparison changed')
        snapshot=collect();snapshot_bindings(snapshot,receipts)
        write_json(path,dict(schema='fork.manifest/1',**snapshot,scope='byte integrity; separate audit receipts carry physical verification'))
    else:
        from .package_seal import verify
        verify()
    print('current package bytes verified; frozen historical numerical receipts retained' if not write else 'byte manifest written')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--write',action='store_true');a=p.parse_args();seal(a.write)
