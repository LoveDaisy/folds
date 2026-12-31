from dataclasses import dataclass, asdict
import numpy as np
from scipy.optimize import minimize
from .energy import DegenerateFace


@dataclass(frozen=True)
class SolverOptions:
    ftol: float = 1e-13
    gtol: float = 1e-7
    maxiter: int = 12000
    maxfun: int = 15000
    maxls: int = 20
    gradient_accept: float = 1e-7

    def scipy(self):
        d = asdict(self)
        d.pop("gradient_accept")
        return d


def relax(sheet, initial, lam, options=SolverOptions(), planar=False):
    """Eliminate fixed positions; optionally constrain all heights to zero.

    Reports force independently of SciPy's success flag. Degenerate trial
    geometries abort this solve explicitly; no silent penalty/fallback model.
    """
    mesh = sheet.mesh
    if not len(mesh.free):
        raise ValueError("relaxation requires at least one free vertex")
    P = np.array(initial, dtype=float, copy=True)
    P[mesh.fixed] = mesh.fixed_positions
    dims = 2 if planar else 3
    if planar:
        if np.any(mesh.fixed_positions[:, 2] != 0):
            raise ValueError("planar relaxation requires fixed z=0")
        P[:, 2] = 0
    x0 = P[mesh.free, :dims].ravel().copy()
    last = P.copy()
    trace = []

    def unpack(x):
        q = P.copy()
        q[mesh.free, :dims] = x.reshape(-1, dims)
        return q

    def fun(x):
        nonlocal last
        q = unpack(x)
        es, eb, grad = sheet.evaluate(q, lam)
        last = q
        return es+eb, grad[mesh.free, :dims].ravel()

    def callback(x):
        es, eb, grad = sheet.evaluate(unpack(x), lam)
        trace.append([es, eb, float(np.max(np.abs(grad[mesh.free, :dims])))])

    try:
        res = minimize(fun, x0, jac=True, method="L-BFGS-B", options=options.scipy(), callback=callback)
        final = unpack(res.x)
        stop = {"success": bool(res.success), "status": int(res.status), "message": str(res.message),
                "iterations": int(res.nit), "evaluations": int(res.nfev)}
    except DegenerateFace as exc:
        final = last
        stop = {"success": False, "status": -2, "message": str(exc),
                "iterations": len(trace), "evaluations": None}
    es, eb, grad = sheet.evaluate(final, lam)
    force = float(np.max(np.abs(grad[mesh.free]))) if len(mesh.free) else 0.
    stop.update(energy_stretch=es, energy_bend=eb, free_gradient_inf=force,
                force_converged=force <= options.gradient_accept,
                equilibrium_claim="first_order_only" if force <= options.gradient_accept else "unverified",
                planar_constraint=planar, options=asdict(options))
    return final, grad, stop, np.asarray(trace).reshape(-1, 3)
