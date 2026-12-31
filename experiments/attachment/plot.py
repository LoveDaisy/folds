"""Common-scale plates from archived vertices, with explicit source/frame labels."""
import argparse
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from folds.history import load
from experiments.ear.model import make_mesh, align, Config as EarConfig
from experiments.ear.plot import plate, save
from .model import Config, cases
from .summarize import summarize


def read(path,ear=False):
    a,m=load(path); c=(EarConfig if ear else Config)(**m['config']); mesh=make_mesh(c)
    return a,m,mesh,np.array([align(mesh,P)[0] for P in a['P']])


def figures(root,out):
    root=Path(root); out=Path(out); out.mkdir(parents=True,exist_ok=False)
    result=summarize(root); rows=result['rows']; study=json.loads((root/'study.json').read_text())
    data={}
    for spec in study['matrices']:
        directory=spec['directory']
        for item in json.loads((root/directory/'index.json').read_text())['cases']:
            data[(directory,item['case'])]=read(root/directory/item['case'])
    ear=Path(__file__).resolve().parents[1]/'ear'/'data'
    for check in result['legacy_input_path_checks']:
        for r in check['loads']:
            if r['source'] is not None:
                key=('ear/'+r['directory'],check['ear_case'])
                if key not in data: data[key]=read(ear/r['directory']/check['ear_case'],ear=True)
    allP=np.concatenate([d[3].reshape(-1,3) for d in data.values()])
    low,high=allP.min(0),allP.max(0); span=max(high-low)*1.08; center=(low+high)/2
    limits=[(float(v-span/2),float(v+span/2)) for v in center]
    scale={'alignment':'ear proper Kabsch on fixed material core, rendering only','limits':limits,
           'camera':{'elevation':28,'azimuth':-62,'projection':'orthographic'},
           'thickness':0,'height_magnification':1,'smoothing':False,
           'color':'coolwarm, same aligned z limits as geometry','panels':[]}
    def panel(fig,nrow,ncol,index,r,title):
        directory=r['directory']; name=r['case']; frame=r['frame']
        if frame is None:
            # Missing target remains a missing panel, not a terminal low-load substitute.
            ax=fig.add_subplot(nrow,ncol,index); ax.axis('off')
            ax.text(.5,.5,title+'\nNO VALID/AVAILABLE FRAME',ha='center',va='center',color='crimson')
            return
        detail=title.replace(name, "").strip(" |")
        label=f"{name}\n{detail}\n{directory} #{frame}\n"
        ax=fig.add_subplot(nrow,ncol,index,projection='3d')
        plate(ax,data[(directory,name)],frame,limits,label)
        ax.title.set_fontsize(7)
        scale['panels'].append({'title':title,'directory':directory,'case':name,'frame':frame,
                                'area_excess':data[(directory,name)][1]['frames'][frame]['area_excess']})
    fig=plt.figure(figsize=(18,13))
    for i,name in enumerate(cases('primary')):
        for j,q in enumerate([.05,.20,.40]):
            r=next(x for x in rows if x['case']==name and x['area_excess']==q)
            panel(fig,4,3,3*i+j+1,r,name+' | '+str(r['source']))
    fig.suptitle('Independent positional fixation F / prescribed growth partition G\nSame scale, color and orthographic camera; rigid core alignment only; stability not assessed')
    save(fig,out,'factorial')
    fig=plt.figure(figsize=(17,15))
    for i,name in enumerate(cases('primary')):
        for j,suffix in enumerate(['','-mirror','-seed43','-diagonal']):
            r=next(x for x in rows if x['case']==name+suffix and x['area_excess']==.4)
            panel(fig,4,4,4*i+j+1,r,name+suffix+' | '+str(r['source']))
    fig.suptitle('All four cells at identical q=.40; missing stays missing\nUnbiased mirrors and seed43; backward diagonals keep identical vertex noise; same camera/scale')
    save(fig,out,'controls')
    failed=result['failed_or_uncertified_frames']
    if failed:
        fig=plt.figure(figsize=(14,3.6*len(failed)))
        for i,r in enumerate(failed):
            panel(fig,len(failed),2,2*i+1,r,r['source']+' | FAILURE RETAINED')
            candidates=[x for x in rows if x['case']==r['case'] and x['area_excess']==r['area_excess']]
            panel(fig,len(failed),2,2*i+2,candidates[0],'same-load selected | '+str(candidates[0]['source']))
        fig.suptitle('Failed coordinates and same-load evidence; failure is not equilibrium')
        save(fig,out,'failures')
    legacy=result['legacy_input_path_checks']
    fig=plt.figure(figsize=(15,3.5*len(legacy)))
    for i,item in enumerate(legacy):
        r=next(x for x in item['loads'] if x['area_excess']==.4)
        old={'directory':'ear/'+r['directory'],'case':item['ear_case'],'frame':r['frame']}
        new=next(x for x in rows if x['case']==item['case'] and x['area_excess']==.4)
        panel(fig,len(legacy),2,2*i+1,old,'ear v1 | '+str(r['source']))
        panel(fig,len(legacy),2,2*i+2,new,'attachment | '+str(new['source']))
    fig.suptitle('Identical diagonal-cell physical inputs, different perturbation mapping / solver histories\nAll archived branches retained; new vs old is NOT an isolated fixation experiment')
    save(fig,out,'legacy')
    fig,axs=plt.subplots(2,2,figsize=(12,7))
    maxima=[]
    for n in cases('primary'):
        with np.load(root/'v1'/n/'inputs.npz',allow_pickle=False) as f:
            maxima.append(float(f['face_lambda_schedule'].max()))
    vmax=max(maxima)
    for ax,(name,c) in zip(axs.flat,cases('primary').items()):
        mesh=data[('v1',name)][2]
        with np.load(root/'v1'/name/'inputs.npz',allow_pickle=False) as f:
            pc=ax.tripcolor(*mesh.X.T,mesh.F,facecolors=f['face_lambda_schedule'][-1],vmin=1,vmax=vmax,cmap='viridis')
            for edges,color,lw,ls in [(f['growth_reference_edges'],'#d97525',1.5,'--'),(f['fixed_edges'],'black',4,'-')]:
                for e in edges: ax.plot(*mesh.X[e].T,color=color,lw=lw,ls=ls)
            ax.scatter(*mesh.X[f['fixed_mask']].T,s=9,color='black',zorder=5)
        ax.set(aspect='equal',xlim=(-1.1,1.1),ylim=(-.08,.95),title=name+' | prescribed input q=.40',xlabel='material x',ylabel='material y')
    fig.colorbar(pc,ax=list(axs.flat),shrink=.7,label='natural LENGTH multiplier; one common range')
    fig.suptitle('Black: actual fixed edges/vertices; orange dashed: prescribed growth reference segments\nCrossed reference sets are artificial partitions, not the actual natural free boundary')
    save(fig,out,'inputs')
    fig,axs=plt.subplots(1,3,figsize=(15,4.5))
    for name in cases('primary'):
        r=[x for x in rows if x['case']==name and x['display_valid']]
        for ax,key in zip(axs,['cup_depth','rim_residual_rms','common_band_dihedral_rms_deg']):
            ax.plot([x['area_excess'] for x in r],[x[key] for x in r],'.-',label=name)
    for ax,label in zip(axs,['signed background displacement (saddles included)','outer-rim residual RMS','dihedral RMS on common narrow-reference band (deg)']):
        ax.set(xlabel='target area excess (not physical time)',ylabel=label); ax.grid(alpha=.2)
    axs[0].legend(); fig.tight_layout(); save(fig,out,'measurements')
    (out/'scale.json').write_text(json.dumps(scale,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('root',type=Path); p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(); figures(a.root,a.out)

if __name__=='__main__': main()
