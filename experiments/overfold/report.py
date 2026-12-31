"""Only fully audited actual frames can be exported or plotted."""
import argparse
import json
from pathlib import Path
import numpy as np
from .audit import check,require,unchanged,hashes
from .study import write,sha


def snapshot(paths):
    return {Path(p):check(p,diagnostics=True) for p in dict.fromkeys(paths)}


def unchanged_archives(archives):
    for path,(audit,_) in archives.items():unchanged(path,audit['evidence'])


def display_run(path,archive):
    """Geometry, flags and provenance all come from one checked byte snapshot."""
    audit,(a,m,c)=archive;e=audit['evidence']
    return dict(id=path.name,X=a['X'].tolist(),F=a['F'].tolist(),fixed=a['fixed'].tolist(),free_edge=a['boundary_free'].tolist(),
                inputs=c['run'],files=e['files'],replay_sha256=e['replay_sha256'],
                frames=[dict(index=i,q=f['q'],candidate=f['candidate'],metrics=metric,
                             P=a['P'][i].tolist() if f['candidate'] else None,force=f['solver']['free_gradient_inf'],
                             exit=f['solver']['exit'],stability=f['stability'])
                        for i,(f,metric) in enumerate(zip(m['frames'],audit['frames'],strict=True))])


def display_payload(runs):
    return dict(schema='overfold-display/1',equal_xyz=True,geometry='raw actual triangles; no displacement, smoothing or interpolation',runs=runs)


def export(root):
    root=Path(root);paths=sorted((p for p in root.iterdir() if (p/'history.npz').exists()),key=lambda p:({'narrow':0,'spread':1,'relinked':2}.get(p.name,3),p.name))
    archives=snapshot(paths)
    payload=display_payload([display_run(p,archive) for p,archive in archives.items()])
    unchanged_archives(archives)
    write(root/'display.json',payload)
    return payload


def verify_display(root):
    """Rebuild every displayed field from the archives, not selected metrics."""
    root=Path(root);display=(root/'display.json').read_bytes();old=json.loads(display)
    actual_runs=sorted(p.name for p in root.iterdir() if (p/'history.npz').exists())
    require(sorted(r['id'] for r in old['runs'])==actual_runs,'display run inventory mismatch')
    archives=snapshot(root/run['id'] for run in old['runs'])
    require(old==display_payload([display_run(p,archive) for p,archive in archives.items()]),'display mismatch')
    # Return exactly what was checked, so seal cannot certify a later reread.
    verified=dict(files=hashes({'display.json':display}),sources={})
    for p,(audit,_) in archives.items():
        e=audit['evidence']
        verified['files'].update({f'{p.name}/{n}':h for n,h in e['files'].items()})
        verified['files'][f'{p.name}/replay.json']=e['replay_sha256']
        for n,h in {**e['sources'],**e['verification_sources']}.items():
            require(n not in verified['sources'] or verified['sources'][n]==h,'inconsistent verified sources')
            verified['sources'][n]=h
    unchanged_archives(archives)
    require(sha(root/'display.json')==verified['files']['display.json'],'display changed during read')
    return verified


def surfaces(selections,out,camera=(28,-63),detail_center=None):
    """All public entry points audit before figure construction / frame access."""
    archives=snapshot(s[0] for s in selections)
    return _surfaces(selections,out,camera,detail_center,archives)


def _surfaces(selections,out,camera=(28,-63),detail_center=None,archives=None):
    """Consume the same audited in-memory snapshot; never re-read frame flags."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    cols=min(3,len(selections));rows=(len(selections)+cols-1)//cols
    fig=plt.figure(figsize=(5.4*cols,4.7*rows));provenance=[]
    selected=[]
    for path,i,label in selections:
        _,(a,m,c)=archives[Path(path)];f=m['frames'][i]
        require(f['candidate'],'unconverged surface cannot be plotted')
        selected.append((a,m,c,i,label,Path(path)))
    if detail_center is None:
        cloud=np.concatenate([a['P'][i] for a,m,c,i,label,path in selected]);lo=cloud.min(0);hi=cloud.max(0)
        size=max(hi-lo)*1.08;center=(hi+lo)/2
    else:center=np.asarray(detail_center);size=.52
    limits=np.stack([center-size/2,center+size/2],axis=1)
    for k,(a,m,c,i,label,path) in enumerate(selected):
        p=a['P'][i];F=a['F'];f=m['frames'][i]
        if detail_center is not None:
            # Select actual material faces by their current centroids; do not
            # resample geometry or clip triangles into invented polygons.
            keep=np.linalg.norm(p[F].mean(1)-center,axis=1)<size*.6;F=F[keep]
        tri=p[F];normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        color=plt.colormaps['viridis'](np.clip((tri[:,:,2].mean(1)+.45)/.9,0,1))
        color[normals[:,2]<0]=[.94,.36,.22,1.]
        ax=fig.add_subplot(rows,cols,k+1,projection='3d');ax.add_collection3d(Poly3DCollection(tri,facecolors=color,edgecolors=(.08,.15,.2,.22),linewidth=.16))
        if detail_center is None:
            edge=p[a['boundary_free']];ax.plot(*edge.T,color='#173e46',lw=.7)
            ax.plot(*p[a['fixed']].T,color='#cf5832',lw=1.8)
        ax.set(xlim=limits[0],ylim=limits[1],zlim=limits[2],xlabel='x',ylabel='y',zlabel='z')
        from matplotlib.ticker import MaxNLocator
        for axis in [ax.xaxis,ax.yaxis,ax.zaxis]:axis.set_major_locator(MaxNLocator(5))
        ax.set_box_aspect((1,1,1));ax.view_init(*camera)
        metric=archives[path][0]['frames'][i]
        ax.set_title(f"{label} | q={f['q']:.2f}\nforce={f['solver']['free_gradient_inf']:.2g}; down area={100*metric['down_reference_fraction']:.2f}%",fontsize=10)
        e=archives[path][0]['evidence']
        provenance.append(dict(run=path.name,frame=i,q=f['q'],label=label,files=e['files'],replay_sha256=e['replay_sha256'],faces=F.tolist() if detail_center is not None else 'all'))
    fig.tight_layout();out=Path(out)
    try:
        unchanged_archives(archives)
        out.parent.mkdir(parents=True,exist_ok=True);fig.savefig(out,dpi=160)
    finally:plt.close(fig)
    write(out.with_suffix('.json'),dict(selections=provenance,camera=list(camera),limits=limits.tolist(),equal_xyz=True,
                                      coloring='coral = actual face normal z < 0; other faces = actual z',
                                      geometry='raw vertices/triangles; local view selects whole actual faces'))


def input_fields(root):
    root=Path(root);paths=[root/'narrow',root/'spread'];archives=snapshot(paths)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    a=archives[paths[0]][1][0];b=archives[paths[1]][1][0]
    i=len(a['P'])-1;j=len(b['P'])-1
    require(archives[paths[0]][1][1]['frames'][i]['q']==archives[paths[1]][1][1]['frames'][j]['q'],'input figure matched q')
    vmax=max(np.log(a['lam'][i]).max(),np.log(b['lam'][j]).max())
    panels=[(a,np.log(a['lam'][i]),'narrow / specified log lambda',0,vmax),
            (b,np.log(b['lam'][j]),'spread / specified log lambda',0,vmax),
            (a,a['kappa'][a['F']].mean(1),'same specified kappa (face vertex mean)',0,float(a['kappa'].max()))]
    fig,axes=plt.subplots(1,3,figsize=(15,4.7))
    for ax,(ar,values,label,vmin,vmax) in zip(axes,panels):
        im=ax.tripcolor(ar['X'][:,0],ar['X'][:,1],ar['F'],facecolors=values,vmin=vmin,vmax=vmax,cmap='magma',shading='flat')
        ax.plot(*ar['X'][ar['fixed']].T,color='#39aab5',lw=2);ax.set_aspect('equal');ax.set(title=label,xlabel='material X1',ylabel='material X2');fig.colorbar(im,ax=ax,shrink=.75)
    fig.tight_layout();out=root/'figures'/'inputs.png'
    try:
        unchanged_archives(archives)
        out.parent.mkdir(parents=True,exist_ok=True);fig.savefig(out,dpi=150)
    finally:plt.close(fig)
    write(out.with_suffix('.json'),dict(kind='specified fields on unchanged material triangles; not deformed geometry',
                                       frames=[i,j],files={p.name:archives[p][0]['evidence']['files'] for p in paths},
                                       replay_sha256={p.name:archives[p][0]['evidence']['replay_sha256'] for p in paths}))


def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--verify-display',action='store_true');a=p.parse_args()
    if a.verify_display:verify_display(a.root);print('display verified');return
    export(a.root)
    if all((a.root/name/'history.npz').exists() for name in ['narrow','spread']):input_fields(a.root)
    paths=sorted(p for p in a.root.iterdir() if (p/'history.npz').exists());archives=snapshot(paths)
    for path in paths:
        audit,(ar,m,c)=archives[path]
        indices=[i for i,f in enumerate(m['frames']) if f['candidate']]
        _surfaces([(path,i,path.name) for i in indices],a.root/'figures'/f'{path.name}.png',archives=archives)
    if all(a.root/name in archives for name in ['narrow','spread','relinked']):
        sels=[(a.root/name,len(archives[a.root/name][1][1]['frames'])-1,name) for name in ['narrow','spread','relinked']]
        _surfaces(sels,a.root/'figures'/'comparison.png',archives=archives)
        path=a.root/'narrow';metric=archives[path][0]['frames'][-1];ar=archives[path][1][0];pair=metric['max_angle_pair'];center=ar['P'][-1][ar['F'][pair]].mean((0,1))
        _surfaces([(path,len(ar['P'])-1,'narrow actual acute edge')],a.root/'figures'/'detail.png',camera=(16,32),detail_center=center,archives=archives)
        _surfaces(sels,a.root/'figures'/'rotated.png',camera=(14,35),archives=archives)


if __name__=='__main__':main()
