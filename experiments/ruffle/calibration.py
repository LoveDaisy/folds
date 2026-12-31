"""Known smooth geometries: independent continuum second-form integrals."""
import argparse
from pathlib import Path
import numpy as np
from folds.mesh import Mesh, ring
from folds.ruffle_patch_v2 import PatchSheet
from .study import write_json, make_mesh


def square(n, diagonal):
    x=np.linspace(-.5,.5,n+1);X=np.array([(a,b) for a in x for b in x]);F=[]
    for i in range(n):
        for j in range(n):
            a=i*(n+1)+j;b=a+n+1;c=a+1;d=b+1
            flip=(i+j)%2 if diagonal=='alternating' else diagonal=='backward'
            F.extend([(a,b,d),(a,d,c)] if flip else [(a,b,c),(b,d,c)])
    return Mesh(X,np.array(F),np.array([],int),np.empty((0,3)))


def cylinder(mesh, angle, radius=2.):
    t=np.deg2rad(angle);u=mesh.X @ np.array([np.cos(t),np.sin(t)]);v=mesh.X @ np.array([-np.sin(t),np.cos(t)])
    return np.c_[radius*np.sin(u/radius),v,radius*(1-np.cos(u/radius))]


def measure():
    rows=[]
    for n in (8,16,32):
        for diag in ('forward','backward','alternating'):
            mesh=square(n,diag);sheet=PatchSheet(mesh,1.)
            for angle in (0,15,30,45,60,75,90):
                eb=sheet.evaluate(cylinder(mesh,angle),np.ones(len(mesh.F)))[1]
                exact=.5/4
                rows.append(dict(geometry='cylinder-square',n=n,diagonal=diag,angle_degrees=angle,measured=eb,continuum=exact,relative_error=eb/exact-1))
    short=[]
    for n in (4,8,16,32):
        for diagonal in ('forward','backward','alternating'):
            base=square(n,diagonal);mesh=Mesh(base.X*.1,base.F,base.fixed,base.fixed_positions)
            sheet=PatchSheet(mesh,1.)
            for radius in (.025,.05,.1):
                for angle in (0,30,45,60,90):
                    eb=sheet.evaluate(cylinder(mesh,angle,radius),np.ones(len(mesh.F)))[1]
                    exact=.1**2/(2*radius**2)
                    short.append(dict(n=n,diagonal=diagonal,radius=radius,material_step=.1/n,step_over_radius=.1/n/radius,angle_degrees=angle,measured=eb,continuum=exact,relative_error=eb/exact-1))
    sphere=[]
    for n,m in ((48,12),(96,20),(144,32),(192,40)):
        mesh=make_mesh(dict(n=n,m=m,r0=.4,grading=1.5,diagonal='alternating'))
        sheet=PatchSheet(mesh,1.)
        for angle in (0,22.5,45,67.5,90):
            eb=sheet.evaluate(cylinder(mesh,angle),np.ones(len(mesh.F)))[1]
            exact=sheet.A.sum()/8
            rows.append(dict(geometry='cylinder-graded-annulus',n=n,m=m,angle_degrees=angle,measured=eb,continuum=exact,relative_error=eb/exact-1,stencil=sheet.stencil))
        radius=2.;r2=np.sum(mesh.X**2,axis=1);P=np.c_[mesh.X,np.sqrt(radius**2-r2)]
        eb=sheet.evaluate(P,np.ones(len(mesh.F)))[1]
        exact=np.pi/2*((1-.4**2)/radius**2+radius**2*(1/(radius**2-1)-1/(radius**2-.4**2)))
        sphere.append(dict(n=n,m=m,measured=eb,continuum=exact,relative_error=eb/exact-1,domain_note='continuum circular annulus versus inscribed polygon'))
    return dict(model='quadratic-patch-natural-v2',coefficient=1.,cylinders=rows,short_radius_cylinders=short,spheres=sphere,
                interpretation='Reference Frobenius second-form energy; kappa is not calibrated thickness. Boundary stencils one-sided. Cylinder integral A/(2R^2), sphere graph integral analytical; no fitting of kappa.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);args=p.parse_args();write_json(args.out,measure())
