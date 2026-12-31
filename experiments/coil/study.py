"""Derive figures, comparisons and viewer frames from audited actual states."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .plot import surface,plot_run,CAMERA
from .run import write_json


def build(root):
    root=Path(root);out=root/'figures';out.mkdir(exist_ok=False)
    cases={};display={};provenance=[]
    for path in sorted(root.iterdir()):
        if not path.is_dir() or not (path/'audit.json').exists():continue
        name=path.name;a=np.load(path/'history.npz');c=json.loads((path/'config.json').read_text())
        audit=json.loads((path/'audit.json').read_text());cases[name]=(a,c,audit)
        frames=[]
        for f in audit['frames']:
            # Failed geometry never enters the display payload.
            frames.append(dict(curvature=f['curvature'],state=f['state'],converged=f['force_converged'],
                exit=f['exit'],gradient=f['free_gradient_inf'],active=f['contact']['active_pairs'],
                gap=f['geometry']['minimum']['distance'],remote_gap=f['geometry']['remote_minimum']['distance'],
                xyz=a['states'][f['state']].tolist() if f['force_converged'] else None,
                active_faces=sorted(set(i for pair in f['geometry']['active'] for i in pair['face_pair'])) if c['response'] else []))
        display[name]=dict(config=c,frames=frames,X=a['X'].tolist(),F=a['F'].tolist(),
                           history_sha256=hashlib.sha256((path/'history.npz').read_bytes()).hexdigest())
        # Simple sequence intentionally uses only converged runs.
        if all(f['force_converged'] for f in audit['frames']):
            provenance.append(plot_run(path,out/f'{name}-sequence.png'))
    def panel(names,k,filename,limits):
        fig=plt.figure(figsize=(4.1*len(names),4.4))
        rows=[]
        for i,name in enumerate(names):
            a,c,audit=cases[name];f=next(f for f in audit['frames'] if f['curvature']==k)
            ax=fig.add_subplot(1,len(names),i+1,projection='3d')
            if f['force_converged']:
                title=f"{name}: k={k:g}, state={f['state']}\nremote gap={f['geometry']['remote_minimum']['distance']:.5g}, active={f['contact']['active_pairs']}"
                ids=sorted(set(i for pair in f['geometry']['active'] for i in pair['face_pair'])) if c['response'] else []
                surface(ax,a['states'][f['state']],a['F'],a['X'],title,limits,ids)
                # Witness segment is a measurement annotation, not added material.
                xyz=np.array(f['geometry']['remote_minimum']['xyz'])
                ax.plot(*xyz.T,color='crimson',linewidth=1.5)
                rows.append(dict(name=name,curvature=k,state=f['state']))
            else:
                ax.set_axis_off();ax.text2D(.08,.45,f"{name}: k={k:g}\nSTOPPED: {f['exit']}\ng={f['free_gradient_inf']:.3g}\nNo failed geometry displayed",transform=ax.transAxes)
                rows.append(dict(name=name,curvature=k,state=None,reason=f['exit']))
        fig.suptitle('Actual XYZ; common orthographic camera, equal xyz scale. Red: active faces / measured remote gap.',fontsize=10)
        fig.tight_layout();fig.savefig(out/filename,dpi=175);plt.close(fig)
        provenance.append(dict(figure=filename,frames=rows,limits=limits,camera=CAMERA))
    panel(['aligned','guard_only','skew'],9,'comparison.png',[[-.2,.8],[-.35,.65],[-.12,.65]])
    panel(['aligned','guard_only'],8,'switch-k8.png',[[-.1,.35],[-.12,.33],[-.06,.39]])
    panel(['aligned','backward','half_step'],9,'sensitivity.png',[[-.25,.4],[-.3,.4],[-.08,.42]])
    panel(['aligned','tilted','skew'],9,'directions-k9.png',[[-.25,.7],[-.2,.65],[-.12,.65]])
    panel(['tilted_deep','skew'],13,'directions-k13.png',[[-.2,.55],[-.25,.5],[-.1,.5]])
    panel(['skew','skew_guard_only','skew_backward'],11,'skew-switch-k11.png',[[-.2,.5],[-.2,.5],[-.1,.5]])
    panel(['skew','skew_backward'],13,'skew-detail-k13.png',[[-.15,.35],[-.05,.5],[-.08,.35]])
    aligned=cases['aligned'][0]['states'][-1]
    comparisons={}
    for name in ['backward','half_step']:
        a,c,r=cases[name];p=a['states'][-1]
        comparisons[name]=dict(common_curvature=9,point_rms=float(np.sqrt(np.mean(np.sum((p-aligned)**2,1)))),
            max_vertex_difference=float(np.linalg.norm(p-aligned,axis=1).max()),
            final_gap=r['frames'][-1]['geometry']['minimum']['distance'])
    for name in ['skew_backward']:
        a,c,r=cases[name];p=a['states'][-1];ref=cases['skew'][0]['states'][-1]
        comparisons[name]=dict(common_curvature=13,point_rms=float(np.sqrt(np.mean(np.sum((p-ref)**2,1)))),max_vertex_difference=float(np.linalg.norm(p-ref,axis=1).max()),final_gap=r['frames'][-1]['geometry']['minimum']['distance'])
    fig,axes=plt.subplots(1,3,figsize=(12,3.6))
    for name in ['aligned','guard_only','skew','skew_guard_only','skew_backward']:
        frames=cases[name][2]['frames'];k=[f['curvature'] for f in frames]
        axes[0].plot(k,[f['geometry']['remote_minimum']['distance'] for f in frames],'.-',label=name)
        axes[1].plot(k,[f['contact']['force_norm'] for f in frames],'.-')
        axes[2].semilogy(k,[max(1e-12,f['free_gradient_inf']) for f in frames],'.-')
        for ax in axes:ax.set_xlabel('input curvature k');ax.grid(alpha=.2)
    axes[0].axhline(.018,color='gray',linestyle='--');axes[0].axhline(.002,color='crimson',linestyle=':')
    axes[0].set_ylabel('measured remote gap');axes[0].legend(fontsize=7)
    axes[1].set_ylabel('contact XYZ gradient norm');axes[2].set_ylabel('free total gradient infinity')
    axes[2].axhline(2e-7,color='gray',linestyle='--')
    fig.tight_layout();fig.savefig(out/'diagnostics.png',dpi=175);plt.close(fig)
    provenance.append(dict(figure='diagnostics.png',cases=['aligned','guard_only','skew','skew_guard_only','skew_backward'],frames='all audited loading frames; stopped points are numerical diagnostics'))
    write_json(root/'comparison.json',comparisons)
    write_json(root/'display.json',dict(schema='folds.coil.display/1',cases=display))
    write_json(out/'provenance.json',provenance)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();build(a.root)
