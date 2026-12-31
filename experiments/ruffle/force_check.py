"""Independent energies and directional forces near actual high-curvature states."""
import argparse
from pathlib import Path
import numpy as np
from folds.history import load
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_check_v1 import independent_energy
from .study import make_mesh,bending_field,write_json,sha


def check(root):
    root=Path(root);results=[]
    for name in ('resolved-v2','refined','together','uniform'):
        archive=root/'runs'/name;a,m=load(archive);cfg=m['config'];mesh=make_mesh(cfg['mesh'])
        coefficient=cfg['coefficient']*(bending_field(mesh,**cfg['bending_field']) if cfg.get('bending_field') else 1.)
        sheet=PatchSheet(mesh,coefficient);P=a['P'][-1];lam=a['face_lambda'][-1]
        expected=independent_energy(mesh,P,lam,coefficient);actual=sheet.evaluate(P,lam)[:2]
        np.testing.assert_allclose(actual,expected,atol=2e-12,rtol=1e-9)
        rng=np.random.default_rng(20261229);probe=P.copy();probe[mesh.free]+=rng.normal(0,2e-4,(len(mesh.free),3))
        gradient=sheet.evaluate(probe,lam)[2];directions=[]
        for k in range(2):
            d=np.zeros_like(P);d[mesh.free]=rng.normal(size=(len(mesh.free),3));d/=np.linalg.norm(d)
            analytic=float(np.sum(gradient*d));samples=[]
            for step in (1e-6,3e-7):
                plus=float(independent_energy(mesh,probe+step*d,lam,coefficient).sum())
                minus=float(independent_energy(mesh,probe-step*d,lam,coefficient).sum())
                fd=(plus-minus)/(2*step)
                if abs(fd-analytic)>max(2e-9,1e-4*abs(fd)):raise ValueError(name+' independent force difference')
                samples.append(dict(step=step,finite_difference=fd,absolute_error=abs(fd-analytic)))
            directions.append(dict(direction=k,analytic=analytic,samples=samples))
        results.append(dict(run=name,frame=len(a['P'])-1,archive_sha256=sha(archive/'history.npz'),energy_analytic=list(actual),energy_independent=expected.tolist(),directions=directions))
        print('independent force checked',name,flush=True)
    result=dict(status='passed',scope='four actual end states and nearby generic numerical force probes; probes are not displayed or claimed as physical loading states',
                probe_seed=20261229,free_coordinate_probe_std=2e-4,method='dense local scalar polynomial fits, direct residuals and membrane solves; central energy differences, no production sparse operators/force',
                source_sha256={n:sha(Path(__file__).resolve().parents[2]/n) for n in ('src/folds/ruffle_check_v1.py','src/folds/ruffle_patch_v2.py','experiments/ruffle/force_check.py')},runs=results)
    write_json(root/'energy-force-checks.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);args=p.parse_args();check(args.root)
