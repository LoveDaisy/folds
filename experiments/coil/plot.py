"""Orthographic, equal XYZ scale; actual saved vertices only."""
import argparse
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from .run import write_json

CAMERA = dict(elev=24,azim=-65)


def surface(ax,p,f,x,title,limits,highlight=None):
    colors=plt.get_cmap('viridis')(.1+.8*x[f,0].mean(1))
    if highlight is not None:colors[highlight]=[.96,.25,.12,1]
    ax.add_collection3d(Poly3DCollection(p[f],facecolors=colors,edgecolors=(.1,.2,.25,.4),linewidths=.35))
    for dim,lim in zip('xyz',limits):
        getattr(ax,f'set_{dim}lim')(lim)
        getattr(ax,f'set_{dim}label')(dim,labelpad=-2)
    ax.set_box_aspect(np.diff(np.array(limits),axis=1).ravel())
    ax.set_proj_type('ortho');ax.view_init(**CAMERA)
    ax.set_title(title,fontsize=9)
    ax.tick_params(labelsize=7,pad=-1)


def plot_run(root,out=None):
    root=Path(root);out=root/'sequence.png' if out is None else Path(out)
    a=np.load(root/'history.npz');m=json.loads((root/'history.json').read_text())
    fs=m['frames'];chosen=sorted(set(np.linspace(0,len(fs)-1,min(6,len(fs))).astype(int)))
    lim=[[-.4,1.05],[-.55,.55],[-.12,.9]]
    fig=plt.figure(figsize=(12,7))
    entries=[]
    for j,i in enumerate(chosen):
        f=fs[i];p=a['states'][f['state']]
        label=f"k={f['curvature']:g}, state {f['state']}\ng={f['free_gradient_inf']:.2g}, active={f['contact']['active_pairs']}"
        ax=fig.add_subplot(2,3,j+1,projection='3d')
        if f['force_converged']:
            surface(ax,p,a['F'],a['X'],label,lim)
        else:
            ax.set_axis_off()
            ax.text2D(.1,.45,label+'\nSTOPPED: geometry withheld',transform=ax.transAxes)
        entries.append(dict(curvature=f['curvature'],state=f['state'] if f['force_converged'] else None))
    fig.suptitle(f'{root.name}: actual XYZ; common orthographic camera, equal metric axes')
    fig.tight_layout();fig.savefig(out,dpi=170);plt.close(fig)
    return dict(figure=out.name,run=root.name,frames=entries,camera=CAMERA,limits=lim)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root',type=Path);parser.add_argument('--out',type=Path)
    a=parser.parse_args();print(plot_run(a.root,a.out))
