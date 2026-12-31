"""Only archived triangles, fixed cameras and equal xyz length units."""
import argparse
from pathlib import Path
import json
import numpy as np
from folds.history import load
from .study import write_json, sha


def surfaces(selections, output, cameras=((31,-64),), limits=((-1.4,1.4),(-1.4,1.4),(-.55,.55)), sector=False):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from matplotlib.colors import Normalize
    cols = min(3, len(selections)); rows = (len(selections)*len(cameras)+cols-1)//cols
    fig = plt.figure(figsize=(5*cols,4.25*rows))
    prov = []
    for i,(path, frame, label) in enumerate(selections):
        a, meta = load(path)
        if frame is None:
            ax=fig.add_subplot(rows,cols,i*len(cameras)+1);ax.axis('off');ax.text(.1,.5,label+' / missing actual q=.12');prov.append(dict(archive=str(path),missing=True,label=label));continue
        P=a['P'][frame]; f=meta['frames'][frame]
        if not sector and any(P[:,d].min()<bounds[0] or P[:,d].max()>bounds[1] for d,bounds in enumerate(limits)):
            raise ValueError('full-surface figure would clip actual vertices: '+label)
        for j,(elev, azim) in enumerate(cameras):
            ax=fig.add_subplot(rows,cols,i*len(cameras)+j+1,projection='3d')
            faces=a['F']
            if sector:
                centers=a['X'][faces].mean(1)
                mask=(abs(np.arctan2(centers[:,1],centers[:,0]))<np.pi/3)&(np.linalg.norm(centers,axis=1)>.65)
                faces=faces[mask]
            tri=P[faces]
            color=plt.colormaps['coolwarm'](Normalize(-.3,.3)(tri[:,:,2].mean(1)))
            collection=Poly3DCollection(tri,facecolors=color,edgecolors=(.1,.2,.25,.10),linewidth=.10)
            ax.add_collection3d(collection)
            for name in ('inner','outer'):
                if sector and name=='inner':continue
                ids=a['boundary_'+name]
                if sector:
                    angles=np.arctan2(a['X'][ids,1],a['X'][ids,0]);ids=ids[abs(angles)<np.pi/3];ids=ids[np.argsort(np.arctan2(a['X'][ids,1],a['X'][ids,0]))];rim=P[ids]
                else:rim=P[np.r_[ids,ids[0]]]
                ax.plot(*rim.T,color='#173d45',lw=.7)
            ax.set(xlim=limits[0],ylim=limits[1],zlim=limits[2],xlabel='x',ylabel='y',zlabel='z')
            ax.set_box_aspect([b-a for a,b in limits]);ax.view_init(elev=elev,azim=azim)
            obs=f['observation'];status=f['geometry']['status']
            status += ' / force PASS' if f['solver']['force_converged'] else ' / FORCE FAIL (diagnostic)'
            ax.set_title(f"{label} / f{frame} / q={f.get('area_excess',0):.3f}\nrim RMS={obs['rim_rms']:.4f}, peak={obs['visible_k']}\n{status}",fontsize=9)
            prov.append(dict(archive=str(path),frame=frame,label=label,sha256=sha(Path(path)/'history.npz'),metadata_sha256=sha(Path(path)/'history.json'),camera=[elev,azim],force_inf=f['solver']['free_gradient_inf'],geometry=f['geometry'],sector=sector))
    fig.tight_layout();output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(output,dpi=140);plt.close(fig)
    write_json(output.with_suffix('.json'),dict(selections=prov,limits=limits,box_aspect=[b-a for a,b in limits],processing='raw original triangles; no interpolation, smoothing or height gain',sector_definition='abs(atan2(material face centroid))<pi/3 and centroid radius>.65' if sector else None))


def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--out',type=Path);p.add_argument('--suite',action='store_true')
    args=p.parse_args()
    if args.suite:return suite(args.root)
    if args.out is None:p.error('--out or --suite required')
    selections=[]
    for path in sorted((args.root/'runs').iterdir()):
        a,m=load(path)
        for i in range(len(a['P'])):selections.append((path,i,path.name))
    surfaces(selections,args.out)



def suite(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    root=Path(root);index=json.loads((root/'index.json').read_text());runs={r['id']:r for r in index['runs']};dest=root/'figures';dest.mkdir(exist_ok=True)
    main='resolved-v2';path=root/'runs'/main
    surfaces([(path,i,main) for i in range(len(runs[main]['frames']))],dest/'growth.png')
    old=Path('experiments/edge/data/v1/runs')
    def at(name,q=.12):
        found=[f['frame'] for f in runs[name]['frames'] if abs(f['area_excess']-q)<1e-10]
        return (root/'runs'/name,found[0] if found else None,name)
    surfaces([(old/'area-p3-b10',2,'old p3 beta=1e-5'),(old/'area-p16-b10',2,'old p16 beta=1e-5'),at(main),at('single'),at('together'),at('uniform')],dest/'comparison.png')
    surfaces([at(n) for n in (main,'matched-forward-base','forward','history-retained','matched-history-base','together','refined','halfstep','seed19')],dest/'controls.png')
    surfaces([at(n) for n in ('coarse','softer','single')],dest/'counterexamples.png')
    surfaces([at(n) for n in (main,'refined','together')],dest/'candidates.png',cameras=((20,-64),(48,-20)))
    surfaces([(path,2,'broad only q=.06'),(path,5,'later edge q=.12')],dest/'detail.png',cameras=((16,-64),(42,-18),(76,-64)),limits=((.15,1.4),(-1.1,1.1),(-.45,.45)),sector=True)
    a,meta=load(path);n=runs[main]['config']['mesh']['n'];m=runs[main]['config']['mesh']['m']
    js=[int(np.argmin(abs(np.linalg.norm(a['X'][::n],axis=1)-r))) for r in (.8,.925,1.)]
    radial_sources=[]
    fig,axes=plt.subplots(2,4,figsize=(17,7))
    for col,(name,i) in enumerate(((main,2),(main,5),('refined',5),('together',5))):
        ar,mr=load(root/'runs'/name);nn=runs[name]['config']['mesh']['n']
        jj=[int(np.argmin(abs(np.linalg.norm(ar['X'][::nn],axis=1)-r))) for r in (.8,.925,1.)]
        radial_sources.append(dict(run=name,frame=i,radial_indices=jj))
        for j in jj:
            ids=np.arange(j*nn,(j+1)*nn);z=ar['P'][i,ids,2];f=runs[name]['frames'][i]['radial'][j]
            label=f"r={f['material_radius']:.4f}, RMS={f['rms']:.4f}, maxima={f['prominent_maxima']}"
            axes[0,col].plot(ar['material_angles'][ids],z,'.-',ms=1.7,label=label)
            axes[1,col].plot(np.arange(len(f['power'])),f['power'],'.-',ms=2,label=label)
        axes[0,col].set(title=f"{name} / f{i} / q={mr['frames'][i]['load']:.2f}",xlabel='material angle (rad)',ylabel='actual z',ylim=(-.25,.25))
        axes[1,col].set(xlabel='k (analysis, not prescribed)',ylabel='absolute height variance power',xlim=(0,40))
        axes[0,col].legend(fontsize=6)
    fig.tight_layout();fig.savefig(dest/'radial.png',dpi=155);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(14,4))
    radial=np.linalg.norm(a['X'][::n],axis=1)
    for ax,angle in zip(axes,(0,np.pi/6,np.pi/3)):
        j=int(np.argmin(abs(a['material_angles'][:n]-angle)));ids=np.arange(m+1)*n+j
        for i in (1,2,3,4,5):ax.plot(radial,a['P'][i,ids,2],'.-',ms=3,label=f"f{i} q={meta['frames'][i]['load']:.2f}")
        ax.set(title=f'actual spoke vertex angle {a["material_angles"][j]:.4f}',xlabel='material radius',ylabel='actual z',ylim=(-.25,.25));ax.grid(alpha=.2)
    axes[0].legend(fontsize=7);fig.tight_layout();fig.savefig(dest/'sections.png',dpi=155);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(14,4))
    for name in (main,'single','together','uniform','forward','refined','halfstep','seed19'):
        rr=runs[name];xs=[f['load'] for f in rr['frames']]
        axes[0].plot(xs,[f['radial'][-1]['rms'] for f in rr['frames']],'.-',label=name)
        axes[1].plot(xs,[f['radial'][-1]['fine_rms'] for f in rr['frames']],'.-')
        axes[2].plot(xs,[f['solver']['free_gradient_inf'] for f in rr['frames']],'.-')
        for f in rr['frames']:
            if not f['usable']:
                axes[0].plot(f['load'],f['radial'][-1]['rms'],'rx',ms=9)
                axes[1].plot(f['load'],f['radial'][-1]['fine_rms'],'rx',ms=9)
    for ax,label in zip(axes,('rim RMS','rim fixed-band k>=8 RMS','free physical gradient infinity')):ax.set(xlabel='q',ylabel=label);ax.grid(alpha=.2)
    axes[0].legend(fontsize=7);axes[2].set_yscale('log');axes[2].axhline(1e-7,color='red',ls='--',lw=.8);fig.tight_layout();fig.savefig(dest/'paths.png',dpi=155);plt.close(fig)
    # Source bindings cover every generated quantitative figure.
    write_json(dest/'provenance.json',dict(index_sha256=sha(root/'index.json'),source_archive_sha256=runs[main]['sha256'],
               main=main,radial_sources=radial_sources,spoke_angles=[0,float(np.pi/6),float(np.pi/3)],
               files={p.name:sha(p) for p in dest.glob('*.png')},display='raw original vertices, fixed camera and equal xyz lengths; selected local faces only for detail'))


if __name__=='__main__':main()
