"""Matched actual frames and material-length diagnostics, no geometric resynthesis."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
import numpy as np

from experiments.overfold.audit import check, require, unchanged, capture, hashes, independent
from experiments.overfold.report import _surfaces as _raw_surfaces, unchanged_archives as _unchanged_archives
from experiments.overfold.study import write, sha
from experiments.frond.study import mesh_for

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'overfold' / 'data' / 'v3'


def edge_scales(a, p):
    """Sample the actual 3D rim polyline at fixed material arclength offsets.

    Linear segment evaluation is for this diagnostic only, never a displayed
    surface or a new load frame. End exclusion and centers follow Owner's probe.
    """
    ix = a['boundary_rim']
    s = np.r_[0., np.linalg.norm(np.diff(a['X'][ix], axis=0), axis=1).cumsum()]
    require(s[-1] > .5, 'rim too short for specified material windows')
    at = np.linspace(.25, s[-1] - .25, 1000)
    def sample(loc):
        return np.array([np.interp(loc, s, c) for c in p[ix].T]).T
    rows = []
    for h in [.06, .12, .24]:
        u = sample(at) - sample(at-h)
        v = sample(at+h) - sample(at)
        angle = np.degrees(np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), (u*v).sum(1)))
        rows.append(dict(half_window=h,
                         chord_offset_rms=float(np.sqrt(np.mean(np.sum(((v-u)/2)**2, axis=1)))),
                         turning_mean_deg=float(angle.mean()), turning_p95_deg=float(np.quantile(angle, .95))))
    return dict(material_rim_length=float(s[-1]), center_count=len(at), endpoint_exclusion=.25, scales=rows)


def verified(path):
    """Reuse the audited snapshot, including its original independent report.

    No substitute receipt is issued. Require the report produced by upstream
    independent() to describe exactly these files and all recomputed diagnostics.
    """
    path = Path(path)
    archive = check(path, diagnostics=True)
    report_bytes = (path / 'audit.json').read_bytes()
    report = json.loads(report_bytes)
    for k, value in archive[0].items():
        require(report[k] == value, 'missing/stale independent audit: ' + k)
    # Recompute with the one authoritative independent implementation. Its
    # writer sees a temporary snapshot only; the source archive stays read-only.
    snapshot = capture(path)
    require(hashes(snapshot) == archive[0]['evidence']['files'], 'evidence changed before independent check')
    proof = (path/'replay.json').read_bytes()
    require(hashlib.sha256(proof).hexdigest() == archive[0]['evidence']['replay_sha256'], 'replay changed before independent check')
    with tempfile.TemporaryDirectory(prefix='refinement-independent-') as directory:
        copy = Path(directory)
        for name, data in {**snapshot, 'replay.json': proof}.items():
            (copy/name).write_bytes(data)
        recomputed = independent(copy)
    require(report == recomputed, 'independent report mismatch')
    unchanged(path, archive[0]['evidence'])
    report_sha = hashlib.sha256(report_bytes).hexdigest()
    require(sha(path/'audit.json') == report_sha, 'audit changed during read')
    archive[0]['independent_audit_sha256'] = report_sha
    return archive


def unchanged_archives(archives):
    """Keep the checked report digest, never bless a later disk reread."""
    _unchanged_archives(archives)
    for path, (audit, _) in archives.items():
        require(sha(path/'audit.json') == audit['independent_audit_sha256'], 'independent audit changed after verification')


def _surfaces(selections, out, *, archives, **kwargs):
    unchanged_archives(archives)
    return _raw_surfaces(selections, out, archives=archives, **kwargs)


def matched(archives, paths, q):
    """Exact q equality; an absent/failed frame is never replaced by a neighbor."""
    selections = []
    for path in paths:
        _, (a, m, c) = archives[path]
        indices = [i for i, f in enumerate(m['frames']) if f['q'] == q]
        require(len(indices) == 1, 'missing/ambiguous exact q')
        i = indices[0]
        require(m['frames'][i]['candidate'], 'failed frame has no display substitute')
        mesh = c['run']['mesh']
        selections.append((path, i, f"{path.name} {mesh['n']}x{mesh['m']}"))
    return selections


def validate_pair(old, new):
    """Only dimensions may change in the narrow challenge's specified input."""
    import copy
    a, b = (copy.deepcopy(ar[1][2]['run']) for ar in (old, new))
    dims = [(r['mesh'].pop('n'), r['mesh'].pop('m')) for r in (a, b)]
    require(a == b, 'narrow input mismatch beyond resolution')
    require(dims[1][0] > dims[0][0] and dims[1][1] > dims[0][1], 'not a refined mesh')


def path_summary(path, archive):
    """Read only bound trial bytes; unknown proposals are not collisions."""
    trial_bytes = (path/'trials.jsonl').read_bytes()
    require(hashlib.sha256(trial_bytes).hexdigest() == archive[0]['evidence']['files']['trials.jsonl'], 'trial bytes changed')
    rows = [json.loads(line) for line in trial_bytes.decode().splitlines()]
    evaluated = [r for r in rows if r['kind'] == 'trial' and r['decision'] == 'evaluated']
    rejected = [r for r in rows if r['kind'] == 'trial' and r['decision'] == 'path_rejected']
    bounds = [r['path']['minimum_gap_lower_bound'] for r in evaluated
              if r['path']['minimum_gap_lower_bound'] is not None]
    return dict(evaluated_trials=len(evaluated),
                minimum_evaluated_path_bound=min(bounds) if bounds else None,
                max_response_energy=max(r['contact']['energy'] for r in evaluated),
                max_response_force_norm=max(r['contact']['force_norm'] for r in evaluated),
                rejected=[{k:r[k] for k in ['index','phase','anchor','p','path']} for r in rejected])


def material_region(archive, i, center, radius=.22):
    """Follow the old acute fold's material neighborhood, not a world crop."""
    _, (a, m, c) = archive
    mesh = mesh_for(**c['run']['mesh'])
    tri = a['P'][i][a['F']]
    normal = np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0])
    normal /= np.linalg.norm(normal, axis=1)[:,None]
    x = a['X'][a['F']]
    area = np.linalg.det(x[:,1:]-x[:,:1])/2
    centers = x.mean(1)
    keep = np.flatnonzero(np.linalg.norm(centers-center, axis=1) < radius)
    left, right = mesh.pairs.T
    pair_center = (centers[left]+centers[right])/2
    mask = np.linalg.norm(pair_center-center, axis=1) < radius
    u, v = normal[left[mask]], normal[right[mask]]
    angles = np.degrees(np.arctan2(np.linalg.norm(np.cross(u,v), axis=1), (u*v).sum(1)))
    require(len(keep)>0 and len(angles)>0, 'empty material neighborhood')
    return dict(center=np.asarray(center).tolist(), radius=radius, faces=keep.tolist(),
                reference_area=float(area[keep].sum()),
                down_reference_fraction=float(area[keep][normal[keep,2]<0].sum()/area[keep].sum()),
                adjacent_angle_p95_max_deg=np.quantile(angles,[.95,1]).tolist())


def _material_detail(selections, archives, center, out):
    """Plot only actual whole triangles selected in the same material disk."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    unchanged_archives(archives)
    selected=[]
    for path,i,label in selections:
        require(archives[path][1][1]['frames'][i]['candidate'], 'failed material detail')
        region=material_region(archives[path],i,center)
        a=archives[path][1][0]
        selected.append((path,i,label,region,a['P'][i][a['F'][region['faces']]]))
    cloud=np.concatenate([t.reshape(-1,3) for _,_,_,_,t in selected])
    size=float(np.ptp(cloud,axis=0).max()*1.1)
    mid=(cloud.min(0)+cloud.max(0))/2
    limits=np.stack([mid-size/2,mid+size/2],axis=1)
    fig=plt.figure(figsize=(6*len(selected),5.5));provenance=[]
    for k,(path,i,label,region,tri) in enumerate(selected):
        normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        color=plt.colormaps['viridis'](np.clip((tri[:,:,2].mean(1)+.45)/.9,0,1))
        color[normals[:,2]<0]=[.94,.36,.22,1.]
        ax=fig.add_subplot(1,len(selected),k+1,projection='3d')
        ax.add_collection3d(Poly3DCollection(tri,facecolors=color,edgecolors=(.08,.15,.2,.4),linewidth=.35))
        ax.set(xlim=limits[0],ylim=limits[1],zlim=limits[2],xlabel='x',ylabel='y',zlabel='z',title=label+' | old acute material region')
        ax.set_box_aspect((1,1,1));ax.view_init(16,32)
        e=archives[path][0]['evidence']
        provenance.append(dict(run=path.name,frame=i,q=archives[path][1][1]['frames'][i]['q'],
                               label=label,region=region,files=e['files'],replay_sha256=e['replay_sha256']))
    fig.tight_layout()
    try:
        unchanged_archives(archives)
        fig.savefig(out,dpi=160)
    finally:
        plt.close(fig)
    write(out.with_suffix('.json'),dict(selections=provenance,camera=[16,32],equal_xyz=True,limits=limits.tolist(),
                                      geometry='actual whole triangles in reference-material disk; no geometry resampling'))


def generate(root, out):
    root, out = Path(root), Path(out)
    paths = [OLD/'narrow', root, OLD/'spread', OLD/'relinked']
    require(len(set(p.resolve() for p in paths)) == 4, 'duplicate comparison arm')
    archives = {p: verified(p) for p in paths}
    validate_pair(archives[paths[0]], archives[root])
    # The anchor is specified by the old final authenticated max-angle pair,
    # even when the refined run stops before that q. Never chase the new max.
    old_metric=archives[paths[0]][0]['frames'][-1]
    anchor=np.mean(old_metric['max_angle_material_centers'],axis=0)
    out.mkdir(parents=True, exist_ok=False)
    result = dict(scope='finite mesh challenge; stability not assessed; no continuum/uniqueness/thickness claim',
                  old_max_reference_center=anchor.tolist(),
                  analysis_sources={str(p.relative_to(HERE.parents[1])):sha(p) for p in
                                    [Path(__file__), HERE/'spec.json', HERE.parent/'overfold'/'report.py']},
                  edge_definition='actual rim polyline sampled by reference-material arclength; not rendered geometry', runs=[])
    for path in paths:
        audit, (a, m, c) = archives[path]
        rows = []
        for i, (f, metric) in enumerate(zip(m['frames'], audit['frames'], strict=True)):
            row = dict(frame=i, q=f['q'], candidate=f['candidate'], exit=f['solver']['exit'],
                       iterations=f['solver']['iterations'], perturbation=f['perturbation'], metrics=metric)
            # Upstream failed-state diagnostics remain explicitly flagged;
            # no edge morphology metric or surface substitutes for that frame.
            if f['candidate']:
                row['edge'] = edge_scales(a, a['P'][i])
                row['old_acute_material_region'] = material_region(archives[path], i, anchor)
                row['old_acute_material_cores'] = [material_region(archives[path], i, anchor, radius=h)
                                                   for h in [.06, .12]]
                row['max_angle_material_distance_from_old'] = float(np.linalg.norm(
                    np.mean(metric['max_angle_material_centers'],axis=0)-anchor))
            rows.append(row)
        result['runs'].append(dict(path=os.path.relpath(path, HERE.parents[1]), mesh=c['run']['mesh'],
                                  vertices=len(a['X']), faces=len(a['F']), evidence=audit['evidence'],
                                  path_rejections=audit['path_rejections'], active=audit['active'],
                                  independent_audit_sha256=audit['independent_audit_sha256'],
                                  path_statistics=path_summary(path, archives[path]), frames=rows))
    new_frames = archives[root][1][1]['frames']
    good_q = [f['q'] for f in new_frames if f['candidate']]
    result['matched_q'] = good_q
    for q in good_q:
        sels = matched(archives, paths, q)
        _surfaces(sels, out/f'q-{q:.2f}.png', archives=archives)
    last = good_q[-1]
    _surfaces(matched(archives, paths, last), out/'rotated.png', camera=(14,35), archives=archives)
    _surfaces(matched(archives, paths[:2], last), out/'top.png', camera=(75,-63), archives=archives)
    _material_detail(matched(archives,paths[:2],last),archives,anchor,out/'material-detail.png')
    unchanged_archives(archives)
    write(out/'readings.json', result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    p.add_argument('--out', type=Path, required=True, help='new output directory')
    a = p.parse_args()
    generate(a.root, a.out)


if __name__ == '__main__':
    main()
