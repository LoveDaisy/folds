"""Triangle witnesses for contact. No elasticity, topology exclusions or CCD here."""

import numpy as np


def _segments(a, b, c, d):
    """Batched closest segment points; endpoints cover parallel/degenerate cases."""
    u, v, w = b - a, d - c, a - c
    A, B, C = (u * u).sum(-1), (u * v).sum(-1), (v * v).sum(-1)
    D, E = (u * w).sum(-1), (v * w).sum(-1)
    normal = np.cross(u, v)
    den = (normal * normal).sum(-1)
    s = np.divide(
        (np.cross(-w, v) * normal).sum(-1), den, out=np.zeros_like(A), where=den > 0
    )
    t = np.divide(
        (np.cross(-w, u) * normal).sum(-1), den, out=np.zeros_like(A), where=den > 0
    )
    candidates = [(np.clip(s, 0, 1), np.clip(t, 0, 1))]
    for x in (0.0, 1.0):
        candidates.append(
            (
                np.full_like(A, x),
                np.clip(
                    np.divide(E + x * B, C, out=np.zeros_like(C), where=C > 0), 0, 1
                ),
            )
        )
        candidates.append(
            (
                np.clip(
                    np.divide(x * B - D, A, out=np.zeros_like(A), where=A > 0), 0, 1
                ),
                np.full_like(A, x),
            )
        )
    ds, ss, tt = [], [], []
    for s, t in candidates:
        ds.append(((a + s[..., None] * u - c - t[..., None] * v) ** 2).sum(-1))
        ss.append(s)
        tt.append(t)
    k = np.argmin(ds, axis=0)
    rows = np.arange(len(a))
    return np.array(ss)[k, rows], np.array(tt)[k, rows]


def triangle_distance(a, b):
    """Batched triangle distance and barycentric witnesses (N,3,3).

    All VF and EE features, plus segment/face piercing. Witnesses at ties are
    one-sided derivatives; this function alone is NOT a separation certificate.
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.shape != b.shape or a.ndim != 3 or a.shape[1:] != (3, 3):
        raise ValueError("expected matching (N,3,3) triangles")
    n = len(a)
    rows = np.arange(n)
    eye = np.eye(3)
    ds = []
    aa = []
    bb = []

    def add(wa, wb):
        p = (a * wa[..., None]).sum(1)
        q = (b * wb[..., None]).sum(1)
        ds.append(((p - q) ** 2).sum(1))
        aa.append(wa)
        bb.append(wb)

    # Closest interior face projection; all outside projections are covered by EE.
    for swap in (False, True):
        x, y = (b, a) if swap else (a, b)
        u, v = y[:, 1] - y[:, 0], y[:, 2] - y[:, 0]
        normal = np.cross(u, v)
        den = (normal * normal).sum(1)
        for i in range(3):
            w = x[:, i] - y[:, 0]
            s = np.divide(
                (np.cross(w, v) * normal).sum(1), den, out=np.zeros(n), where=den > 0
            )
            t = np.divide(
                (np.cross(u, w) * normal).sum(1), den, out=np.zeros(n), where=den > 0
            )
            wb = np.stack((1 - s - t, s, t), axis=1)
            wa = np.broadcast_to(eye[i], (n, 3))
            add(wb, wa) if swap else add(wa, wb)
            ds[-1] = np.where((wb >= 0).all(1) & (den > 0), ds[-1], np.inf)
    for i in range(3):
        for j in range(3):
            s, t = _segments(a[:, i], a[:, (i + 1) % 3], b[:, j], b[:, (j + 1) % 3])
            wa = (1 - s[:, None]) * eye[i] + s[:, None] * eye[(i + 1) % 3]
            wb = (1 - t[:, None]) * eye[j] + t[:, None] * eye[(j + 1) % 3]
            add(wa, wb)
    # A segment can pierce a face while every VF/EE distance is positive.
    for swap in (False, True):
        x, y = (b, a) if swap else (a, b)
        u, v = y[:, 1] - y[:, 0], y[:, 2] - y[:, 0]
        normal = np.cross(u, v)
        det = (normal * normal).sum(1)
        for i in range(3):
            w = x[:, i] - y[:, 0]
            edge = x[:, (i + 1) % 3] - x[:, i]
            den = (normal * edge).sum(1)
            t = np.divide(-(normal * w).sum(1), den, out=np.zeros(n), where=den != 0)
            hit = w + t[:, None] * edge
            s = np.divide(
                (np.cross(hit, v) * normal).sum(1), det, out=np.zeros(n), where=det > 0
            )
            r = np.divide(
                (np.cross(u, hit) * normal).sum(1), det, out=np.zeros(n), where=det > 0
            )
            wb = np.stack((1 - s - r, s, r), axis=1)
            wa = (1 - t[:, None]) * eye[i] + t[:, None] * eye[(i + 1) % 3]
            add(wb, wa) if swap else add(wa, wb)
            valid = (den != 0) & (det > 0) & (t >= 0) & (t <= 1) & (wb >= 0).all(1)
            ds[-1] = np.where(valid, 0.0, np.inf)
    k = np.argmin(ds, axis=0)
    return (
        np.sqrt(np.maximum(0, np.array(ds)[k, rows])),
        np.array(aa)[k, rows],
        np.array(bb)[k, rows],
    )
