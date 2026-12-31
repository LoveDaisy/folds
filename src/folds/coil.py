"""coil-hinge/1: free XYZ sheet, original stretch + signed natural hinges.

No reuse/redefinition of the original beta. See experiments/coil/MODEL.md.
"""
from dataclasses import dataclass
import numpy as np
from .mesh import Mesh
from .energy import Sheet, DegenerateFace


@dataclass(frozen=True)
class CoilConfig:
    nx: int = 20
    ny: int = 3
    width: float = .16
    diagonal: str = 'forward'
    angle: float = 0.0
    rigidity: float = .0002
    edge_growth: float = 0.0

    def __post_init__(self):
        if (type(self.nx) is not int or type(self.ny) is not int or self.nx < 4 or self.ny < 2
            or self.diagonal not in ('forward', 'backward', 'alternating')
            or not np.isfinite([self.width, self.angle, self.rigidity, self.edge_growth]).all()
            or self.width <= 0 or self.rigidity <= 0):
            raise ValueError('invalid coil configuration')


class Coil:
    def __init__(self, config=CoilConfig()):
        self.config = config
        c = config
        self.X = np.array([(x, y) for x in np.linspace(0, 1, c.nx+1)
                           for y in np.linspace(-c.width/2, c.width/2, c.ny+1)])
        faces = []
        for i in range(c.nx):
            for j in range(c.ny):
                a = i*(c.ny+1)+j
                b, d, e = a+c.ny+1, a+c.ny+2, a+1
                flip = c.diagonal == 'backward' or (c.diagonal == 'alternating' and (i+j)%2)
                faces.extend([(a,b,e),(b,d,e)] if flip else [(a,b,d),(a,d,e)])
        self.F = np.array(faces)
        # Three noncollinear material points of the first cell remove rigid motion;
        # this small flat fixture also constrains their strain (documented).
        self.fixed = np.array([0, c.ny+1, c.ny+2])
        self.mesh = Mesh(self.X, self.F, self.fixed, np.c_[self.X[self.fixed], np.zeros(3)])
        self.free = self.mesh.free
        self.stretch = Sheet(self.mesh, beta=0)
        self.L, self.R = self.mesh.pairs.T
        edges = []
        for l, r in self.mesh.pairs:
            common = set(self.F[l]) & set(self.F[r])
            edges.append(next((a,b) for a,b in zip(self.F[l], np.roll(self.F[l],-1))
                              if a in common and b in common))
        self.edges = np.array(edges)
        v = self.X[self.edges[:,1]] - self.X[self.edges[:,0]]
        length = np.linalg.norm(v, axis=1)
        m = np.stack((-v[:,1],v[:,0]),1)/length[:,None]
        self.dual = 2*(self.stretch.A[self.L]+self.stretch.A[self.R])/(3*length)
        self.weight = length/self.dual
        direction = np.array([np.cos(c.angle),np.sin(c.angle)])
        self.target_per_k = self.dual*(m @ direction)**2
        self.face_edge = (2*self.X[self.F].mean(1)[:,1]/c.width)**2

    def flat(self):
        return self.mesh.flat()

    def pack(self, p):
        return p[self.free].ravel().copy()

    def positions(self, q):
        p = self.flat()
        p[self.free] = np.asarray(q).reshape(-1,3)
        return p

    def elastic(self, p, k):
        lam = np.exp(self.config.edge_growth*(k/8)*self.face_edge)
        es, _, grad = self.stretch.evaluate(p, lam)
        tri = p[self.F]
        u, v = tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]
        N = np.cross(u,v)
        area = np.linalg.norm(N,axis=1)
        if np.min(area) <= self.stretch.area_floor:
            raise DegenerateFace('degenerate coil triangle')
        n = N/area[:,None]
        ev = p[self.edges[:,1]]-p[self.edges[:,0]]
        el = np.linalg.norm(ev,axis=1)
        t = ev/el[:,None]
        a,b = n[self.L],n[self.R]
        cross = np.cross(a,b)
        s, c = np.sum(t*cross,1),np.sum(a*b,1)
        theta = -np.arctan2(s,c)
        residual = theta-k*self.target_per_k
        w = self.config.rigidity*self.weight
        eb = float(.5*np.sum(w*residual**2))
        ds = -w*residual*c/(s*s+c*c)
        dc = w*residual*s/(s*s+c*c)
        bn = np.zeros_like(n)
        np.add.at(bn,self.L,ds[:,None]*np.cross(b,t)+dc[:,None]*b)
        np.add.at(bn,self.R,ds[:,None]*np.cross(t,a)+dc[:,None]*a)
        bn = (bn-n*np.sum(n*bn,1)[:,None])/area[:,None]
        gu,gv = np.cross(v,bn),np.cross(bn,u)
        np.add.at(grad,self.F[:,0],-gu-gv)
        np.add.at(grad,self.F[:,1],gu)
        np.add.at(grad,self.F[:,2],gv)
        bt = ds[:,None]*cross
        bt = (bt-t*np.sum(t*bt,1)[:,None])/el[:,None]
        np.add.at(grad,self.edges[:,0],-bt)
        np.add.at(grad,self.edges[:,1],bt)
        return es+eb,grad,dict(stretch=es,natural_hinge=eb)
