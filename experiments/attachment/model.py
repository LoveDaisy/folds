"""Two independent interventions; all energy/geometry/measurements stay shared."""
from dataclasses import dataclass, replace
import numpy as np
from experiments.ear.model import Config as EarConfig
from experiments.ear.model import make_mesh, boundary_edges, fields, growth, observations


@dataclass(frozen=True)
class Config(EarConfig):
    schema: str = 'folds.attachment.config/1'
    growth_attachment: float = .25
    noise_policy: str = 'all_material_vertices_then_mask/1'


def cases(matrix='all'):
    base = {}
    for f, attachment in [('F05', .25), ('F10', .5)]:
        for g, partition in [('G05', .25), ('G10', .5)]:
            base[f+'-'+g] = Config(attachment=attachment, growth_attachment=partition)
    controls = {name+suffix: replace(c, **changes) for name,c in base.items()
                for suffix,changes in [('-mirror', {'mirror': -1}), ('-seed43', {'seed':43})]}
    diagonal = {name+'-diagonal': replace(c, diagonal='backward') for name,c in base.items()}
    return {'primary':base, 'controls':controls, 'diagonal':diagonal,
            'all':{**base, **controls, **diagonal}}[matrix]


def inputs(c):
    if c.attachment not in (.25,.5) or c.growth_attachment not in (.25,.5):
        raise ValueError('factor widths must be .5 or 1')
    if c.noise_policy != 'all_material_vertices_then_mask/1':
        raise ValueError('unknown perturbation policy')
    mesh = make_mesh(c)
    partition = make_mesh(replace(c, attachment=c.growth_attachment))
    area, distance = fields(partition)
    noise = c.mirror*np.random.default_rng(c.seed).normal(0,c.noise_sigma,len(mesh.X))
    applied = noise.copy(); applied[mesh.fixed] = 0
    free, fixed = boundary_edges(mesh)
    growth_edges, excluded = boundary_edges(partition)
    lam, amplitude = zip(*(growth(partition,c.width,q) for q in c.area_excess))
    return mesh, {'face_area0':area, 'face_distance':distance,
                  'growth_profile':np.exp(-distance/c.width),
                  'fixed_mask':np.isin(np.arange(len(mesh.X)),mesh.fixed),
                  'growth_reference_fixed_mask':np.isin(np.arange(len(mesh.X)),partition.fixed),
                  'free_edges':free, 'fixed_edges':fixed,
                  'growth_reference_edges':growth_edges, 'growth_excluded_edges':excluded,
                  'noise_full_z':noise, 'noise_applied_z':applied,
                  'face_lambda_schedule':np.asarray(lam), 'growth_amplitudes':np.asarray(amplitude),
                  'target_area_schedule':np.asarray(lam)**2@area}


def measure(c, mesh, P):
    result = observations(mesh,P)
    # Same material band in every factorial cell: d from the narrow reference.
    common = observations(make_mesh(replace(c,attachment=.25)),P)
    result['common_band_dihedral_rms_deg'] = common['rim_dihedral_rms_deg']
    result['common_interior_dihedral_rms_deg'] = common['interior_dihedral_rms_deg']
    return result
