"""One cross-label/source mapping used before solving and when reading archives."""
import json
from pathlib import Path
import numpy as np
from .frozen import same_bits
from experiments.attachment.model import cases as old_cases
from experiments.attachment.run import certificate
from .model import roster, inputs, sheet_for
from .frozen import historical
from .integrity import digest


def cross_identity(name):
    target, sep, label = name.partition('-cross-')
    if not sep or label not in ['old-alt', 'old-back', 'new-alt', 'new-back']:
        raise ValueError('cross label/mode')
    kind, diagonal = label.split('-')
    base = target.removesuffix('-legacy')
    if base not in [f+'-G10-'+d for f in ['F05', 'F10'] for d in ['alt', 'back']]:
        raise ValueError('cross target identity')
    case = base[:7]; source_name = case+'-'+diagonal
    expected = old_cases('primary')[case] if kind == 'old' else roster()[source_name]
    if kind == 'old':
        from dataclasses import replace
        expected = replace(expected, diagonal='alternating' if diagonal == 'alt' else 'backward')
    old_path = f'experiments/attachment/data/{"v1" if diagonal == "alt" else "diagonal-v1"}/{case}{"" if diagonal == "alt" else "-diagonal"}'
    return kind, source_name, expected, old_path


def validate_cross(name, source, directory, a, m):
    kind, source_name, c, old_path = cross_identity(name)
    def need(ok, label):
        if not ok:
            raise ValueError('cross source '+label)
    need(source['mode'] == 'cross', 'mode')
    if kind == 'old':
        need(source['scope'] == 'repository' and source['path'] == old_path, 'old identity')
        # A freshly recomputed source_ref is not authority to replace a frozen
        # legacy solution, even when the replacement is another equilibrium.
        pins = historical()
        for filename in ('history.json', 'history.npz', 'inputs.npz'):
            need(digest(Path(directory)/filename) == pins[old_path+'/'+filename], 'historical bytes '+filename)
    else:
        need(Path(directory).name in [source_name, source_name+'-restart'], 'new identity')
    need(m['config'] == json.loads(json.dumps(c.dictionary())), 'configuration')
    j = source['frame']; need(type(j) is int and j == len(m['frames'])-1, 'terminal frame')
    r = m['frames'][j]
    need(r['area_excess'] == .4 and r['display_valid'] and r['solver']['force_converged'], 'qualified target frame')
    mesh, fields = inputs(c)
    for key, value in [('X',mesh.X), ('F',mesh.F), ('fixed',mesh.fixed), ('fixed_positions',mesh.fixed_positions)]:
        need(same_bits(a[key], value), key)
    need(same_bits(a['face_lambda'][j], fields['face_lambda_schedule'][-1]), 'target lambda')
    if kind == 'old':
        from folds.energy import Sheet
        sheet = Sheet(mesh, c.beta)
    else:
        sheet = sheet_for(c, mesh)
    force = float(abs(sheet.evaluate(a['P'][j], a['face_lambda'][j])[2][mesh.free]).max())
    need(force <= 1e-7 and certificate(mesh,a['P'][j])['status'] == 'certified_no_intersection', 'independent qualification')
