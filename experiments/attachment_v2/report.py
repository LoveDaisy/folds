"""Every requested load, including failures and missing target frames."""
import argparse
import json
from pathlib import Path
from dataclasses import replace
import numpy as np
from folds.history import load
from .model import Config, inputs, sheet_for
from .run import write, REPO, digest
from .verify import shallow_policy


def summarize(root):
    root = Path(root); plan = json.loads((root/'study.json').read_text()); rows = []; failures = []
    for spec in plan['runs']:
        name = spec['name']; c = Config(**spec['config']); a, meta = load(root/name)
        mesh, _ = inputs(c); sheet = sheet_for(c, mesh)
        loads = [c.area_excess[-1]] if meta['extra']['source'].get('mode') == 'cross' else c.area_excess
        for q in loads:
            found = [(j, r) for j, r in enumerate(meta['frames']) if r['area_excess'] == q]
            row = dict(name=name, q=q, algorithm=spec.get('algorithm', 'scipy-lbfgsb'),
                       bending=c.bending, source=meta['extra']['source'],
                       path=name)  # always relative to the explicitly supplied study root
            if found:
                j, r = found[0]
                ies, ieb, ig = sheet.evaluate(a['initial'][j], a['face_lambda'][j])
                row.update(initial_energy=float(ies+ieb), initial_force_inf=float(abs(ig[mesh.free]).max()),
                           delta_energy=float(r['solver']['energy_stretch']+r['solver']['energy_bend']-ies-ieb))
                row.update(frame=j, display_valid=r['display_valid'], **r['ear_observation'],
                           **shallow_policy(mesh, a['P'][j], r), solver=r['solver'],
                           invalid_reasons=r['invalid_reasons'], geometry=r['ear_geometry'])
                if not r['display_valid']:
                    failures.append(dict(name=name, q=q, frame=j, reasons=r['invalid_reasons']))
            else:
                row.update(frame=None, display_valid=False, shallow_candidate=False, invalid_reasons=['no_frame_at_this_load'])
            rows.append(row)
    return dict(rows=rows, failures=failures, target_q=.4,
                target_rows=[r for r in rows if r['q'] == .4],
                stability='not_assessed', path_contact='not_checked')


def operator_readings():
    """Change energy and connectivity on IDENTICAL archived coordinates, without solving."""
    rows = []
    for f, attachment in [('F05', .25), ('F10', .5)]:
        for g, partition in [('G05', .25), ('G10', .5)]:
            for source_diag, directory, suffix in [('alternating', 'v1', ''), ('backward', 'diagonal-v1', '-diagonal')]:
                name = f+'-'+g+suffix
                path = REPO/'experiments/attachment/data'/directory/name
                a, meta = load(path); j = len(meta['frames'])-1
                if meta['frames'][j]['area_excess'] != .4:
                    path = REPO/'experiments/attachment/data/restarts-v1'/name
                    a, meta = load(path); j = len(meta['frames'])-1
                P = a['P'][j]
                for target_diag in ['alternating', 'backward']:
                    from .model import calibration
                    c = Config(attachment=attachment, growth_attachment=partition, diagonal=target_diag,
                               kappa=calibration()['kappa'])
                    mesh, fields = inputs(c)
                    if not np.array_equal(a['X'], mesh.X):
                        raise ValueError('operator comparison material mismatch')
                    lam = fields['face_lambda_schedule'][-1]
                    for energy in ['legacy-unweighted-beta', 'quadratic-patch-natural-v2']:
                        sheet = sheet_for(replace(c, bending=energy), mesh)
                        es, eb, grad = sheet.evaluate(P, lam)
                        rows.append(dict(case=f+'-'+g, source_diagonal=source_diag,
                                         source=str(path.relative_to(REPO)), frame=j,
                                         sha256={v:digest(path/v) for v in ['history.npz', 'history.json']},
                                         target_diagonal=target_diag, energy=energy,
                                         stretch=es, bend=eb, total=es+eb,
                                         free_gradient_inf=float(abs(grad[mesh.free]).max())))
    return rows


def main():
    p = argparse.ArgumentParser(__doc__); p.add_argument('root', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(); write(args.out, summarize(args.root))

if __name__ == '__main__':
    main()
