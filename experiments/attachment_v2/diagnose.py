"""Non-solving probes and authentic legacy source identities; no shape oracle."""
from pathlib import Path
import numpy as np
from folds.history import load
from folds.energy import Sheet
from folds.ruffle_patch_v2 import PatchSheet
from experiments.attachment.model import cases as old_cases
from experiments.attachment.summarize import summarize as old_summary
from .model import Config, inputs, calibration
from .run import REPO, digest, write


def probes():
    kappa = calibration()['kappa']; rows = []
    for n, m in [(40, 8), (80, 16)]:
        for diag in ['alternating', 'backward']:
            c = Config(n=n, m=m, diagonal=diag, kappa=kappa)
            mesh, fi = inputs(c)
            old = Sheet(mesh, c.beta); new = PatchSheet(mesh, kappa)
            x, y = mesh.X.T
            for name, a, b, d in [('cylinder-x', .1, 0, 0), ('cylinder-y', 0, 0, .1),
                                  ('bowl', .1, 0, .1), ('saddle', .1, 0, -.1),
                                  ('twist', 0, .1, 0)]:
                P = mesh.flat(); P[:, 2] = a*x*x/2+b*x*y+d*y*y/2
                # Quadratic graph: projected Hessian magnitude has exact normal factor.
                density = (a*a+2*b*b+d*d)/(1+(a*x+b*y)**2+(b*x+d*y)**2)
                for label, lam in [('unit', np.ones(len(mesh.F))),
                                   ('uniform-area-1.4', np.full(len(mesh.F), np.sqrt(1.4))),
                                   ('G05-q.4', fi['face_lambda_schedule'][-1])]:
                    eo, en = old.evaluate(P, lam)[1], new.evaluate(P, lam)[1]
                    known = .5*kappa*np.dot(new.natural_weight(lam), density)
                    rows.append(dict(n=n, m=m, diagonal=diag, probe=name, target=label,
                                     legacy_bending=eo, patch_bending=en,
                                     quadratic_formula=float(known),
                                     ratio_patch_over_legacy=en/eo,
                                     matching_kappa=kappa*eo/en))
    return dict(anchor=calibration(), probes=rows,
                interpretation='one energy anchor only; directional, target and refinement ratios are measured, not a universal beta conversion')


def legacy_sources():
    root = REPO/'experiments/attachment/data'
    summary = old_summary(root)
    sources = []
    for spec in __import__('json').loads((root/'study.json').read_text())['matrices']:
        for folder in sorted((root/spec['directory']).iterdir()):
            if not folder.is_dir():
                continue
            a, meta = load(folder)
            sources.append(dict(path=str(folder.relative_to(REPO)),
                                sha256={f: digest(folder/f) for f in ['history.npz', 'history.json', 'inputs.npz']},
                                config=meta['config'], source=meta['extra']['provenance'],
                                frame_count=len(meta['frames']),
                                failed=[i for i, r in enumerate(meta['frames']) if not r['display_valid']]))
    matched = []
    for suffix, diag in [('', 'alternating'), ('-diagonal', 'backward')]:
        for name, old in old_cases('primary').items():
            c = Config(attachment=old.attachment, growth_attachment=old.growth_attachment, diagonal=diag,
                       kappa=calibration()['kappa'])
            mesh, fi = inputs(c)
            path = root/('diagonal-v1' if suffix else 'v1')/(name+suffix)
            a, meta = load(path)
            with np.load(path/'inputs.npz', allow_pickle=False) as archive:
                errors = {key: float(np.max(np.abs(fi[key].astype(float)-archive[key].astype(float))))
                          for key in fi}
            matched.append(dict(case=name+suffix, material_equal=bool(np.array_equal(mesh.X, a['X'])),
                                triangles_equal=bool(np.array_equal(mesh.F, a['F'])),
                                fixed_equal=bool(np.array_equal(mesh.fixed, a['fixed'])), input_max_errors=errors,
                                solver_options=meta['extra']['solver_options']))
    return dict(sources=sources, matched_inputs=matched,
                all_legacy_rows=summary['rows'], failures=summary['failed_or_uncertified_frames'],
                factorial=summary['factorial'],
                warning='ear data have a different noise mapping; this study compares attachment archives only')


def main():
    import argparse
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(); args.out.mkdir(parents=True, exist_ok=False)
    write(args.out/'calibration.json', probes())
    write(args.out/'legacy.json', legacy_sources())
    from .report import operator_readings
    write(args.out/'operator.json', operator_readings())

if __name__ == '__main__':
    main()
