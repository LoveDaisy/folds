"""Fixed camera, raw actual triangles and equal xyz scales."""
import argparse
import json
from pathlib import Path
import numpy as np
from .study import write,sha


def load(path):
    with np.load(Path(path)/'history.npz',allow_pickle=False) as a:arrays={k:a[k] for k in a.files}
    return arrays,json.loads((Path(path)/'history.json').read_text())


def verified(paths):
    from .pairing import checked
    return checked(paths)


def paired_selections(selections,archives):
    """Gate any surface collection containing the two named intervention arms."""
    from .audit import require
    from .pairing import validate
    arms={}
    for path,frame,label in selections:
        path=Path(path)
        # Include requested labels and directory names, so relabelling the same
        # archive as the other arm cannot bypass the relationship check.
        for name in {label,path.name,archives.configs[path]['id']} & {'main','spread'}:
            if name in arms:require(arms[name]==path,'ambiguous paired arm '+name)
            arms[name]=path
    if set(arms)=={'main','spread'}:
        require(arms['main']!=arms['spread'],'paired arms must use distinct archives')
        pair=validate(archives,arms['main'],arms['spread'])
        selected={name:{frame for path,frame,_ in selections if Path(path)==arm} for name,arm in arms.items()}
        common={(r['main_frame'],r['spread_frame']) for r in pair['frames']}
        # A surface pair must represent exactly the same actual loads.
        for i in selected['main']:
            require(any((i,j) in common for j in selected['spread']),'paired surface load mismatch')
        for j in selected['spread']:
            require(any((i,j) in common for i in selected['main']),'paired surface load mismatch')
        return pair


def skip(out,reason):
    """Persist absence and remove stale rendered evidence on repeated plotting."""
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    out.unlink(missing_ok=True)
    write(out.with_suffix('.json'),dict(status='skipped',reason=reason,selections=[]))
    print(f'skipped {out.name}: {reason}')


def surfaces(selections,out,detail=False):
    archives=verified(s[0] for s in selections)
    return _surfaces(selections,out,detail,archives)


def _surfaces(selections,out,detail,archives):
    if not selections:return skip(out,'no candidate frames at the requested load')
    pair=paired_selections(selections,archives)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    cols=min(3,len(selections));rows=(len(selections)+cols-1)//cols
    fig=plt.figure(figsize=(5.4*cols,4.6*rows));prov=[]
    # Same world units on x/y/z, same cameras and limits in every panel.
    limits=((-1.3,1.7),(-1.7,1.7),(-1.1,1.1)) if not detail else ((.1,1.35),(-.65,.65),(-.55,.55))
    for i,(path,frame,label) in enumerate(selections):
        a,meta=archives[Path(path)];P=a['P'][frame];rec=meta['frames'][frame]
        if not rec['candidate']:
            ax=fig.add_subplot(rows,cols,i+1);ax.axis('off')
            ax.text(.05,.5,f"{label} f{frame} q={rec['q']:.3f}\nNot a candidate; surface withheld\n{rec['geometry']['status']}\nRaw state retained in history.npz",wrap=True)
            prov.append(dict(run=Path(path).name,frame=frame,label=label,archive_sha256=sha(Path(path)/'history.npz'),metadata_sha256=sha(Path(path)/'history.json'),candidate=False,surface_withheld=True))
            continue
        F=a['F']
        if detail:
            C=a['X'][F].mean(1);F=F[(C[:,0]>.25)&(abs(C[:,1])<.6)]
        elif any(np.min(P[:,d])<lo or np.max(P[:,d])>hi for d,(lo,hi) in enumerate(limits)):
            raise ValueError('full view clips vertices')
        ax=fig.add_subplot(rows,cols,i+1,projection='3d');tri=P[F]
        # Face colour encodes actual z, never changes geometry.
        color=plt.colormaps['viridis'](np.clip((tri[:,:,2].mean(1)+.4)/.8,0,1))
        ax.add_collection3d(Poly3DCollection(tri,facecolors=color,edgecolors=(.08,.18,.2,.14),linewidth=.12))
        ids=a['boundary_free'];edge=P[ids]
        if not detail:ax.plot(*edge.T,color='#163f40',lw=.9);ax.plot(*P[a['fixed']].T,color='#ce5735',lw=2)
        ax.set(xlim=limits[0],ylim=limits[1],zlim=limits[2],xlabel='x',ylabel='y',zlabel='z')
        ax.set_box_aspect([b-a for a,b in limits]);ax.view_init(elev=32,azim=-63)
        status='candidate' if rec['candidate'] else 'diagnostic only'
        ax.set_title(f"{label} f{frame} q={rec['q']:.3f} / {status}\nforce={rec['solver']['free_gradient_inf']:.2g}; z span={np.ptp(P[:,2]):.3f}",fontsize=10)
        prov.append(dict(run=Path(path).name,frame=frame,label=label,archive_sha256=sha(Path(path)/'history.npz'),metadata_sha256=sha(Path(path)/'history.json'),candidate=rec['candidate']))
    fig.tight_layout();out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);fig.savefig(out,dpi=150);plt.close(fig)
    write(out.with_suffix('.json'),dict(selections=prov,pairing=pair,camera=[32,-63],limits=limits,equal_xyz=True,detail=detail,processing='raw triangles; no interpolation/smoothing/displacement'))



def input_fields(root):
    root=Path(root)
    paths=[root/name for name in ('main','spread') if (root/name/'history.npz').exists()]
    return _input_fields(root,verified(paths))


def _input_fields(root,archives):
    from .pairing import validate
    root=Path(root);out=root/'figures'/'inputs.png'
    if root/'main' not in archives or root/'spread' not in archives:
        return skip(out,'main or spread archive is missing; no paired input fields')
    pair=validate(archives,root/'main',root/'spread')
    row=next((r for r in pair['frames'] if abs(r['q']-.09)<1e-12),None)
    if row is None:return skip(out,'no common q=.09 frame; no paired input fields')
    a,m=archives[root/'main'];b,mb=archives[root/'spread']
    ia,ib=row['main_frame'],row['spread_frame']
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,3,figsize=(14,5))
    vmax=max(np.log(a['lam'][ia]).max(),np.log(b['lam'][ib]).max())
    cases=[(a,np.log(a['lam'][ia]),'main / specified log lambda, q=.09',0,vmax),
           (b,np.log(b['lam'][ib]),'spread / specified log lambda, q=.09',0,vmax),
           (a,a['kappa'][a['F']].mean(1),'specified kappa (vertex mean for colour only)',0,float(a['kappa'].max()))]
    for ax,(ar,colour,title,lo,hi) in zip(axes,cases):
        t=ax.tripcolor(ar['X'][:,0],ar['X'][:,1],ar['F'],facecolors=colour,shading='flat',cmap='magma',vmin=lo,vmax=hi)
        ids=ar['fixed'];ax.plot(*ar['X'][ids].T,color='#39aab5',lw=2)
        ax.set_aspect('equal');ax.set(xlabel='material X1',ylabel='material X2',title=title)
        fig.colorbar(t,ax=ax,shrink=.65)
    fig.tight_layout();out.parent.mkdir(parents=True,exist_ok=True);fig.savefig(out,dpi=150);plt.close(fig)
    write(out.with_suffix('.json'),dict(source_main=sha(root/'main'/'history.npz'),source_spread=sha(root/'spread'/'history.npz'),main_frame=ia,spread_frame=ib,pairing=pair,kind='specified input on unchanged material triangles; not a deformed surface'))

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args()
    selections=[]
    order=['main','spread','refined','relinked','halfstep','coarse','narrow-probe']
    archives=verified(p for p in a.root.iterdir() if (p/'history.npz').exists())
    for path in sorted(archives,key=lambda p:order.index(p.name) if p.name in order else len(order)):
        if not (path/'history.npz').exists():continue
        ar,m=archives[path]
        _surfaces([(path,i,path.name) for i in range(len(ar['P']))],a.root/'figures'/f'{path.name}.png',False,archives)
        matches=[i for i,f in enumerate(m['frames']) if abs(f['q']-.09)<1e-12 and f['candidate']]
        if matches:selections.append((path,matches[0],path.name))
    intervention=[s for s in selections if s[2] in ('main','spread')]
    if len(intervention)==2:_surfaces(intervention,a.root/'figures'/'intervention.png',False,archives)
    else:skip(a.root/'figures'/'intervention.png','main/spread candidate pair at q=.09 is missing')
    _surfaces(selections,a.root/'figures'/'comparison.png',False,archives)
    _surfaces(selections,a.root/'figures'/'detail.png',True,archives)
    _input_fields(a.root,archives)


if __name__=='__main__':main()
