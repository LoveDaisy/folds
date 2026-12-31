"""Compare only identical actual loads; retain failure rows in output."""
import argparse
import csv
import json
from pathlib import Path


def summary(root,continuations=None,interventions=None,intervention_continuations=None):
    original=json.loads((root/'index.json').read_text())['cases']
    resumed={} if continuations is None else {x['case']:x for x in json.loads((continuations/'index.json').read_text())['cases']}
    if interventions is not None:
        original+=json.loads((interventions/'index.json').read_text())['cases']
    if intervention_continuations is not None:
        resumed.update({x['case']:x for x in json.loads((intervention_continuations/'index.json').read_text())['cases']})
    rows=[]
    for case in original:
        name=case['case']
        for q in [.05,.4]:
            candidates=[('original',r) for r in case['frames'] if r['area_excess']==q]
            if name in resumed:
                candidates += [('restart',r) for r in resumed[name]['frames'] if r['area_excess']==q]
            valid=[(source,r) for source,r in candidates if r['display_valid']]
            source,r=(valid or candidates or [(None,None)])[0]
            row={'case':name,'area_excess':q,'source':source,'display_valid':bool(valid)}
            if r:
                o=r['ear_observation']
                row.update({k:o[k] for k in ['cup_depth','quadratic_eigenvalues','bowl_same_sign','rim_residual_rms','rim_dihedral_rms_deg',
                                            'free_length_over_base_width','rigid_fit_rotation_deg']})
                row['force_inf']=r['solver']['free_gradient_inf']
                row['invalid_reasons']=r['invalid_reasons']
            else:
                row['invalid_reasons']=['no_frame_at_this_load']
            rows.append(row)
    return {'schema':'folds.ear.comparison/1','rows':rows}


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('root',type=Path)
    p.add_argument('--continuations',type=Path); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--interventions',type=Path)
    p.add_argument('--intervention-continuations',type=Path)
    args=p.parse_args()
    result=summary(args.root,args.continuations,args.interventions,args.intervention_continuations)
    with args.out.open('x') as f:
        f.write(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':
    main()
