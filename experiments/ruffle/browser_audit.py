"""Fit the displayed affine projection from measured marker pixels + raw NPZ.

No copy of the viewer's projection formula. Equal singular values and orthogonal
rows test an orthographic projection with equal xyz length units. Pixel samples
are observations from the recorded browser session, not synthetic expectations.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from folds.history import load
from .study import write_json,sha


def check(root):
    root=Path(root);sample_path=root/'browser/matrix-samples.json';observed=json.loads(sample_path.read_text())
    archive=root/'runs/resolved-v2';a,_=load(archive);samples=observed['samples'];ids=[row['id'] for row in samples]
    source=a['P'][5,ids];pixels=np.array([[row['x'],row['y']] for row in samples])
    design=np.c_[source,np.ones(len(source))]
    fit,_,rank,_=np.linalg.lstsq(design,pixels,rcond=None)
    if rank!=4:raise ValueError('noncoplanar source points required')
    matrix=fit[:3].T;singular=np.linalg.svd(matrix,compute_uv=False);norms=np.linalg.norm(matrix,axis=1)
    relative_dot=float(abs(matrix[0]@matrix[1])/np.prod(norms));ratio=float(singular.max()/singular.min())
    residual=float(np.linalg.norm(design@fit-pixels,axis=1).max())
    if ratio>1.01 or relative_dot>.005 or residual>.25:raise ValueError('display projection is not consistent with equal xyz units')
    if not observed['symmetry']['sameSize'] or observed['symmetry']['differentChannelsOutsideMarker']!=0:raise ValueError('shared-camera pixel mismatch')
    functional=json.loads((root/'browser/report.json').read_text());index=json.loads((root/'index.json').read_text())
    if functional['frames_checked']!=sum(len(r['frames']) for r in index['runs']) or functional['run_count']!=len(index['runs']):raise ValueError('browser frame coverage')
    point=4700;X=a['X'][point];P=a['P'][5,point]
    expected=f'ID {point} · X=({X[0]:.6f}, {X[1]:.6f}) · P=({P[0]:.6f}, {P[1]:.6f}, {P[2]:.6f})'
    if functional['coordinateText']!=expected or functional['production_smoke']['coordinateText']!=expected:raise ValueError('material point readback')
    from urllib.parse import urlparse
    if functional['errors'] or functional['production_smoke']['errors'] or any(urlparse(u).hostname!='127.0.0.1' for u in functional['requests']+functional['production_smoke']['requests']):raise ValueError('browser external requests/errors')
    result=dict(status='passed',checker_sha256=sha(Path(__file__)),index_sha256=sha(root/'index.json'),functional_report_sha256=sha(root/'browser/report.json'),material_point_readback='passed',archive_sha256=sha(archive/'history.npz'),sample_sha256=sha(sample_path),run='resolved-v2',frame=5,vertex_ids=ids,
                fitted_projection_matrix=matrix.tolist(),singular_values_css_pixels_per_unit=singular.tolist(),singular_value_ratio=ratio,
                normalized_row_dot=relative_dot,max_marker_fit_residual_css_pixels=residual,
                method='fit raw NPZ 3D points to measured actual red-marker pixel centroids; no expected projection formula',
                tolerance='1% singular ratio, .005 normalized row dot, .25 CSS-pixel marker residual',
                raster_note=observed['render_context'])
    write_json(root/'browser/projection-fit.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);args=p.parse_args();print(check(args.root))
