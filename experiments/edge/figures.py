"""Measured plates, fixed camera and isotropic xyz lengths."""
from pathlib import Path
import json
import numpy as np
from folds.history import load
from .study import write_json, digest


def plot(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    root=Path(root)
    index=json.loads((root/'index.json').read_text())
    spec=json.loads((root/'spec.json').read_text())
    selection=spec.get('plates',[dict(run=r['id'],frame=len(r['frames'])-1) for r in index['runs']])
    n=len(selection); cols=3; rows=(n+cols-1)//cols
    fig=plt.figure(figsize=(12,3.5*rows))
    byid={r['id']:r for r in index['runs']}
    provenance=[]
    for j,sel in enumerate(selection):
        r=byid[sel['run']];a,_=load(root/r['archive']);i=sel['frame'];f=r['frames'][i];p=a['P'][i]
        ax=fig.add_subplot(rows,cols,j+1,projection='3d')
        triangles=p[a['F']]
        collection=Poly3DCollection(triangles,linewidth=.12,edgecolor=(.1,.25,.25,.15))
        collection.set_facecolor(plt.colormaps['coolwarm'](Normalize(-.5,.5)(triangles[:,:,2].mean(1))))
        ax.add_collection3d(collection)
        rim=p[np.r_[a['boundary_outer'],a['boundary_outer'][0]]]
        ax.plot(*rim.T,color='#143e43',lw=.8)
        ax.set(xlim=(-1.6,1.6),ylim=(-1.6,1.6),zlim=(-.65,.65),xlabel='x',ylabel='y',zlabel='z')
        ax.set_box_aspect((3.2,3.2,1.3));ax.view_init(elev=31,azim=-64)
        ax.set_title(f"{r['id']} / frame {i}\ng={f['g']:.4f}, area+={f['area_excess']:.3f}, RMS={f['rim_rms']:.4f}\n"
                     f"k={f['usable_visible_k']}, peak={f['peak_power_fraction'] or 0:.3f} / {f['geometry']['status']}",fontsize=8)
        provenance.append(dict(**sel,archive=r['archive'],archive_sha256=r['archive_sha256'],g=f['g'],area_excess=f['area_excess']))
    fig.tight_layout();dest=root/'figures';dest.mkdir(exist_ok=True)
    fig.savefig(dest/'surfaces.png',dpi=145);plt.close(fig)
    fig,axes=plt.subplots(3,1,figsize=(10,9))
    for r in index['runs']:
        if r['group']=='sensitivity':continue
        frames=r['frames'];xs=[f['area_excess'] for f in frames]
        axes[0].plot(xs,[f['rim_rms'] for f in frames],'.-',label=r['id'])
        axes[1].plot(xs,[f['usable_visible_k'] if f['usable_visible_k'] is not None else np.nan for f in frames],'.-')
        axes[2].plot(xs,[f['peak_power_fraction'] if f['visible_k'] is not None and f['usable_equilibrium'] else np.nan for f in frames],'.-')
        for f in frames:
            if not f['usable_equilibrium']: axes[0].plot(f['area_excess'],f['rim_rms'],'rx',ms=9)
    axes[0].set_ylabel('rim RMS');axes[1].set_ylabel('qualified dominant k');axes[2].set_ylabel('peak variance fraction')
    axes[0].legend(ncol=3,fontsize=7)
    for ax in axes:ax.set_xlabel('discrete target area / reference area - 1');ax.grid(alpha=.2)
    fig.tight_layout();fig.savefig(dest/'paths.png',dpi=145);plt.close(fig)
    fig,axes=plt.subplots(2,1,figsize=(10,6))
    for sel in spec.get('rim_plate',selection[:3]):
        r=byid[sel['run']];a,_=load(root/r['archive']);i=sel['frame'];f=r['frames'][i]
        axes[0].plot(a['material_angles'][a['boundary_outer']],a['P'][i,a['boundary_outer'],2],'.-',ms=2,label=f"{r['id']} / {i}")
        power=np.asarray(f['power']);axes[1].plot(np.arange(len(power)),power,'.-',ms=3)
    axes[0].set(xlabel='material angle (radians)',ylabel='actual z',ylim=(-.65,.65));axes[0].legend(fontsize=8)
    axes[1].set(xlabel='k',ylabel='height variance power',xlim=(0,20))
    fig.tight_layout();fig.savefig(dest/'rims.png',dpi=145);plt.close(fig)
    radial_selection=spec.get('radial_plate',selection[0])
    radial_run=byid[radial_selection['run']];ra,_=load(root/radial_run['archive']);ri=radial_selection['frame']
    fig,axes=plt.subplots(2,1,figsize=(10,6))
    radial_sources=[]
    for band in radial_run['frames'][ri]['radial_observations']:
        j=band['radial_index'];nn=radial_run['config']['mesh']['n'];ids=np.arange(j*nn,(j+1)*nn)
        label=f"r={band['material_radius']:.2f}, RMS={band['rim_rms']:.4f}, peak={band['visible_k']}"
        axes[0].plot(ra['material_angles'][ids],ra['P'][ri,ids,2],'.-',ms=2,label=label)
        power=np.asarray(band['power']);axes[1].plot(np.arange(len(power)),power/power.sum(),'.-',ms=2,label=label)
        radial_sources.append(dict(radial_index=j,vertex_ids=ids.tolist()))
    axes[0].set(xlabel='material angle (radians)',ylabel='actual z',ylim=(-.2,.2));axes[0].legend(fontsize=8)
    axes[1].set(xlabel='k',ylabel='fraction of this circle height variance',xlim=(0,20));axes[1].legend(fontsize=8)
    fig.tight_layout();fig.savefig(dest/'radial.png',dpi=145);plt.close(fig)
    write_json(dest/'provenance.json',dict(index_sha256=digest(root/'index.json'),selections=provenance,
               radial_source=dict(run=radial_run['id'],frame=ri,bands=radial_sources),
               rim_selection=spec.get('rim_plate',selection[:3]),camera=dict(elev=31,azim=-64),
               xyz_limits=[[-1.6,1.6],[-1.6,1.6],[-.65,.65]],box_aspect=[3.2,3.2,1.3],z_color_range=[-.5,.5],
               processing='original triangle vertices, no smoothing, no height gain',
               files={n:digest(dest/n) for n in ('surfaces.png','paths.png','rims.png','radial.png')}))
    print(f'plotted {n} actual surfaces')
