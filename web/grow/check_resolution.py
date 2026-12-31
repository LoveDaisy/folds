"""Independent material-coordinate selections and fixed framing from original NPZ."""
import json
import numpy as np
from check_growth import need, equal


def check(root, index, read):
    old = np.load(root/'experiments/overfold/data/v3/narrow/history.npz')
    # Explicit authority: the old +24% most acute pair, not the current frame peak.
    anchor = old['X'][old['F'][[4798,4799]]].reshape(-1,2).mean(0)
    points = []
    for case, path in [('narrow','overfold/data/v3/narrow'),('refined','refinement/data/v1/narrow')]:
        a = np.load(root/'experiments'/path/'history.npz')
        meta = json.loads(read(index['cases']['overfold/'+case]))
        m = json.loads(read(meta['mesh']))
        centers = a['X'][a['F']].sum(1)/3
        faces = [i for i,x in enumerate(centers) if np.dot(x-anchor,x-anchor)<.06**2]
        # Rebuild face adjacency directly from original topology (no Mesh/export helpers).
        edge = {}; pairs = []
        for i, face in enumerate(a['F']):
            for u,v in zip(face,np.roll(face,-1)):
                key = tuple(sorted((int(u),int(v))))
                if key in edge: pairs.append((edge[key],i))
                else: edge[key] = i
        selected = [p for p in pairs if np.linalg.norm((centers[p[0]]+centers[p[1]])/2-anchor)<.06]
        d = m['materialDetail']
        need(d['radius']==.06, 'fixed material radius')
        equal(d['anchor'],anchor,'fixed old material anchor')
        equal(d['faces'],faces,'whole-face centroid highlight identity')
        need(set(map(tuple,d['pairs']))==set(selected),'two-centroid angle selection, not edge midpoint')
        for fi,r in enumerate(meta['frames']):
            P = a['P'][fi]
            N = np.cross(P[a['F'][:,1]]-P[a['F'][:,0]],P[a['F'][:,2]]-P[a['F'][:,0]])
            N /= np.linalg.norm(N,axis=1)[:,None]
            turns = [np.degrees(np.arccos(np.clip(np.dot(N[i],N[j]),-1,1))) for i,j in selected]
            need(abs(r['localMax']-max(turns))<1e-9,'per-frame fixed material angle')
        audit=json.loads((root/'experiments'/path/'audit.json').read_text())
        ids=np.unique(a['F'][faces+audit['frames'][-1]['max_angle_pair']])
        points.append(a['P'][:,ids].reshape(-1,3))
    P=np.concatenate(points)
    equal(index['resolutionDetail']['anchor'],anchor,'index fixed anchor')
    need(index['resolutionDetail']['radius']==.06,'index material radius')
    equal(index['resolutionDetail']['focus'],np.r_[P.min(0),P.max(0)],'both grids all eight frames plus both end maxima framing')
