"""Conservative sufficient condition: injective XY projection implies no 3D crossing.

This is a static, zero-thickness check; no collision response or swept-step claim.
Failure of the certificate is UNKNOWN, never proof of self-intersection.
"""
import numpy as np


def projection_certificate(mesh, P, tol=1e-12):
    P = np.asarray(P, dtype=np.float64)
    if P.shape != (len(mesh.X), 3) or not np.isfinite(P).all():
        return {"status": "invalid", "reason": "nonfinite_or_wrong_shape"}
    if not np.isfinite(tol) or tol < 0:
        raise ValueError("tol must be finite and nonnegative")
    # Work at unit extent; retain an allowance for subtraction of large offsets.
    xy = P[:, :2]
    scale = float(np.max(np.ptp(xy, axis=0)))
    if not np.isfinite(scale) or scale <= 0:
        return {"status": "unknown", "reason": "unresolved_projection_scale"}
    margin = max(tol, 64*np.finfo(np.float64).eps * max(1., float(np.max(np.abs(xy)))/scale))
    if not np.isfinite(margin) or margin >= 1e-3:
        return {"status": "unknown", "reason": "coordinate_precision_insufficient"}
    P = P.copy()
    P[:, :2] = (xy-xy[0])/scale
    T = P[mesh.F, :2]
    tol = margin
    e = T[:, 1:]-T[:, :1]
    det = e[:, 0, 0]*e[:, 1, 1]-e[:, 0, 1]*e[:, 1, 0]
    det_margin = 4*tol*np.maximum(np.linalg.norm(e[:, 0], axis=1)+np.linalg.norm(e[:, 1], axis=1), tol)
    if np.any(det <= det_margin):
        return {"status": "unknown", "reason": "projected_face_not_strictly_positive",
                "min_normalized_projected_double_area": float(det.min())}
    lo, hi = T.min(1), T.max(1)
    checked = 0
    for i in range(len(T)):
        candidates = np.flatnonzero(np.all(hi[i]+tol >= lo[i+1:], axis=1) &
                                    np.all(hi[i+1:]+tol >= lo[i], axis=1))+i+1
        for j in candidates:
            shared = np.intersect1d(mesh.F[i], mesh.F[j])
            if len(shared) == 2:
                # Consistent orientation + positive determinants put the two
                # opposite vertices on opposite sides of their shared edge.
                continue
            checked += 1
            edges = np.concatenate((np.roll(T[i], -1, axis=0)-T[i],
                                    np.roll(T[j], -1, axis=0)-T[j]))
            axes = np.stack((-edges[:, 1], edges[:, 0]), axis=1)
            axes /= np.linalg.norm(axes, axis=1)[:, None]
            a, b = T[i] @ axes.T, T[j] @ axes.T
            gap = np.maximum(b.min(0)-a.max(0), a.min(0)-b.max(0))
            if not len(shared):
                if np.max(gap) <= tol:
                    return {"status": "unknown", "reason": "nonadjacent_projected_overlap_or_near_contact",
                            "face_pair": [i, int(j)]}
            else:
                # Separation through the exactly shared vertex. Compute relative
                # coordinates to make its dot product exactly zero. A strict
                # margin for every nonshared point prevents a near-collinear
                # nonshared edge from being silently treated as disjoint.
                origin = P[shared[0], :2]
                ai = (T[i]-origin) @ axes.T
                bj = (T[j]-origin) @ axes.T
                ai = ai[mesh.F[i] != shared[0]]
                bj = bj[mesh.F[j] != shared[0]]
                separated = ((ai.min(0) > tol) & (bj.max(0) < -tol)) | ((bj.min(0) > tol) & (ai.max(0) < -tol))
                if not np.any(separated):
                    # The supporting separator may lie strictly between edge
                    # normals rather than on one. Test bisectors as well.
                    rays = np.concatenate((T[i][mesh.F[i] != shared[0]]-origin,
                                           T[j][mesh.F[j] != shared[0]]-origin))
                    rays /= np.linalg.norm(rays, axis=1)[:, None]
                    angles = np.sort(np.arctan2(rays[:, 1], rays[:, 0]))
                    probes = (angles+np.r_[angles[1:], angles[0]+2*np.pi])/2
                    directions = np.stack((np.cos(probes), np.sin(probes)), axis=1)
                    ai = (T[i][mesh.F[i] != shared[0]]-origin) @ directions.T
                    bj = (T[j][mesh.F[j] != shared[0]]-origin) @ directions.T
                    separated = ((ai.min(0) > tol) & (bj.max(0) < -tol)) | ((bj.min(0) > tol) & (ai.max(0) < -tol))
                    # Also test bisectors of the normals, to avoid requiring an
                    # arbitrary coordinate axis as a separator.
                    normals = np.stack((-rays[:, 1], rays[:, 0]), axis=1)
                    extra = np.array([u+v for u in normals for v in normals if np.linalg.norm(u+v) > 1e-10])
                    extra /= np.linalg.norm(extra, axis=1)[:, None]
                    a2 = (T[i][mesh.F[i] != shared[0]]-origin) @ extra.T
                    b2 = (T[j][mesh.F[j] != shared[0]]-origin) @ extra.T
                    more = ((a2.min(0) > tol) & (b2.max(0) < -tol)) | ((b2.min(0) > tol) & (a2.max(0) < -tol))
                    if not (np.any(separated) or np.any(more)):
                        return {"status": "unknown", "reason": "shared_vertex_projection_unresolved",
                                "face_pair": [i, int(j)]}
    return {"status": "certified_no_intersection", "method": "injective_xy_projection_v2",
            "relative_tolerance": tol, "projection_scale": scale, "dtype": "float64", "min_normalized_projected_double_area": float(det.min()),
            "non_edge_pairs_checked": checked,
            "scope": "static_piecewise_linear_zero_thickness_surface"}
