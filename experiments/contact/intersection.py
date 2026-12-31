"""Exact dyadic-input proper segment/triangle piercing for diagnostic controls.

A positive witness proves intersection. No witness proves nothing: coplanar
and boundary-only contact remain unresolved by this intentionally small check.
"""

from fractions import Fraction as Q


def proper_piercing(a, b):
    def sub(u, v):
        return [x - y for x, y in zip(u, v)]

    def dot(u, v):
        return sum(x * y for x, y in zip(u, v))

    def cross(u, v):
        return [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]

    a, b = [[[Q(float(x)) for x in row] for row in tri] for tri in (a, b)]
    for swap in (False, True):
        x, y = (b, a) if swap else (a, b)
        u, v = sub(y[1], y[0]), sub(y[2], y[0])
        normal = cross(u, v)
        area = dot(normal, normal)
        if area == 0:
            continue
        for i in range(3):
            w, edge = sub(x[i], y[0]), sub(x[(i + 1) % 3], x[i])
            den = dot(normal, edge)
            if den == 0:
                continue
            t = -dot(normal, w) / den
            if not 0 < t < 1:
                continue
            hit = [c + t * d for c, d in zip(w, edge)]
            s = dot(cross(hit, v), normal) / area
            r = dot(cross(u, hit), normal) / area
            if s > 0 and r > 0 and s + r < 1:
                return dict(
                    kind="proper_segment_triangle_piercing",
                    swapped=swap,
                    edge=[i, (i + 1) % 3],
                    segment_t=str(t),
                    face_barycentric=[str(1 - s - r), str(s), str(r)],
                    arithmetic="exact rational on float64 inputs",
                )
    return None
