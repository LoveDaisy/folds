"""Reconstruct inputs, physics, seeds and lowest spectra; retain honest negatives."""
import json
from dataclasses import asdict
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from folds.energy import Sheet
from folds.runs import STRICT, PLANAR
from folds.geometry import projection_certificate
from folds.mesh import ring
from folds.history import load
from folds.verify import verify_history
from folds.stability import height_hessian, energy_curvature, unstable_perturbation
from .study import sources, write_json, digest, REPO
from .report import assemble, statistics


def verify_run(spec, path):
    a, meta = load(path)
    c = meta['config']
    assert c['solver'] == asdict(STRICT) and c['planar_solver'] == asdict(PLANAR)
    assert c['visibility_threshold'] == .001 and c['eigenpairs'] == 16
    assert c['cluster_atol'] == 1e-7 and c['cluster_rtol'] == .05
    for key, val in spec.items():
        assert c[key] == val, f'config mismatch: {key}'
    for name, sha in c['code_sha256'].items():
        assert digest(REPO/name) == sha, f'simulation source changed: {name}'
    mesh = ring(**c['mesh'])
    for key, expected in dict(X=mesh.X,F=mesh.F,fixed=mesh.fixed,fixed_positions=mesh.fixed_positions,
                              material_angles=mesh.material_angles,boundary_inner=mesh.boundaries['inner'],
                              boundary_outer=mesh.boundaries['outer']).items():
        np.testing.assert_array_equal(a[key], expected)
    report = verify_history(path)
    report.pop('path')
    sheet = Sheet(mesh, c['beta'])
    # Independent construction: no calls to growth() or its scalar root solver.
    centroid = (mesh.X[mesh.F[:,0]]+mesh.X[mesh.F[:,1]]+mesh.X[mesh.F[:,2]])/3
    rho = np.clip((np.sqrt(np.sum(centroid**2, axis=1))-c['mesh']['r0'])/(1-c['mesh']['r0']),0,1)
    rng = np.random.default_rng(c['seed'])
    count, max_eig_error, max_fd_error, max_area_error = 0, 0., 0., 0.
    accepted, sizes = [], []
    assert 1 <= len(meta['frames']) <= len(c['loads'])
    if len(meta['frames']) < len(c['loads']):
        last = meta['frames'][-1]
        assert 'failure' in last or not last['solver']['force_converged'], 'truncated successful path'
    with np.load(path/'preflight.npz', allow_pickle=False) as pfdata:
        used = set()
        for i, f in enumerate(meta['frames']):
            assert f['load'] == c['loads'][i]
            assert f['geometry'] == projection_certificate(mesh,a['P'][i])
            assert f['validity']['finite'] == bool(np.isfinite(a['P'][i]).all())
            assert f['validity']['fixed_position_error'] == 0 and f['validity']['contact'] == 'not_modeled'
            expected_options = c['planar_solver'] if f.get('failure') == 'planar_preflight_force' else c['solver']
            assert f['solver']['options'] == expected_options
            trace = a[f'iteration_trace_{i}']
            assert trace.ndim == 2 and trace.shape[1] == 3 and np.isfinite(trace).all()
            if len(trace):
                stop = f['solver']
                np.testing.assert_allclose(trace[-1], [stop['energy_stretch'],stop['energy_bend'],stop['free_gradient_inf']],atol=1e-13)
            expected_lambda = np.exp(f['g']*rho**c['p'])
            np.testing.assert_allclose(a['face_lambda'][i], expected_lambda, rtol=2e-14,atol=1e-15)
            area = float(np.dot(sheet.A, expected_lambda**2))
            excess = area/float(sheet.A.sum())-1
            np.testing.assert_allclose([f['target_area'], f['area_excess'],f['reference_area'],f['max_face_lambda']],
                                       [area,excess,sheet.A.sum(),expected_lambda.max()],atol=2e-13,rtol=2e-13)
            added = sheet.A*(expected_lambda**2-1)
            fraction = float(added[rho>=.75].sum()/added.sum()) if added.sum() else None
            if fraction is None:
                assert f['outer_quarter_added_area_fraction'] is None
            else:
                np.testing.assert_allclose(fraction,f['outer_quarter_added_area_fraction'],atol=2e-13)
            assert abs(f[c['control']]-f['load']) < 2e-13
            max_area_error=max(max_area_error,abs(excess-f['area_excess']))
            prev = a['P'][i-1] if i else mesh.flat()
            if i:
                assert meta['frames'][i-1]['solver']['force_converged'] and 'failure' not in meta['frames'][i-1]
            pf = f.get('preflight')
            assert f['validity']['stability'] == 'not_assessed'
            if pf is None:
                if f.get('failure') == 'planar_preflight_force':
                    np.testing.assert_array_equal(a['initial'][i], prev)
                    continue
                assert np.std(prev[mesh.free,2]) >= .001, 'missing current-load diagnostic'
                np.testing.assert_array_equal(a['initial'][i], prev)
                continue
            prefix = pf['prefix']
            used |= {prefix+k for k in ('P','initial','gradient','trace','values','vectors')}
            planar, values, vectors = [pfdata[prefix+k] for k in ('P','values','vectors')]
            np.testing.assert_array_equal(pfdata[prefix+'initial'],prev)
            np.testing.assert_array_equal(planar[mesh.fixed],mesh.fixed_positions)
            assert np.max(np.abs(planar[:,2]))==0 and np.std(prev[mesh.free,2]) < .001
            es, eb, grad = sheet.evaluate(planar,a['face_lambda'][i])
            ps = pf['solver']
            assert ps['options'] == c['planar_solver'] and ps['force_converged']
            np.testing.assert_allclose([es,eb],[ps['energy_stretch'],ps['energy_bend']],atol=1e-14)
            np.testing.assert_allclose(grad,pfdata[prefix+'gradient'],atol=1e-14)
            force = np.max(np.abs(grad[mesh.free]))
            assert force <= ps['options']['gradient_accept'] and abs(force-ps['free_gradient_inf'])<1e-14
            H = height_hessian(sheet,planar,a['face_lambda'][i])
            lowest = eigh(H.toarray(),eigvals_only=True,subset_by_index=(0,len(values)-1),driver='evx')
            np.testing.assert_allclose(values,lowest,atol=1e-11,rtol=1e-8)
            np.testing.assert_allclose(values,pf['eigenvalues'],atol=1e-14)
            np.testing.assert_allclose(vectors.T@vectors,np.eye(len(values)),atol=1e-10)
            residual = np.linalg.norm(H@vectors-vectors*values,axis=0)
            assert np.max(residual)<1e-10
            np.testing.assert_allclose(residual,pf['residuals'],atol=1e-13)
            fd = energy_curvature(sheet,planar,a['face_lambda'][i],vectors[:,0])
            for row, saved in zip(fd,pf['energy_curvature'],strict=True):
                np.testing.assert_allclose(list(row.values()),list(saved.values()),atol=1e-12,rtol=1e-7)
            assert abs(fd[-1]['curvature']-values[0]) < 1e-7+abs(values[0])*1e-4
            max_fd_error=max(max_fd_error,abs(fd[-1]['curvature']-values[0]))
            sizes.append(len(values))
            initial, perturb = unstable_perturbation(sheet,planar,a['face_lambda'][i],values,vectors,rng,rms=c['perturb_free_rms'])
            np.testing.assert_allclose(initial,a['initial'][i],atol=1e-14,rtol=0)
            assert perturb == f['perturbation']
            if perturb['status']=='energy_descent':
                dz = initial[mesh.free,2]-planar[mesh.free,2]
                assert np.sqrt(np.mean(dz**2))>0
                accepted.append(dict(frame=i,actual_free_height_rms=float(np.sqrt(np.mean(dz**2))),
                                     backtracks=perturb['backtracks'],cluster_size=len(perturb['cluster_indices'])))
            max_eig_error=max(max_eig_error,float(np.max(np.abs(lowest-values))))
            count+=1
        assert used==set(pfdata.files), 'unreferenced or missing preflight arrays'
    return dict(id=spec['id'],**report,preflights=count,max_preflight_eigenvalue_error=max_eig_error,
                max_preflight_energy_difference_error=max_fd_error,max_area_reconstruction_error=max_area_error,
                accepted_perturbations=accepted,preflight_spectrum_sizes=sizes)


def check(root):
    root = Path(root)
    reports=[]
    for spec,path in sources(root):
        reports.append(verify_run(spec,path))
        print(f"checked {spec['id']}: {reports[-1]['frames']} frames",flush=True)
    expected,data=assemble(root)
    assert json.loads((root/'index.json').read_text())==expected,'browser index mismatch'
    assert (root/'geometry.bin').read_bytes()==data,'browser coordinates mismatch'
    assert json.loads((root/'statistics.json').read_text())==statistics(expected),'statistics mismatch'
    manifest=json.loads((root/'manifest.json').read_text())
    for name,sha in manifest['code_sha256'].items():
        assert digest(REPO/name)==sha,f'export source changed: {name}'
    for name,sha in manifest['files'].items():
        assert digest(root/name)==sha,f'export changed: {name}'
    figure_status = 'not_present'
    if (root/'figures/provenance.json').exists():
        fig = json.loads((root/'figures/provenance.json').read_text())
        assert fig['index_sha256'] == digest(root/'index.json')
        spec = json.loads((root/'spec.json').read_text())
        default_plates=[dict(run=r['id'],frame=len(r['frames'])-1) for r in expected['runs']]
        plates=spec.get('plates',default_plates)
        assert [{k:r[k] for k in ('run','frame')} for r in fig['selections']] == plates
        assert fig['rim_selection'] == spec.get('rim_plate',plates[:3])
        assert fig['camera'] == dict(elev=31,azim=-64)
        assert fig['box_aspect'] == [3.2,3.2,1.3] and fig['xyz_limits'] == [[-1.6,1.6],[-1.6,1.6],[-.65,.65]]
        assert fig['z_color_range'] == [-.5,.5]
        byid = {r['id']:r for r in expected['runs']}
        for sel in fig['selections']:
            run = byid[sel['run']];frame = run['frames'][sel['frame']]
            assert sel['archive'] == run['archive'] and sel['archive_sha256'] == run['archive_sha256']
            assert sel['g'] == frame['g'] and sel['area_excess'] == frame['area_excess']
        radial = fig['radial_source'];run = byid[radial['run']]
        radial_selection=spec.get('radial_plate',plates[0])
        assert radial['run'] == radial_selection['run'] and radial['frame'] == radial_selection['frame']
        for band,stored in zip(run['frames'][radial['frame']]['radial_observations'],radial['bands'],strict=True):
            nn=run['config']['mesh']['n'];j=band['radial_index']
            assert stored == dict(radial_index=j,vertex_ids=list(range(j*nn,(j+1)*nn)))
        for name,sha in fig['files'].items():
            assert digest(root/'figures'/name) == sha
        figure_status = 'passed'
    if (root/'reproduction.json').exists():
        reproduction = json.loads((root/'reproduction.json').read_text())
        for name,sha in reproduction['original_sha256'].items():
            assert digest(root/'runs'/reproduction['run']/name) == sha
        assert reproduction['original_sha256'] == reproduction['rerun_sha256']
    result=dict(schema='edge.audit/1',numerical_audit='passed',figure_provenance_audit=figure_status,total_frames=sum(r['frames'] for r in reports),
                runs=reports,artifact_sha256={n:digest(root/n) for n in ('index.json','geometry.bin','manifest.json')},
                note='Consistency audit; negative findings remain data. No nonplanar stability, continuous collision or contact claim.')
    write_json(root/'verification.json',result)
    return result
