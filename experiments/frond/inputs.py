"""Authenticate archived physical inputs; retain exact local reconstruction.

Historical permission is tied to the exact v1 seal and exact config bytes, not
an id, directory name, source-set resemblance, or a floating point tolerance.
"""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import numpy as np
from folds.mesh import Mesh
from .study import mesh_for, fields

V1 = Path(__file__).resolve().parent / 'data/v1'
LEGACY_MANIFEST_SHA256 = '004efd6db6458b5d92122617588c844d49c9591b8cf709020497f50725814d73'


def require(value, message):
    if not value:
        raise ValueError(message)


def json_types(actual, expected, name):
    """Check JSON leaves before NumPy can coerce mixed bool/numeric lists."""
    if type(expected) is dict:
        require(type(actual) is dict and set(actual)==set(expected),name+' types')
        for key in expected:json_types(actual[key],expected[key],name)
    elif type(expected) is list:
        require(type(actual) is list and len(actual)==len(expected),name+' types')
        for a,b in zip(actual,expected):json_types(a,b,name)
    elif type(expected) is float:
        require(type(actual) in (int,float),name+' types')
    else:require(type(actual) is type(expected),name+' types')


def numeric_leaves(value, name):
    """Reject bool before mixed Python sequences can become numeric arrays."""
    if isinstance(value,np.ndarray):
        require(value.dtype.kind in 'iuf',name+' types')
    elif isinstance(value,(list,tuple)):
        for item in value:numeric_leaves(item,name)
    else:
        require(isinstance(value,(int,float,np.integer,np.floating))
                and not isinstance(value,(bool,np.bool_)),name+' types')


def certificate_types(record, name):
    """Independent leaf contract for injective_xy_projection_v2 records."""
    schema=dict(status='',reason='',method='',dtype='',scope='',face_pair=[0,0],
                relative_tolerance=0.,projection_scale=0.,
                min_normalized_projected_double_area=0.,non_edge_pairs_checked=0)
    require(type(record) is dict and 'status' in record and set(record)<=set(schema),name+' types')
    for key,value in record.items():json_types(value,schema[key],name)


def frame_types(record):
    """Metadata leaf types are defined here, never inferred from the archive."""
    for key in ('q','g_broad','g_edge','reference_area','target_area'):
        json_types(record[key],0.,'loading '+key)
    for key in ('energy_stretch','energy_bend','free_gradient_inf'):
        json_types(record['solver'][key],0.,'stop '+key)
    json_types(record['candidate'],True,'candidate')
    certificate_types(record['geometry'],'geometry')


def same_bytes(actual, expected, name):
    """Raw NumPy inputs: shape, dtype and every bit, including signed zero."""
    require(actual.shape == expected.shape and actual.dtype == expected.dtype
            and actual.tobytes() == expected.tobytes(), name)


def derived_close(actual, expected, name, scale_floor=1.):
    """64 binary64 eps at unit scale, absolute only; never for decisions/inputs."""
    numeric_leaves(actual,name);numeric_leaves(expected,name)
    a, b = np.asarray(actual), np.asarray(expected)
    require(a.shape == b.shape and np.isfinite(a).all() and np.isfinite(b).all()
            and np.all(np.abs(a-b) <= 64*np.finfo(float).eps * np.maximum(scale_floor, np.abs(b))), name)


def historical_inputs(config_bytes):
    raw = (V1 / 'manifest.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == LEGACY_MANIFEST_SHA256, 'historical manifest identity')
    files = json.loads(raw)['files']
    digest = hashlib.sha256(config_bytes).hexdigest()
    matches = [name[:-len('/config.json')] for name, value in files.items()
               if name.endswith('/config.json') and value == digest]
    if not matches:
        return None
    require(len(matches) == 1, 'ambiguous historical config')
    name = matches[0] + '/history.npz'
    raw = (V1 / name).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == files[name], 'historical input archive changed')
    with np.load(BytesIO(raw), allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def verified_inputs(config_bytes, arrays, strict_rebuild=False):
    """Use byte-authenticated v1 material, otherwise require exact rebuilding.

    Even authenticated inputs are independently reconstructed as a diagnostic;
    only derived floating point reconstruction has a small roundoff allowance.
    No allowance applies to the caller's arrays against the historical bytes.
    """
    c = json.loads(config_bytes)
    rebuilt = mesh_for(**c['mesh'])
    expected = dict(X=rebuilt.X, F=rebuilt.F, fixed=rebuilt.fixed,
                    fixed_positions=rebuilt.fixed_positions,
                    material_angles=rebuilt.material_angles,
                    **{'boundary_'+k: v for k, v in rebuilt.boundaries.items()})
    reference = historical_inputs(config_bytes)
    for key, value in expected.items():
        if reference is not None:
            same_bytes(arrays[key], reference[key], 'input '+key)
            if value.dtype.kind == 'f' and not strict_rebuild:
                derived_close(reference[key], value, 'rebuilt '+key)
            else:
                same_bytes(reference[key], value, 'input '+key)
        else:
            same_bytes(arrays[key], value, 'input '+key)
    # Construct operators and geometric measurements on the real material,
    # never on this machine's slightly different trigonometric reconstruction.
    mesh = Mesh(arrays['X'], arrays['F'], arrays['fixed'], arrays['fixed_positions'],
                {k: arrays['boundary_'+k] for k in rebuilt.boundaries}, arrays['material_angles'])
    kap = c['kappa'] * fields(mesh, **c['fields'])[2]
    if reference is not None:
        same_bytes(arrays['kappa'], reference['kappa'], 'input kappa')
        same_bytes(arrays['lam'], reference['lam'], 'input lam')
        if strict_rebuild:
            same_bytes(arrays['kappa'], kap, 'input kappa')
        else:
            derived_close(arrays['kappa'], kap, 'rebuilt kappa', scale_floor=0.)
    else:
        same_bytes(arrays['kappa'], kap, 'input kappa')
    return mesh, arrays['kappa'], reference is not None
