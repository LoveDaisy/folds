"""Full xyz finite-difference Hessian of the authoritative shared gradient.

Local energy supports (face or adjacent-face union) allow disjoint-column
coloring. No surrogate energy, height restriction, or mass weighting is used.
"""
import numpy as np
from scipy.linalg import eigh
from scipy.sparse import bmat, csr_matrix


def supports(mesh):
    """Row support per free xyz column, in free vertex order / xyz order."""
    inverse = np.full(len(mesh.X), -1, dtype=int)
    inverse[mesh.free] = np.arange(len(mesh.free))
    neighbors = [set() for _ in mesh.free]
    groups = list(mesh.F) + [np.union1d(mesh.F[l], mesh.F[r]) for l, r in mesh.pairs]
    for group in groups:
        ids = inverse[group]
        ids = ids[ids >= 0]
        for i in ids:
            neighbors[i].update(ids)
    return [np.array([3*j+d for j in sorted(neighbors[i]) for d in range(3)])
            for i in range(len(mesh.free)) for _ in range(3)]


def coloring(rows):
    """Two columns may share a color only if their row supports are disjoint."""
    used = [set() for _ in rows]
    colors = []
    for j in sorted(range(len(rows)), key=lambda j: -len(rows[j])):
        forbidden = set().union(*(used[i] for i in rows[j]))
        color = next(c for c in range(len(colors)+1) if c not in forbidden)
        if color == len(colors):
            colors.append([])
        colors[color].append(j)
        for i in rows[j]:
            used[i].add(color)
    return [np.asarray(c) for c in colors]


def displacement(mesh, v):
    d = np.zeros((len(mesh.X), 3))
    d[mesh.free] = np.asarray(v).reshape(-1, 3)
    return d


def gradient(sheet, P, lam):
    return sheet.evaluate(P, lam)[2][sheet.mesh.free].ravel()


def hessian(sheet, P, lam, h, layout=None):
    rows, colors = layout or ((r := supports(sheet.mesh)), coloring(r))
    H = np.zeros((3*len(sheet.mesh.free),)*2)
    for group in colors:
        v = np.zeros(len(H))
        v[group] = 1
        d = displacement(sheet.mesh, v)
        dg = (gradient(sheet, P+h*d, lam)-gradient(sheet, P-h*d, lam))/(2*h)
        for j in group:
            H[rows[j], j] = dg[rows[j]]
    return H


def assemble(sheet, P, lam, steps=(2e-5, 1e-5, 5e-6)):
    rows = supports(sheet.mesh)
    layout = rows, coloring(rows)
    raw = [hessian(sheet, P, lam, h, layout) for h in steps]
    # Fourth-order Richardson; ratio explicitly fixed at two.
    if not np.allclose(np.array(steps[:-1])/steps[1:], 2):
        raise ValueError("steps must halve")
    extrapolated = [(4*b-a)/3 for a, b in zip(raw, raw[1:])]
    A, B = [(H+H.T)/2 for H in extrapolated[-2:]]
    err = float(np.linalg.norm(B-A, ord=np.inf))
    asym = float(np.linalg.norm(extrapolated[-1]-extrapolated[-1].T, ord=np.inf))
    roundoff = float(100*np.finfo(float).eps*np.linalg.norm(B, ord=np.inf))
    # Empirical resolution envelope, NOT a rigorous interval enclosure.
    envelope = 10*(err+asym+roundoff)
    return B, dict(steps=list(steps), colors=len(layout[1]),
                   richardson_difference_inf=err, antisymmetry_inf=asym,
                   eigensolver_roundoff_scale=roundoff, numerical_envelope=envelope)


def lowest(H, count=12, driver="evr"):
    w, V = eigh(H, subset_by_index=(0, min(count, len(H))-1), driver=driver)
    return w, V, np.linalg.norm(H@V-V*w, axis=0)


def energy(sheet, P, lam):
    a, b, _ = sheet.evaluate(P, lam)
    return a+b


def curvature_checks(sheet, P, lam, H, vectors,
                     steps=(.03, .01, .003, .001, .0003, .0001)):
    """No coloring: full gradient HVP + direct energy central differences."""
    E = energy(sheet, P, lam)
    g = gradient(sheet, P, lam)
    result = []
    for v in vectors.T:
        d = displacement(sheet.mesh, v)
        rows = []
        for h in steps:
            plus, minus = P+h*d, P-h*d
            Ep, Em = energy(sheet, plus, lam), energy(sheet, minus, lam)
            hv = (gradient(sheet, plus, lam)-gradient(sheet, minus, lam))/(2*h)
            rows.append(dict(h=h, plus_delta=Ep-E, minus_delta=Em-E,
                             energy_curvature=(Ep-E+Em-E)/h**2,
                             gradient_curvature=float(v@hv),
                             hvp_error_l2=float(np.linalg.norm(hv-H@v)),
                             energy_roundoff_scale=32*np.finfo(float).eps*max(E, Ep, Em)/h**2))
        result.append(dict(rayleigh=float(v@H@v), directional_gradient=float(g@v), steps=rows))
    return result


def phase_tangent(mesh, P):
    """Infinitesimal rotate-back of Fourier material-angle shift on each ring.

    This is an approximate continuum symmetry, not an exact mesh symmetry.
    """
    n = len(mesh.boundaries["inner"])
    rings = P.reshape(-1, n, 3)
    freq = np.fft.fftfreq(n, d=1/n)
    deriv = np.fft.ifft(1j*freq[None, :, None]*np.fft.fft(rings, axis=1), axis=1).real
    rot = np.stack((-rings[..., 1], rings[..., 0], np.zeros(rings.shape[:2])), axis=-1)
    d = (deriv-rot).reshape(-1, 3)
    d[mesh.fixed] = 0
    v = d[mesh.free].ravel()
    return v/np.linalg.norm(v)


def newton_polish(sheet, P, lam, tolerance=2e-12, maxiter=12, soft_cutoff=1e-9):
    """Stationarity correction (may preserve saddle); no minimum claim.

    Full signed sparse Newton solve, trust cap and force-norm line search.
    A near-null direction may be held during a correction ONLY when its
    directional force is already below tolerance/10. All xyz forces are still
    checked; the final Hessian is always unprojected. Failure is explicit.
    """
    from scipy.sparse.linalg import spsolve
    P = P.copy()
    trace = []
    for iteration in range(maxiter):
        g = gradient(sheet, P, lam)
        trace.append(dict(iteration=iteration, gradient_inf=float(abs(g).max()),
                          energy=energy(sheet, P, lam)))
        if abs(g).max() <= tolerance:
            return P, dict(status="force_target", trace=trace)
        H = analytic_hessian(sheet, P, lam)
        w, V, _ = lowest(H, count=1)
        v = V[:, 0]
        soft_force = float(v@g)
        deflated = bool(abs(w[0]) < soft_cutoff and abs(soft_force) < tolerance/10)
        trace[-1].update(soft_eigenvalue=float(w[0]), soft_force=soft_force,
                         deflated_correction=deflated)
        if deflated:
            # Bordered Newton system, v.T dx=0. This is a solver gauge,
            # never an omitted DOF in the diagnostic or final force check.
            col = csr_matrix(v[:, None])
            system = bmat([[csr_matrix(H), col], [col.T, csr_matrix((1, 1))]], format='csr')
            dx = spsolve(system, np.r_[-g, 0.])[:-1]
        else:
            dx = spsolve(csr_matrix(H), -g)
        if not np.isfinite(dx).all():
            return P, dict(status="singular", trace=trace)
        alpha = min(1., .03/max(np.linalg.norm(dx), 1e-300))
        accepted = False
        for _ in range(20):
            Q = P+alpha*displacement(sheet.mesh, dx)
            if np.linalg.norm(gradient(sheet, Q, lam)) < np.linalg.norm(g):
                P = Q
                accepted = True
                break
            alpha /= 2
        trace[-1].update(step_l2=float(alpha*np.linalg.norm(dx)), accepted=accepted)
        if not accepted:
            return P, dict(status="line_search_failed", trace=trace)
    return P, dict(status="iteration_limit", trace=trace)


def analytic_hessian(sheet, P, lam):
    """Local exact derivatives of Sheet's stretching and unit-normal terms.

    The shared Sheet evaluates every energy/gradient. This routine only
    differentiates them; tests check the independent shared planar Hessian and
    uncolored shared-gradient differences, including all xyz cross blocks.
    """
    mesh, F = sheet.mesh, sheet.mesh.F
    # Local DOFs [vertex0.xyz, vertex1.xyz, vertex2.xyz].
    S = np.array([[-1., 1., 0.], [-1., 0., 1.]])
    de = np.einsum('ev,dc->vdec', S, np.eye(3)).reshape(9, 2, 3)
    e = P[F[:, 1:]]-P[F[:, :1]]
    T = sheet.Q/lam[:, None, None]
    J = T@e
    dJ = np.einsum('fij,ajc->faic', T, de)
    C = J@J.transpose(0, 2, 1)-np.eye(2)
    dC = np.einsum('faic,fjc->faij', dJ, J)+np.einsum('fic,fajc->faij', J, dJ)
    dG = (sheet.A*lam**2)[:, None, None, None]/2 * np.einsum(
        'fji,fajc->faic', T,
        np.einsum('faij,fjc->faic', dC, J)+np.einsum('fij,fajc->faic', C, dJ))
    # dE/dx_b = G : de_b, so H_ab = dG_a : de_b.
    local = np.einsum('faic,bic->fab', dG, de)
    u, v = e[:, 0], e[:, 1]
    N = np.cross(u, v)
    size = np.linalg.norm(N, axis=1)
    if size.min() < sheet.area_floor:
        raise ValueError('degenerate face')
    n = N/size[:, None]
    du, dv = de[:, 0], de[:, 1]
    dN = np.cross(du[None], v[:, None])+np.cross(u[:, None], dv[None])
    ddN = np.cross(du[:, None], dv[None])+np.cross(du[None], dv[:, None])
    a = np.einsum('fc,fac->fa', n, dN)
    dn = (dN-n[:, None]*a[:, :, None])/size[:, None, None]
    ddn = (ddN[None]-n[:, None, None]*np.einsum('fc,abc->fab', n, ddN)[..., None])/size[:, None, None, None]
    ddn -= (dN[:, :, None]*a[:, None, :, None]+dN[:, None]*a[:, :, None, None]
            + n[:, None, None]*np.einsum('fac,fbc->fab', dN, dN)[..., None]
            - 3*n[:, None, None]*a[:, :, None, None]*a[:, None, :, None])/size[:, None, None, None]**2
    B = np.zeros_like(n)
    diff = n[sheet.L]-n[sheet.R]
    np.add.at(B, sheet.L, sheet.beta*diff)
    np.add.at(B, sheet.R, -sheet.beta*diff)
    local += np.einsum('fc,fabc->fab', B, ddn)
    # Dense return, local scatter only. 2160^2 float64 ~37 MB.
    H = np.zeros((3*len(P),)*2)
    ids = (3*F[:, :, None]+np.arange(3)).reshape(-1, 9)
    for dofs, block in zip(ids, local):
        H[np.ix_(dofs, dofs)] += block
    for l, r in mesh.pairs:
        vertices = np.union1d(F[l], F[r])
        D = np.zeros((3*len(vertices), 3))
        for face, sign in ((l, 1), (r, -1)):
            indices = (3*np.searchsorted(vertices, F[face])[:, None]+np.arange(3)).ravel()
            D[indices] += sign*dn[face]
        dofs = (3*vertices[:, None]+np.arange(3)).ravel()
        H[np.ix_(dofs, dofs)] += sheet.beta*D@D.T
    free = (3*mesh.free[:, None]+np.arange(3)).ravel()
    return H[np.ix_(free, free)]
