"""Same camera, equal xyz scale, unmodified triangular surfaces."""
import argparse
import json
from pathlib import Path
import numpy as np
from folds.history import load
from experiments.ruffle.study import write_json,sha


def build(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    root=Path(root);index=json.loads((root/'index.json').read_text());dest=root/'figures';dest.mkdir(exist_ok=True)
    data={name:load(root/'runs'/name)[0] for name in ('edge','broad')};provenance=[]
    chosen=[p for p in index['pairs'] if p['q'] in (0,.01,.04,.06,.08,.10,.12)]
    for start,label in [(0,'emergence'),(3,'fork')]:
        selected=[p for p in chosen if p['q']<=.06] if start==0 else [p for p in chosen if p['q']>=.06]
        fig=plt.figure(figsize=(3.6*len(selected),7.4),layout='constrained')
        for row,name in enumerate(('edge','broad')):
            a=data[name]
            for col,pair in enumerate(selected):
                i=pair['frame'];P=a['P'][i];ax=fig.add_subplot(2,len(selected),row*len(selected)+col+1,projection='3d',computed_zorder=False)
                f=index['runs'][name]['frames'][i]
                if f['candidate']:
                    surf=Poly3DCollection(P[a['F']],facecolors='#b8c9ac',edgecolors='#48665e',linewidths=.08,rasterized=True,zorder=1)
                    ax.add_collection3d(surf)
                    for j,color in [(f['inner_index'],'#b76039'),(40,'#246c83')]:
                        ids=np.r_[np.arange(j*192,(j+1)*192),j*192];ax.plot(*P[ids].T,color=color,lw=.9,zorder=3)
                else:ax.text2D(.1,.5,'Not a display candidate',transform=ax.transAxes)
                ax.set(xlim=(-1.12,1.12),ylim=(-1.12,1.12),zlim=(-.5,.5))
                ax.set_box_aspect((2.24,2.24,1.));ax.view_init(elev=28,azim=-62);ax.set_axis_off()
                inner=f['radial'][f['inner_index']];outer=f['radial'][-1]
                ax.set_title(f'{name}  q={pair["q"]:.2f}\npeaks (.005): {inner["local_maxima"]["0.005"]["count"]} / {outer["local_maxima"]["0.005"]["count"]}',fontsize=10)
                provenance.append(dict(figure=label+'.png',arm=name,frame=i,q=pair['q'],candidate=f['candidate'],archive_sha256=sha(root/f'runs/{name}/history.npz')))
        fig.savefig(dest/(label+'.png'),dpi=170);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(13,3.8),layout='constrained')
    a=data['edge'];rho=(np.linalg.norm(a['X'][a['F']].mean(1),axis=1)-.4)/.6;order=np.argsort(rho)
    for name,color in [('edge','#246c83'),('broad','#b76039')]:
        frames=index['runs'][name]['frames']
        for q,style in [(.06,':'),(.08,'--'),(.12,'-')]:
            f=next(f for f in frames if f['q']==q);lam=data[name]['face_lambda'][f['frame']]
            axes[0].plot(rho[order],lam[order]-1,color=color,ls=style,label=f'{name} q={q:.2f}')
        qs=[f['q'] for f in frames]
        axes[1].plot(qs,[f['radial'][-1]['fine_rms'] for f in frames],'-o',color=color,label=name+' k>=8')
        axes[1].plot(qs,[f['radial'][f['inner_index']]['coarse_rms'] for f in frames],':',color=color,label=name+' inner k1..5')
        axes[2].plot(qs,[f['radial'][-1]['local_maxima']['0.005']['count'] for f in frames],'-o',color=color,label=name+' rim')
        axes[2].plot(qs,[f['radial'][f['inner_index']]['local_maxima']['0.005']['count'] for f in frames],':',color=color,label=name+' inner')
    for ax in axes:ax.legend(fontsize=7);ax.grid(alpha=.2)
    axes[0].set(xlabel='material rho (face centroid)',ylabel='actual lambda - 1')
    axes[1].set(xlabel='target area excess q',ylabel='raw height spectral RMS')
    axes[2].set(xlabel='target area excess q',ylabel='periodic local maxima (prominence .005)')
    fig.savefig(dest/'growth-measurements.png',dpi=170);plt.close(fig)
    # Raw material-circle sections make genuine local peaks legible without
    # introducing a second geometry or amplifying the 3D height.
    fig,axes=plt.subplots(2,4,figsize=(14,5.8),sharex=True,sharey=True,layout='constrained')
    for col,q in enumerate((.06,.08,.10,.12)):
        for name,color in [('edge','#246c83'),('broad','#b76039')]:
            f=next(f for f in index['runs'][name]['frames'] if f['q']==q)
            a=data[name];P=a['P'][f['frame']];n=192
            for row,j in enumerate((f['inner_index'],40)):
                ids=np.arange(j*n,(j+1)*n);theta=a['material_angles'][ids]
                axes[row,col].plot(np.r_[theta,2*np.pi],np.r_[P[ids,2],P[ids[0],2]],color=color,label=name,lw=1)
                offsets=f['radial'][j]['local_maxima']['0.005']['vertex_offsets']
                axes[row,col].scatter(theta[offsets],P[ids[offsets],2],s=9,color=color)
                axes[row,col].grid(alpha=.2);axes[row,col].set_title(f'q={q:.2f} '+('inner' if row==0 else 'rim'))
                provenance.append(dict(figure='sections.png',arm=name,frame=f['frame'],q=q,material_circle=j,candidate=f['candidate'],archive_sha256=sha(root/f'runs/{name}/history.npz')))
    for ax in axes[-1]:ax.set_xlabel('material angle (radians)')
    for ax in axes[:,0]:ax.set_ylabel('raw vertex height')
    axes[0,0].legend();fig.savefig(dest/'sections.png',dpi=170);plt.close(fig)
    fig,axes=plt.subplots(2,3,figsize=(12,5.8),sharex=True,layout='constrained')
    for col,q in enumerate((.08,.10,.12)):
        for name,color in [('edge','#246c83'),('broad','#b76039')]:
            f=next(f for f in index['runs'][name]['frames'] if f['q']==q)
            for row,j in enumerate((f['inner_index'],40)):
                power=f['radial'][j]['power'];axes[row,col].semilogy(np.arange(len(power))[1:41],np.maximum(power[1:41],1e-16),color=color,label=name)
                axes[row,col].set_title(f'q={q:.2f} '+('inner' if row==0 else 'rim'));axes[row,col].grid(alpha=.2)
    for ax in axes[-1]:ax.set_xlabel('material Fourier k (not fold count)')
    for ax in axes[:,0]:ax.set_ylabel('height power')
    axes[0,0].legend();fig.savefig(dest/'spectra.png',dpi=170);plt.close(fig)
    write_json(dest/'provenance.json',dict(camera=dict(elevation=28,azimuth=-62,xlim=[-1.12,1.12],ylim=[-1.12,1.12],zlim=[-.5,.5],box_aspect=[2.24,2.24,1]),surfaces=provenance,
        processing='raw triangle vertices, no displacement/smoothing/interpolation; all panels equal xyz scale'))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();build(a.root)
