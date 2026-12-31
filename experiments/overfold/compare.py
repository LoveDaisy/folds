"""Match the intervention and report mesh sensitivity without inventing convergence."""
import argparse
from pathlib import Path
import numpy as np
from .audit import check,require,close
from .study import write


def compare(root):
    root=Path(root);runs={name:check(root/name,diagnostics=True) for name in ['narrow','spread','relinked']}
    ar,am,ac=runs['narrow'][1];br,bm,bc=runs['spread'][1];cr,cm,cc=runs['relinked'][1]
    for key in ['X','F','fixed','fixed_positions','kappa']:
        require(np.array_equal(ar[key],br[key]),'control mismatch '+key)
    for key in ['fields','mesh','loads','kappa','seed','perturb_rms','solver']:
        require(ac['run'][key]==bc['run'][key],'control input '+key)
    require(ac['run']['growth']=={'spread':False} and bc['run']['growth']=={'spread':True},'control intervention')
    require(not np.array_equal(ar['F'],cr['F']) and np.array_equal(ar['X'],cr['X']),'mesh challenge changes connectivity only at input')
    left=dict(ac['run']);right=dict(cc['run'])
    left.pop('id');right.pop('id');left['mesh']=dict(left['mesh']);right['mesh']=dict(right['mesh'])
    left['mesh'].pop('diagonal',None);right['mesh'].pop('diagonal',None)
    require(left==right,'mesh challenge input mismatch')
    for key in ['fixed','fixed_positions','kappa']:
        require(np.array_equal(ar[key],cr[key]),'mesh challenge '+key)
    require([f['q'] for f in am['frames']]==[f['q'] for f in cm['frames']],'mesh challenge actual loads')
    shared=[];paired=[]
    for i,(a,b) in enumerate(zip(am['frames'],bm['frames'],strict=True)):
        require(a['q']==b['q'],'matched q');close(a['target_area'],b['target_area'],'matched target area')
        if a['q']<=.06:
            for key in ['P','initial','lam']:require(np.array_equal(ar[key][i],br[key][i]),'shared history '+key)
            shared.append(i)
        else:require(not np.array_equal(ar['lam'][i],br['lam'][i]),'control fields must differ')
        paired.append(dict(q=a['q'],narrow=runs['narrow'][0]['frames'][i],spread=runs['spread'][0]['frames'][i]))
    ai=next(i for i,r in enumerate(am['frames']) if r['perturbation']['status']=='guarded_energy_descent')
    bi=next(i for i,r in enumerate(bm['frames']) if r['perturbation']['status']=='guarded_energy_descent')
    require(ai==bi and np.array_equal(ar['initial'][ai],br['initial'][bi]),'actual initial perturbation')
    result=dict(shared_frames=shared,shared_actual_perturbation=True,paired=paired,
                challenge=runs['relinked'][0]['frames'],
                qualification='same vertices, changed diagonal; same seed and RMS do not equate eigen-subspace perturbations; no mesh convergence claim')
    write(root/'comparison.json',result);return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();compare(a.root)
