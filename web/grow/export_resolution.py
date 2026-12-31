"""Display-only fixed material identity and all-frame framing; never solves."""
import json
import numpy as np
from folds.mesh import Mesh


def identity(root):
    a = np.load(root/'experiments/overfold/data/v3/narrow/history.npz')
    g = json.loads((root/'experiments/overfold/data/v3/narrow/audit.json').read_text())
    pair = g['frames'][-1]['max_angle_pair']
    return a['X'][a['F'][pair]].mean(axis=(0, 1))


def detail(a, anchor):
    X, F = a['X'], a['F']
    centers = X[F].mean(1)
    mesh = Mesh(X, F, a['fixed'], a['fixed_positions'])
    faces = np.flatnonzero(np.linalg.norm(centers-anchor, axis=1)<.06)
    pairs = mesh.pairs[np.linalg.norm(centers[mesh.pairs].mean(1)-anchor, axis=1)<.06]
    readings = []
    for P in a['P']:
        N = np.cross(P[F[:,1]]-P[F[:,0]], P[F[:,2]]-P[F[:,0]])
        N /= np.linalg.norm(N, axis=1)[:,None]
        angles = np.degrees(np.arccos(np.clip((N[pairs[:,0]]*N[pairs[:,1]]).sum(1), -1, 1)))
        readings.append(float(angles.max()))
    return dict(anchor=anchor.tolist(), radius=.06, faces=faces.tolist(), pairs=pairs.tolist(), localMax=readings)


def framing(root, anchor):
    all_points = []
    for path in ['experiments/overfold/data/v3/narrow', 'experiments/refinement/data/v1/narrow']:
        a = np.load(root/path/'history.npz')
        g = json.loads((root/path/'audit.json').read_text())
        d = detail(a, anchor)
        ids = np.unique(a['F'][d['faces']+g['frames'][-1]['max_angle_pair']])
        all_points.append(a['P'][:,ids].reshape(-1,3))
    P = np.concatenate(all_points)
    return np.r_[P.min(0),P.max(0)].tolist()
