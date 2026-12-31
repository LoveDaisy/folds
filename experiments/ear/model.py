"""Ear input/measurement contract v1; mechanics live only in folds.energy."""
from dataclasses import asdict, dataclass
import numpy as np
from scipy.optimize import brentq
from folds.mesh import Mesh


@dataclass(frozen=True)
class Config:
    schema: str = 'folds.ear.config/1'
    n: int = 40
    m: int = 8
    aspect: float = 0.85
    attachment: float = 0.25
    diagonal: str = 'alternating'
    width: float = 0.08
    beta: float = 2e-4
    seed: int = 7
    noise_sigma: float = 0.002
    mirror: int = 1
    area_excess: tuple = (0., .05, .10, .20, .30, .40)
    def dictionary(self):
        return asdict(self)


def make_mesh(c=Config()):
    """Half ellipse: x=r cos(theta), y=aspect*r sin(theta), 0<=theta<=pi.

    Fixed collinear diameter vertices |x|<=attachment. No normal constraint.
    All other topological boundary EDGES are free, including diameter tails.
    """
    if c.n < 8 or c.m < 3 or not 0 < c.attachment < 1 or c.aspect <= 0:
        raise ValueError('invalid half ellipse')
    if c.diagonal not in ('alternating', 'forward', 'backward'):
        raise ValueError('invalid diagonal')
    theta = np.linspace(0, np.pi, c.n+1)
    r = np.arange(1, c.m+1)/c.m
    X = np.vstack(([0., 0.], np.stack([r[:, None]*np.cos(theta),
                   c.aspect*r[:, None]*np.sin(theta)], axis=-1).reshape(-1, 2)))
    X[np.abs(X) < 1e-14] = 0
    def ix(i, j):
        return 1+(i-1)*(c.n+1)+j
    F = [(0, ix(1, j), ix(1, j+1)) for j in range(c.n)]
    for i in range(1, c.m):
        for j in range(c.n):
            a,b,d,e = ix(i,j),ix(i+1,j),ix(i,j+1),ix(i+1,j+1)
            flip = (i+j)%2 if c.diagonal == 'alternating' else c.diagonal == 'backward'
            F.extend([(a,b,e),(a,e,d)] if flip else [(a,b,d),(b,e,d)])
    boundary = np.r_[0, [ix(i,0) for i in range(1,c.m)],
                      [ix(c.m,j) for j in range(c.n+1)],
                      [ix(i,c.n) for i in range(c.m-1,0,-1)]]
    fixed = np.flatnonzero((X[:,1] == 0) & (np.abs(X[:,0]) <= c.attachment+1e-12))
    if len(fixed) < 3:
        raise ValueError('attachment must include at least three diameter vertices')
    return Mesh(X,np.asarray(F),fixed,np.c_[X[fixed],np.zeros(len(fixed))],
                {'perimeter':boundary,'rim':np.array([ix(c.m,j) for j in range(c.n+1)]),
                 'free':np.setdiff1d(boundary,fixed)})


def boundary_edges(mesh):
    p = mesh.boundaries['perimeter']
    edges = np.c_[p,np.roll(p,-1)]
    attached = np.isin(edges,mesh.fixed).all(axis=1)
    return edges[~attached], edges[attached]


def segment_distance(points, edges, X):
    a,b = X[edges[:,0]],X[edges[:,1]]
    v = b-a
    t = np.clip(np.sum((points[:,None]-a)*v,axis=2)/np.sum(v*v,axis=1),0,1)
    return np.linalg.norm(points[:,None]-a-t[:,:,None]*v,axis=2).min(axis=1)


def fields(mesh):
    edges,_ = boundary_edges(mesh)
    centers = mesh.X[mesh.F].mean(axis=1)
    D = mesh.X[mesh.F[:,1:]]-mesh.X[mesh.F[:,:1]]
    return np.linalg.det(D)/2, segment_distance(centers,edges,mesh.X)


def growth(mesh,width,excess):
    if width <= 0 or excess < 0:
        raise ValueError('positive width/nonnegative excess required')
    area,d = fields(mesh)
    profile = np.exp(-d/width)
    target = area.sum()*(1+excess)
    c = 0. if excess == 0 else brentq(lambda g: np.dot(area,np.exp(2*g*profile))-target,0,10,xtol=5e-15)
    return np.exp(c*profile), float(c)


def align(mesh,P):
    """Proper Kabsch fit on fixed material core; no shape changes in metrics."""
    rim=mesh.X[mesh.boundaries['rim']]
    inside=np.abs(rim[:,0])<1-1e-10
    aspect=float(np.median(rim[inside,1]/np.sqrt(1-rim[inside,0]**2)))
    r = np.sqrt(mesh.X[:,0]**2+(mesh.X[:,1]/aspect)**2)
    # Use mesh coordinates directly for the y cutoff, not growth-dependent labels.
    core = (r <= .55) & (mesh.X[:,1] >= .12)
    if core.sum() < 4:
        raise ValueError('core underresolved')
    Q = np.c_[mesh.X,np.zeros(len(mesh.X))]
    x,y = Q[core].mean(0),P[core].mean(0)
    u,_,vt = np.linalg.svd((Q[core]-x).T@(P[core]-y))
    R = vt.T@np.diag([1,1,np.linalg.det(vt.T@u.T)])@u.T
    return (P-y)@R+x, R, core


def observations(mesh,P):
    aligned,R,core = align(mesh,P)
    X,F = mesh.X,mesh.F
    area,d = fields(mesh)
    z = aligned[:,2]
    # Fixed material quadratic basis describes the large-scale background;
    # coefficients are displacement descriptors, not physical curvatures.
    x,y = X.T
    B = np.c_[np.ones(len(X)),x,y,x*x,x*y,y*y]
    lump = np.zeros(len(X))
    for j in range(3):
        np.add.at(lump,F[:,j],area/3)
    coeff = np.linalg.lstsq(B*np.sqrt(lump[:,None]),z*np.sqrt(lump),rcond=None)[0]
    eig = np.linalg.eigvalsh([[2*coeff[3],coeff[4]],[coeff[4],2*coeff[5]]])
    rim = mesh.boundaries['rim']
    cup = float((B[rim]@coeff).mean()-(B[core]@coeff).mean())
    residual = z-B@coeff
    normals = np.cross(P[F[:,1]]-P[F[:,0]],P[F[:,2]]-P[F[:,0]])
    current_area = np.linalg.norm(normals,axis=1)/2
    normals /= np.linalg.norm(normals,axis=1)[:,None]
    L,J = mesh.pairs.T
    angle = np.arccos(np.clip((normals[L]*normals[J]).sum(1),-1,1))
    band = (d[L]+d[J])/2 < .12
    edges,attached = boundary_edges(mesh)
    free_length = np.linalg.norm(P[edges[:,1]]-P[edges[:,0]],axis=1).sum()
    base_width = float(np.ptp(mesh.fixed_positions[:,0]))
    return {'cup_depth':cup,'quadratic_eigenvalues':eig.tolist(),
            'bowl_same_sign':bool(eig[0]*eig[1]>0),
            'quadratic_residual_rms':float(np.sqrt(np.dot(lump,residual**2)/lump.sum())),
            'rim_residual_rms':float(np.sqrt(np.mean(residual[rim]**2))),
            'rim_dihedral_rms_deg':float(np.rad2deg(np.sqrt(np.mean(angle[band]**2)))),
            'interior_dihedral_rms_deg':float(np.rad2deg(np.sqrt(np.mean(angle[~band]**2)))),
            'max_dihedral_deg':float(np.rad2deg(angle.max())),
            'core_nonplanarity_rms':float(np.sqrt(np.mean(z[core]**2))),
            'aligned_rim_height_mean':float(z[rim].mean()-z[core].mean()),
            'rigid_fit_rotation_deg':float(np.rad2deg(np.arctan2(R[1,2],R[2,2]))),
            'material_free_length':float(np.linalg.norm(X[edges[:,1]]-X[edges[:,0]],axis=1).sum()),
            'free_length_over_base_width':float(free_length/base_width),
            'base_width':base_width,'actual_area':float(current_area.sum()),
            'height_span_lab':float(np.ptp(P[:,2]))}
