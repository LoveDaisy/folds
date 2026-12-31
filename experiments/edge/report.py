"""Lossless browser export and measured comparisons; never invokes a solver."""
from pathlib import Path
import json
import numpy as np
from folds.history import load
from experiments.ring.analysis import Binary, rim_metrics, compare_rims, usable
from .study import sources, write_json, digest, REPO


def assemble(root):
    root = Path(root)
    binary = Binary()
    runs, arrays = [], {}
    for spec, path in sources(root):
        a, meta = load(path)
        mesh = {k: binary.add(a[k], '<u4' if k in ('F', 'fixed', 'boundary_outer') else '<f8')
                for k in ('X', 'F', 'fixed', 'boundary_outer', 'material_angles', 'fixed_positions')}
        frames = []
        for i, frame in enumerate(meta['frames']):
            outer = a['boundary_outer']
            ok = usable(frame)
            obs = rim_metrics(a['P'][i, outer, 2])
            power = np.asarray(obs['power'])
            # No single-mode interpretation when power fraction is small.
            bands = []
            n, m = spec['mesh']['n'], spec['mesh']['m']
            for j in sorted({m//2, 3*m//4, m}):
                bands.append(dict(radial_index=j, material_radius=spec['mesh']['r0']+(1-spec['mesh']['r0'])*j/m,
                                  **rim_metrics(a['P'][i, j*n:(j+1)*n, 2])))
            frames.append(dict(frame=i, load=frame['load'], g=frame['g'],
                               area_excess=frame['area_excess'], target_area=frame['target_area'],
                               max_face_lambda=frame['max_face_lambda'],
                               outer_quarter_added_area_fraction=frame['outer_quarter_added_area_fraction'],
                               **obs, usable_equilibrium=ok,
                               # Only qualified visible observations can be advertised as usable morphology.
                               usable_visible_k=obs['visible_k'] if ok else None,
                               high_band_power_fraction=float(power[6:].sum()/power.sum()) if power.sum() > 1e-30 else None,
                               radial_observations=bands,
                               display_class='failed_or_unverified' if not ok else 'near_flat' if obs['visible_k'] is None else 'resolved_wave',
                               energy_stretch=frame['solver']['energy_stretch'], energy_bend=frame['solver']['energy_bend'],
                               free_gradient_inf=frame['solver']['free_gradient_inf'],
                               scipy_success=frame['solver']['success'], force_converged=frame['solver']['force_converged'],
                               stop_reason=frame['solver']['message'], geometry=frame['geometry'],
                               validity=frame['validity'], failure=frame.get('failure'),
                               perturbation=frame.get('perturbation'), stability='not_assessed'))
        runs.append(dict(id=spec['id'], group=spec['group'], config=meta['config'], mesh=mesh,
                         positions=binary.add(a['P'], '<f8'), frames=frames,
                         archive=f"runs/{spec['id']}",
                         archive_sha256={name:digest(path/name) for name in ('history.json','history.npz','preflight.npz')}))
        arrays[spec['id']] = a
    comparisons = []
    spec = json.loads((root/'spec.json').read_text())
    byid = {r['id']:r for r in runs}
    for pair in spec.get('comparisons', []):
        ra, rb = [byid[pair[k]] for k in ('a','b')]
        rows = []
        match = pair['match']
        for fa in ra['frames']:
            for fb in rb['frames']:
                if abs(fa[match]-fb[match]) > 1e-10:
                    continue
                a, b = arrays[ra['id']], arrays[rb['id']]
                comparison = compare_rims(a['P'][fa['frame'],a['boundary_outer'],2],
                                          b['P'][fb['frame'],b['boundary_outer'],2])
                rows.append(dict(frame_a=fa['frame'],frame_b=fb['frame'], matched_value=fa[match],
                                 usable_pair=fa['usable_equilibrium'] and fb['usable_equilibrium'],
                                 **comparison))
        comparisons.append(dict(**pair,frames=rows))
    return dict(schema='edge.browser/1',binary='geometry.bin', length_unit='initial_outer_radius=1',
                growth_is_time=False, runs=runs, comparisons=comparisons,
                limitations='beta is unweighted and mesh dependent; nonplanar stability not assessed; static zero-thickness certificates only; no contact response'), b''.join(binary.parts)


def statistics(index):
    frames = [f for r in index['runs'] for f in r['frames']]
    return dict(runs=len(index['runs']), frames=len(frames),
                usable=sum(f['usable_equilibrium'] for f in frames),
                visible_usable=sum(f['usable_visible_k'] is not None for f in frames),
                unknown_geometry=sum(f['geometry']['status']!='certified_no_intersection' for f in frames),
                max_free_gradient_inf=max(f['free_gradient_inf'] for f in frames),
                endpoints=[dict(id=r['id'], frames=len(r['frames']), p=r['config']['p'], beta=r['config']['beta'],
                                mesh=r['config']['mesh'],seed=r['config']['seed'],control=r['config']['control'],
                                **r['frames'][-1]) for r in index['runs']])


def build(root):
    root = Path(root)
    index, data = assemble(root)
    write_json(root/'index.json', index)
    (root/'geometry.bin').write_bytes(data)
    write_json(root/'statistics.json', statistics(index))
    names = ['experiments/edge/'+n for n in ('report.py','audit.py','figures.py','browser.mjs','check-browser.mjs','viewer.mjs','index.html','check-ui.mjs')]
    names += ['experiments/ring/analysis.py','experiments/ring/browser.mjs']
    write_json(root/'manifest.json', dict(schema='edge.manifest/1',code_sha256={n:digest(REPO/n) for n in names},
               files={n:digest(root/n) for n in ('spec.json','index.json','geometry.bin','statistics.json')}))
    print(f"built {len(index['runs'])} runs, {sum(len(r['frames']) for r in index['runs'])} actual frames, {len(data)} bytes")
