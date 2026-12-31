"""Exact planar height Hessian + independent energy-difference validation.

Eigenvalues use the Euclidean nodal-height norm (no mass weighting).
"""
import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix


def height_hessian(sheet, P, lam):
    mesh = sheet.mesh
    if np.max(np.abs(P[:, 2])) > 1e-13:
        raise ValueError("height Hessian only defined here at z=0")
    F = mesh.F
    e = P[F[:, 1:]] - P[F[:, :1]]
    if np.any(np.linalg.det(e[:, :, :2]) <= 1e-12):
        raise ValueError("planar branch must retain positive projected orientation")
    T = sheet.Q/lam[:, None, None]
    J = T @ e
    C = J @ J.transpose(0, 2, 1)-np.eye(2)
    w = sheet.A*lam**2
    # e_z = S @ local nodal heights; geometric stiffness of membrane stress.
    S = np.array([[-1., 1., 0.], [-1., 0., 1.]])
    M = (w[:, None, None]/2)*(T.transpose(0, 2, 1) @ C @ T)
    local = S.T @ M @ S
    rows = np.broadcast_to(F[:, :, None], local.shape).ravel().tolist()
    cols = np.broadcast_to(F[:, None, :], local.shape).ravel().tolist()
    vals = local.ravel().tolist()
    # d(normal_xy)/d(z) = -inv(current planar edge matrix) @ S.
    B = -np.linalg.inv(e[:, :, :2]) @ S
    for l, r in mesh.pairs:
        ids = np.union1d(F[l], F[r])
        V = np.zeros((2, len(ids)))
        V[:, np.searchsorted(ids, F[l])] += B[l]
        V[:, np.searchsorted(ids, F[r])] -= B[r]
        local_b = sheet.beta*V.T @ V
        rows.extend(np.broadcast_to(ids[:, None], local_b.shape).ravel())
        cols.extend(np.broadcast_to(ids[None, :], local_b.shape).ravel())
        vals.extend(local_b.ravel())
    H = coo_matrix((vals, (rows, cols)), shape=(len(P), len(P))).tocsr()
    return H[mesh.free][:, mesh.free]


def spectrum(sheet, P, lam, count=8):
    if count < 1 or not len(sheet.mesh.free):
        raise ValueError("spectrum requires free heights and positive eigenpair count")
    H = height_hessian(sheet, P, lam)
    count = min(count, len(sheet.mesh.free))
    values, vectors = eigh(H.toarray(), subset_by_index=(0, count-1), driver="evr")
    residuals = np.linalg.norm(H @ vectors-vectors*values, axis=0)
    return values, vectors, residuals


def energy_curvature(sheet, P, lam, v, epsilons=(1e-2, 3e-3, 1e-3, 3e-4, 1e-4)):
    """Full energy central difference; v has free-height Euclidean norm 1."""
    d = np.zeros_like(P)
    d[sheet.mesh.free, 2] = v
    es, eb, _ = sheet.evaluate(P, lam)
    E0 = es+eb
    rows = []
    for h in epsilons:
        a, b, _ = sheet.evaluate(P+h*d, lam)
        c, dE, _ = sheet.evaluate(P-h*d, lam)
        rows.append({"epsilon": h, "plus_delta": a+b-E0,
                     "minus_delta": c+dE-E0, "curvature": (a+b+c+dE-2*E0)/h**2})
    return rows


def unstable_perturbation(sheet, P, lam, values, vectors, rng,
                          rms=0.02, cluster_atol=1e-7, cluster_rtol=0.05):
    """Random direction in lowest near-degenerate eigenspace; energy backtracking.

    No future frame or circumferential mode is supplied. +/- are symmetry mates.
    Failure to find resolvable descent is explicit, not interpreted as stability.
    """
    if values[0] >= -1e-9:
        return P.copy(), {"status": "no_resolved_negative_mode"}
    width = max(cluster_atol, cluster_rtol*abs(values[0]))
    active = np.flatnonzero((values <= values[0]+width) & (values < -1e-9))
    if len(active) == len(values):
        raise ValueError("lowest cluster truncated; request more eigenpairs")
    coeff = rng.normal(size=len(active))
    v = vectors[:, active] @ coeff
    v /= np.linalg.norm(v)
    Es, Eb, _ = sheet.evaluate(P, lam)
    E0 = Es+Eb
    amplitude = rms*np.sqrt(len(v))
    for trial in range(24):
        candidate = P.copy()
        candidate[sheet.mesh.free, 2] += amplitude*v
        a, b, _ = sheet.evaluate(candidate, lam)
        if a+b < E0-max(1e-16, abs(E0)*1e-12):
            return candidate, {"status": "energy_descent", "cluster_indices": active.tolist(),
                               "cluster_coefficients": coeff.tolist(), "amplitude_l2": amplitude,
                               "delta_energy": a+b-E0, "backtracks": trial}
        amplitude /= 2
    return P.copy(), {"status": "descent_unresolved", "cluster_indices": active.tolist()}


def height_state(value):
    return ("negative_height_curvature" if value < -1e-9 else
            "positive_height_curvature" if value > 1e-9 else "unresolved_near_zero")
