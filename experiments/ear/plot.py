"""Equal-scale zero-thickness plates; requires the repository's plot extra."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.cm import ScalarMappable
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from folds.history import load
from .model import Config,make_mesh,align,fields,boundary_edges


def read(root):
    index=json.loads((root/'index.json').read_text())
    result={}
    for item in index['cases']:
        a,m=load(root/item['case'])
        c=Config(**m['config']); mesh=make_mesh(c)
        result[item['case']] = (a,m,mesh,np.array([align(mesh,P)[0] for P in a['P']]))
    return result


def save(fig,out,name):
    fig.savefig(out/(name+'.png'),dpi=160,bbox_inches='tight')
    svg=out/(name+'.svg')
    fig.savefig(svg,bbox_inches='tight')
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
    plt.close(fig)


def plate(ax,case,i,limits,title):
    a,meta,mesh,aligned=case; P=aligned[i]; rec=meta['frames'][i]
    faces=P[mesh.F]
    norm=Normalize(*limits[2])
    colors=plt.get_cmap('coolwarm')(norm(faces[:,:,2].mean(1)))
    poly=Poly3DCollection(faces,facecolors=colors,edgecolors=(.12,.18,.24,.25),linewidth=.18)
    ax.add_collection3d(poly)
    # Transform fixed positions with the SAME display-only rigid fit.
    fixed=P[mesh.fixed]; order=np.argsort(mesh.X[mesh.fixed,0])
    ax.plot(*fixed[order].T,color='black',linewidth=3)
    ax.set(xlim=limits[0],ylim=limits[1],zlim=limits[2])
    ax.set_box_aspect([b-a for a,b in limits]); ax.set_proj_type('ortho')
    ax.view_init(elev=28,azim=-62); ax.set_axis_off()
    bx=limits[0][0]+.1; by=limits[1][0]+.1; bz=limits[2][0]+.1
    ax.plot([bx,bx+1],[by,by],[bz,bz],color='#58616b',linewidth=1)
    ax.text(bx+.5,by,bz,'1 unit',fontsize=6,color='#58616b')
    suffix='' if rec['display_valid'] else '\nINVALID / unresolved: '+','.join(rec['invalid_reasons'])
    o=rec['ear_observation']
    ax.set_title(title+f" | q={rec['area_excess']:.2f}\ncup={o['cup_depth']:+.3f}; rim residual={o['rim_residual_rms']:.3f}"+suffix,
                 fontsize=9,color='black' if rec['display_valid'] else 'crimson')


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('root',type=Path); parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--continuations',type=Path)
    parser.add_argument('--interventions',type=Path)
    parser.add_argument('--intervention-continuations',type=Path)
    args=parser.parse_args(); args.out.mkdir(parents=True,exist_ok=False)
    data=read(args.root)
    interventions=read(args.interventions) if args.interventions else {}
    data.update(interventions)
    continued=read(args.continuations) if args.continuations else {}
    if args.intervention_continuations:
        continued.update(read(args.intervention_continuations))
    data.update({name+'-restart':case for name,case in continued.items()})
    allP=np.concatenate([d[3].reshape(-1,3) for d in data.values()])
    low,high=allP.min(0),allP.max(0); span=max(high-low)*1.08
    center=(low+high)/2
    limits=[(float(c-span/2),float(c+span/2)) for c in center]
    (args.out/'scale.json').write_text(json.dumps({'alignment':'proper Kabsch on fixed material core',
        'limits':limits,'camera':{'elevation':28,'azimuth':-62,'projection':'orthographic'},
        'thickness':0,'deformation':None},indent=2)+'\n')
    fig=plt.figure(figsize=(19,7))
    for row,name in enumerate(['narrow','broad']):
        for col,rec in enumerate(data[name][1]['frames']):
            plate(fig.add_subplot(2,6,row*6+col+1,projection='3d'),data[name],col,limits,
                  name+f" | target area +{100*rec['area_excess']:.0f}%")
    fig.suptitle('Equal target area histories | common scale / camera | rigid core alignment only\nBlack: fixed basal chord. Both large-scale backgrounds are saddle-like; no imposed modes.',fontsize=12)
    save(fig,args.out,'histories')
    variants=['','-mirror','-seed19','-seed43','-wide-base','-refined','-diagonal']
    fig=plt.figure(figsize=(10,22))
    for row,variant in enumerate(variants):
        for col,base in enumerate(['narrow','broad']):
            name=base+variant
            plate(fig.add_subplot(7,2,2*row+col+1,projection='3d'),data[name],-1,limits,name)
    fig.suptitle('All final samples retained | equal scale and camera\nAll stability: not assessed. Static certificates do not cover loading motion.',fontsize=12)
    fig.subplots_adjust(hspace=.05)
    save(fig,args.out,'controls')
    if continued:
        fig=plt.figure(figsize=(10,3.4*len(continued)))
        for row,(name,case) in enumerate(continued.items()):
            plate(fig.add_subplot(len(continued),2,2*row+1,projection='3d'),data[name],-1,limits,name+' | failed source')
            plate(fig.add_subplot(len(continued),2,2*row+2,projection='3d'),case,-1,limits,name+' | bounded restart')
        fig.suptitle('Failed terminal frames and bounded same-load restarts\nEach panel states its actual load; unequal loads are not a matched comparison.',fontsize=12)
        save(fig,args.out,'restarts')
    if interventions:
        fig=plt.figure(figsize=(13,5))
        for col,name in enumerate(['narrow-wide-base','narrow-wide-base-mirror','narrow-wide-base-seed43']):
            case=continued.get(name,data[name])
            source='restart' if name in continued else 'original'
            plate(fig.add_subplot(1,3,col+1,projection='3d'),case,-1,limits,name+' | '+source)
        fig.suptitle('Wide attachment follow-up | bowl candidate is a descriptor, stability not assessed\nMirrored seed7 and independent seed43; common scale/camera; no directional bias.',fontsize=12)
        save(fig,args.out,'attachment-followup')
    fig,axs=plt.subplots(2,2,figsize=(11,8))
    for name,color in [('narrow','#b64326'),('broad','#236e91')]:
        for variant,style in [('', '-'),('-seed19','--'),('-seed43',':'),('-mirror','-.')]:
            records=data[name+variant][1]['frames']; x=[r['area_excess'] for r in records]
            for ax,key in zip(axs.flat,['cup_depth','rim_residual_rms','rim_dihedral_rms_deg','rigid_fit_rotation_deg']):
                ax.plot(x,[r['ear_observation'][key] for r in records],style,color=color,label=name+variant)
                invalid=[r for r in records if not r['display_valid']]
                if invalid:
                    ax.scatter([r['area_excess'] for r in invalid],
                               [r['ear_observation'][key] for r in invalid],
                               color='crimson',marker='x',s=55,zorder=5,label='INVALID')
    labels=['Signed quadratic rim/core displacement (saddles included)',
            'Rim height RMS after quadratic subtraction',
            'Near-free-edge internal dihedral RMS (deg)',
            'Core-fit rotation about basal x axis (deg)']
    for ax,label in zip(axs.flat,labels):
        ax.set(xlabel='Target area excess (load, not time)',ylabel=label); ax.grid(alpha=.2)
    axs[0,0].legend(fontsize=7,ncol=2)
    fig.tight_layout(); save(fig,args.out,'measurements')
    fig,axs=plt.subplots(2,2,figsize=(11,8))
    vmin=1.; vmax=max(data[n][0]['face_lambda'][-1].max() for n in ['narrow','broad'])
    for row,name in enumerate(['narrow','broad']):
        arrays,meta,mesh,aligned=data[name]; ax=axs[row,0]
        ax.tripcolor(mesh.X[:,0],mesh.X[:,1],mesh.F,facecolors=arrays['face_lambda'][-1],
                     cmap='viridis',vmin=vmin,vmax=vmax,edgecolors='none')
        free,fixed=boundary_edges(mesh)
        for edges,color,lw in [(free,'#c86123',1),(fixed,'black',4)]:
            for e in edges:
                ax.plot(*mesh.X[e].T,color=color,lw=lw)
        ax.set(aspect='equal',title=name+' | final natural LENGTH multiplier',xlabel='material x',ylabel='material y')
        ax.set_xlim(-1.1,1.1); ax.set_ylim(-.1,1.)
        ax=axs[row,1]
        for fraction,color in [(.5,'#8d94a0'),(.75,'#426c86'),(1.,'#b64326')]:
            i=round(fraction*meta['config']['m']); ids=1+(i-1)*(meta['config']['n']+1)+np.arange(meta['config']['n']+1)
            ax.plot(np.linspace(0,180,len(ids)),aligned[-1,ids,2],color=color,label=f'r={i/meta["config"]["m"]:.2f}')
        ax.set(xlabel='Material angle (degrees; open arc, no FFT)',ylabel='Aligned height',title=name+' | profiles inside the rim')
        ax.set_ylim(limits[2]); ax.legend(); ax.grid(alpha=.2)
    fig.colorbar(ScalarMappable(norm=Normalize(vmin,vmax),cmap='viridis'),ax=axs[:,0],shrink=.55,label='lambda')
    save(fig,args.out,'inputs-profiles')
    # Machine-readable quantitative comparison, including invalid states.
    keys=list(next(iter(data.values()))[1]['frames'][0]['ear_observation'])
    with (args.out/'measurements.csv').open('w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n'); writer.writerow(['case','frame','area_excess','target_area','force_inf','scipy_success','display_valid','geometry','stability']+keys)
        for name,(_,meta,_,_) in data.items():
            for i,r in enumerate(meta['frames']):
                writer.writerow([name,i,r['area_excess'],r['target_area'],r['solver']['free_gradient_inf'],r['solver']['success'],r['display_valid'],r['ear_geometry']['status'],r['stability']]+[r['ear_observation'][k] for k in keys])

if __name__=='__main__':
    main()
