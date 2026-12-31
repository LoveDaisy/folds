"""Actual shallow frames only; common orthographic camera and xyz metric scale."""
import argparse
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from folds.history import load
from experiments.ear.model import align, make_mesh, Config as EarConfig
from experiments.ear.plot import plate
from .model import Config, inputs
from .verify import shallow_policy
from .run import REPO, digest, write


def selected(root, name, q):
    root = Path(root); candidates = []
    for p in [root/name, root/(name+'-restart')]:
        if not p.exists():
            continue
        a, m = load(p)
        candidates += [(p, a, m, i) for i, r in enumerate(m['frames']) if r['area_excess'] == q]
    return next((x for x in candidates if x[2]['frames'][x[3]]['display_valid']), candidates[0] if candidates else None)


def scene(path, a, meta, frame):
    if meta['config']['schema'] == 'folds.attachment-v2.config/1':
        mesh, _ = inputs(Config(**meta['config']))
    else:
        mesh = make_mesh(EarConfig(**{k:v for k,v in meta['config'].items() if k in EarConfig.__dataclass_fields__}))
    r = meta['frames'][frame]; policy = shallow_policy(mesh, a['P'][frame], r)
    return dict(path=str(path.resolve().relative_to(REPO)), frame=frame,
                q=r['area_excess'], energy=meta['extra']['energy'],
                algorithm=meta['extra'].get('algorithm', 'scipy-lbfgsb'),
                sha256={f:digest(path/f) for f in ['history.npz', 'history.json']},
                shallow=policy), (a, meta, mesh, np.array([align(mesh, P)[0] for P in a['P']]))


def panel_data(root):
    root = Path(root)
    legacy = REPO/'experiments/attachment/data'; panels = []; dataset = []
    # All four cells and both connectivities, at one common actual shallow load.
    for f in ['F05', 'F10']:
        for g in ['G05', 'G10']:
            base = f+'-'+g
            for model, diag in [('old', 'alt'), ('new', 'alt'), ('old', 'back'), ('new', 'back')]:
                if model == 'old':
                    directory = legacy/('v1' if diag == 'alt' else 'diagonal-v1')
                    name = base+('' if diag == 'alt' else '-diagonal')
                    found = selected(directory, name, .05)
                    # F10-G05's true same-load original failure has a one-time restart.
                    if found and not found[2]['frames'][found[3]]['display_valid'] and diag == 'alt':
                        found = selected(legacy/'restarts-v1', name, .05) or found
                else:
                    found = selected(root, base+'-'+diag, .05)
                label = base+' / '+model+' / '+diag
                if found:
                    spec, data = scene(*found)
                    spec['label'] = label; panels.append(spec); dataset.append(data)
                else:
                    panels.append(dict(label=label, frame=None, q=.05, shallow={'shallow_candidate':False})); dataset.append(None)
    return panels, dataset


def figures(root, out):
    root = Path(root); out = Path(out); out.mkdir(parents=True, exist_ok=False)
    panels, dataset = panel_data(root)
    valid = [d[3][s['frame']] for s,d in zip(panels,dataset) if d is not None and s['shallow']['shallow_candidate']]
    combined = np.concatenate(valid)
    low, high = combined.min(0), combined.max(0); span = max(high-low)*1.08; center = (high+low)/2
    limits = [(float(v-span/2), float(v+span/2)) for v in center]
    scale = dict(camera=dict(elevation=28, azimuth=-62, projection='orthographic'), limits=limits,
                 xyz_scale='identical geometry units; height magnification 1',
                 alignment='proper core Kabsch only; raw coordinates unchanged', panels=panels)
    fig = plt.figure(figsize=(17, 14))
    for i, (s, data) in enumerate(zip(panels, dataset)):
        if data is None or not s['shallow']['shallow_candidate']:
            ax = fig.add_subplot(4,4,i+1); ax.axis('off')
            ax.text(.5,.5,s['label']+'\nMISSING / OUTSIDE SHALLOW GATE',ha='center',va='center',fontsize=8)
            continue
        ax = fig.add_subplot(4,4,i+1,projection='3d')
        title = s['label']+'\n'+s['path'].removeprefix('experiments/')+' #'+str(s['frame'])
        plate(ax, data, s['frame'], limits, title); ax.title.set_fontsize(7)
    fig.suptitle('Actual q=.05 frames, all four F/G cells and both connectivities\nOld: SciPy L-BFGS-B; new: coordinate-block metric. This plate alone does not isolate energy.\nCommon orthographic camera and equal xyz scale; only force-certified static shallow candidates; stability not assessed', fontsize=11)
    fig.savefig(out/'shallow.png', dpi=145, bbox_inches='tight'); plt.close(fig)
    write(out/'provenance.json', scale)
    # Numerical trajectories can describe deep states without displaying a deep surface.
    fig, axes = plt.subplots(2,2,figsize=(12,8))
    for name in ['F05-G10-alt', 'F10-G10-alt', 'F05-G10-back', 'F10-G10-back']:
        selected_rows = []
        for q in [.0,.05,.1,.2,.3,.4]:
            found = selected(root, name, q)
            if found:
                _, _, m, j = found; r = m['frames'][j]
                if r['display_valid']:
                    selected_rows.append(r)
        q = [r['area_excess'] for r in selected_rows]
        if not q:
            continue
        eig = np.array([r['ear_observation']['quadratic_eigenvalues'] for r in selected_rows])
        axes[0,0].plot(q,eig[:,0],'.-',label=name+' min');axes[0,0].plot(q,eig[:,1],'.--',label=name+' max')
        axes[0,1].plot(q,[r['ear_observation']['rim_residual_rms'] for r in selected_rows],'.-',label=name)
        axes[1,0].plot(q,[r['solver']['energy_stretch']+r['solver']['energy_bend'] for r in selected_rows],'.-',label=name)
        axes[1,1].semilogy(q,[max(r['solver']['free_gradient_inf'],1e-16) for r in selected_rows],'.-',label=name)
    for ax,title in zip(axes.ravel(),['Background quadratic eigenvalues (displacement descriptors)', 'Rim residual RMS', 'Total energy', 'Physical free gradient infinity norm']):
        ax.set_title(title,fontsize=10);ax.set_xlabel('q');ax.legend(fontsize=6);ax.grid(alpha=.2)
    axes[0,0].axhline(0,color='gray',lw=.7);axes[1,1].axhline(1e-7,color='red',lw=.7)
    fig.suptitle('Saved force-certified frames only; lines connect measurements, not generated surface frames',fontsize=11)
    fig.tight_layout();fig.savefig(out/'readouts.png',dpi=145);plt.close(fig)


def main():
    p = argparse.ArgumentParser(__doc__); p.add_argument('root', type=Path); p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(); figures(args.root, args.out)

if __name__ == '__main__':
    main()
