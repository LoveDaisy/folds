"""One authoritative energy: original note §3, unweighted discrete beta."""
import numpy as np
from .mesh import Mesh


class DegenerateFace(ValueError):
    pass


class Sheet:
    def __init__(self, mesh: Mesh, beta: float, area_floor=1e-12):
        if beta < 0 or not np.isfinite(beta):
            raise ValueError("beta must be finite and nonnegative")
        self.mesh, self.beta, self.area_floor = mesh, float(beta), area_floor
        D = mesh.X[mesh.F[:, 1:]] - mesh.X[mesh.F[:, :1]]
        self.A = np.linalg.det(D)/2
        self.Q = np.linalg.inv(D)
        self.L, self.R = mesh.pairs.T

    def evaluate(self, P, lam):
        """Return (stretch, bend, full gradient); constraints handled by solver."""
        P, lam = np.asarray(P), np.asarray(lam)
        if P.shape != (len(self.mesh.X), 3) or not np.isfinite(P).all():
            raise ValueError("P must be finite (V,3)")
        if lam.shape != (len(self.mesh.F),) or not np.isfinite(lam).all() or np.any(lam <= 0):
            raise ValueError("one finite positive natural length multiplier per face required")
        F, L, R = self.mesh.F, self.L, self.R
        e = P[F[:, 1:]] - P[F[:, :1]]
        T = self.Q/lam[:, None, None]
        J = T @ e
        C = J @ J.transpose(0, 2, 1) - np.eye(2)
        w = self.A*lam**2
        Es = np.sum(w[:, None, None]*C**2)/8
        G = (w[:, None, None]/2)*(T.transpose(0, 2, 1) @ C @ J)
        u, v = e[:, 0], e[:, 1]
        N = np.cross(u, v)
        size = np.linalg.norm(N, axis=1, keepdims=True)
        if size.min() < self.area_floor:
            raise DegenerateFace("current double-area below area_floor")
        N /= size
        diff = N[L]-N[R]
        Eb = self.beta*np.sum(diff**2)/2
        B = np.zeros_like(N)
        np.add.at(B, L, self.beta*diff)
        np.add.at(B, R, -self.beta*diff)
        B = (B-N*(N*B).sum(1, keepdims=True))/size
        G[:, 0] += np.cross(v, B)
        G[:, 1] += np.cross(B, u)
        grad = np.zeros_like(P)
        np.add.at(grad, F[:, 0], -G.sum(1))
        np.add.at(grad, F[:, 1], G[:, 0])
        np.add.at(grad, F[:, 2], G[:, 1])
        if not np.isfinite(Es+Eb) or not np.isfinite(grad).all():
            raise ValueError("nonfinite energy/gradient")
        return float(Es), float(Eb), grad
