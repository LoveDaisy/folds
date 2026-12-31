"""Only study inputs; mechanics and measurements remain authoritative imports."""
from dataclasses import dataclass, replace
import numpy as np
from folds.energy import Sheet
from folds.ruffle_patch_v2 import PatchSheet, MODEL
from experiments.attachment.model import Config as OldConfig, inputs as old_inputs, measure
from experiments.ear.run import OPTIONS
from . import frozen


@dataclass(frozen=True)
class Config(OldConfig):
    schema: str = 'folds.attachment-v2.config/1'
    bending: str = MODEL
    kappa: float = 0.0  # populated from the independent cylinder calibration


def inputs(c):
    mesh, fields = old_inputs(c)
    if c.n == 80 and c.m == 16:
        coarse, cf = old_inputs(replace(c, n=40, m=8))
        lookup = {tuple(np.round(x, 12)): i for i, x in enumerate(coarse.X)}
        for i, x in enumerate(mesh.X):
            j = lookup.get(tuple(np.round(x, 12)))
            if j is not None:
                fields['noise_full_z'][i] = cf['noise_full_z'][j]
        fields['noise_applied_z'] = fields['noise_full_z'].copy()
        fields['noise_applied_z'][mesh.fixed] = 0
    name = frozen.registered(c)
    if name is not None:
        exact, saved = frozen.exact_inputs(name)
        frozen.check_reconstruction(c, exact, saved, mesh, fields)
        return exact, saved
    return mesh, fields


def sheet_for(c, mesh):
    if c.bending == MODEL:
        return PatchSheet(mesh, c.kappa)
    if c.bending == 'legacy-unweighted-beta':
        return Sheet(mesh, c.beta)
    raise ValueError('unknown bending definition')


def calibration():
    """One fixed anchor, never fitted to an optimized shape or desired sign."""
    old = OldConfig()
    mesh, _ = inputs(old)
    P = mesh.flat(); P[:, 2] = .05*mesh.X[:, 0]**2
    lam = np.ones(len(mesh.F))
    legacy = Sheet(mesh, old.beta).evaluate(P, lam)[1]
    patch = PatchSheet(mesh, 1.)
    unit = patch.evaluate(P, lam)[1]
    exact = .5*np.sum(patch.vertex_area*.1**2/(1+(.1*mesh.X[:, 0])**2))
    rebuilt = {'anchor': 'P=(x,y,0.05*x^2), alternating 40x8, lambda=1, beta=0.0002',
            'legacy_energy': legacy, 'unit_patch_energy': unit,
            'independent_quadratic_formula': float(exact), 'kappa': legacy/unit,
            'rule': 'kappa=legacy_energy/unit_patch_energy; same scalar for every run'}
    saved = frozen.study()['calibration']
    for key in ('legacy_energy', 'unit_patch_energy', 'independent_quadratic_formula', 'kappa'):
        frozen.need(np.isclose(saved[key], rebuilt[key], atol=1e-18, rtol=2e-12), 'calibration '+key)
    frozen.need(saved['anchor'] == rebuilt['anchor'] and saved['rule'] == rebuilt['rule'], 'calibration definition')
    # Independent scalar triangle normals for the old unweighted hinge anchor.
    P = mesh.flat(); P[:, 2] = .05*mesh.X[:, 0]**2
    normals = []
    for a, b, d in mesh.F:
        u, v = P[b]-P[a], P[d]-P[a]
        normal = np.array([u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]])
        normals.append(normal/np.sqrt(sum(normal*normal)))
    scalar = .5*old.beta*sum(sum((normals[a]-normals[b])**2) for a, b in mesh.pairs)
    frozen.need(np.isclose(saved['legacy_energy'], scalar, atol=1e-18, rtol=2e-12), 'independent legacy anchor')
    frozen.need(np.isclose(saved['unit_patch_energy'], exact, atol=1e-18, rtol=2e-12), 'independent quadratic anchor')
    frozen.need(saved['kappa'] == saved['legacy_energy']/saved['unit_patch_energy'], 'exact calibration ratio')
    return saved


def roster():
    k = calibration()['kappa']; result = {}
    for diag, suffix in [('alternating', 'alt'), ('backward', 'back')]:
        for f, a in [('F05', .25), ('F10', .5)]:
            for g, b in [('G05', .25), ('G10', .5)]:
                result[f'{f}-{g}-{suffix}'] = Config(attachment=a, growth_attachment=b, diagonal=diag, kappa=k)
    # Both G10 attachment widths and both connectivities receive each control.
    for name, c in list(result.items()):
        if 'G10' not in name:
            continue
        result[name+'-halfstep'] = replace(c, area_excess=(0., .025, .05, .075, .10, .15, .20, .25, .30, .35, .40))
        result[name+'-seed43'] = replace(c, seed=43)
        result[name+'-refined'] = replace(c, n=80, m=16)
    for suffix in ['alt', 'back']:
        for f in ['F05', 'F10']:
            c = result[f+'-G10-'+suffix]
            result[f+'-G10-'+suffix+'-legacy'] = replace(c, bending='legacy-unweighted-beta')
    return result
