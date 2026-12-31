"""Local compiled conservative swept BVH; response reuses folds.ContactPenalty."""
import ctypes
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import numpy as np
from folds.contact import GuardOptions, ContactPenalty

VERSION = 'swept-bvh-bernstein-interval-v1'
FLAGS = ['-O3', '-std=c11', '-shared', '-fPIC', '-ffp-contract=off']


def build(directory):
    source = Path(__file__).with_suffix('.c')
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    cc = os.environ.get('CC', 'cc')
    version = subprocess.run([cc, '--version'], check=True, capture_output=True, text=True).stdout.splitlines()[0]
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    identity = hashlib.sha256(str((digest, version, FLAGS, platform.machine())).encode()).hexdigest()[:16]
    lib = directory/f'overfold-{identity}.so'
    if not lib.exists():
        subprocess.run([cc, *FLAGS, str(source), '-o', str(lib)], check=True, capture_output=True)
    return lib, dict(version=VERSION, compiler=version, flags=FLAGS, source_sha256=digest)


class Guard:
    def __init__(self, faces, vertices, directory, options=GuardOptions(clearance=2e-5, max_depth=12, max_nodes=256), certified_clearance=None):
        raw=np.asarray(faces)
        if not np.issubdtype(raw.dtype,np.integer):raise ValueError("integer topology required")
        # Certificates depend on the orientation validated here for their lifetime.
        self.F = np.array(raw, dtype=np.int64, order='C', copy=True)
        self.F.setflags(write=False)
        self.vertices = vertices; self.options = options
        strong=options.clearance if certified_clearance is None else certified_clearance
        if strong<options.clearance:raise ValueError("certified clearance must cover hard clearance")
        self.path_options=GuardOptions(clearance=strong,length_epsilon=options.length_epsilon,
                                      double_area_floor=options.double_area_floor,max_depth=options.max_depth,max_nodes=options.max_nodes)
        f = self.F
        if f.ndim != 2 or f.shape[1] != 3 or not len(f) or f.min()<0 or f.max()>=vertices or np.any(np.diff(np.sort(f), axis=1)==0) or len(np.unique(np.sort(f), axis=0))!=len(f):
            raise ValueError('invalid topology')
        edges={}
        for face in f:
            for a,b in zip(face,np.roll(face,-1)):
                edges.setdefault(tuple(sorted((int(a),int(b)))),[]).append((a,b))
        if any(len(e)>2 or (len(e)==2 and e[0]!=e[1][::-1]) for e in edges.values()):
            raise ValueError('nonmanifold or inconsistent orientation')
        lib,self.backend=build(directory);self._lib=ctypes.CDLL(str(lib));self._fn=self._lib.overfold
        D=np.ctypeslib.ndpointer(dtype=np.float64, flags='C_CONTIGUOUS')
        I=np.ctypeslib.ndpointer(dtype=np.int64, flags='C_CONTIGUOUS')
        self._fn.argtypes=[ctypes.c_int,ctypes.c_int,I,D,D,*([ctypes.c_double]*5),ctypes.c_int,ctypes.c_int,I,D]
        self._fn.restype=ctypes.c_int

    def positions(self,p):
        p=np.ascontiguousarray(p,dtype=np.float64)
        if p.shape!=(self.vertices,3) or not np.isfinite(p).all() or np.max(abs(p))>8:
            raise ValueError('supported positions: finite (V,3), |P|<=8')
        return p

    def call(self,p,q,t0,t1,threshold,mode=0,capacity=0):
        pairs=np.empty((capacity,2),dtype=np.int64);out=np.zeros(6)
        self._fn(len(self.F),self.vertices,self.F,p,q,t0,t1,threshold,self.options.length_epsilon,self.options.double_area_floor,mode,capacity,pairs,out)
        return out,pairs[:int(out[5])]

    def certify(self,start,end):
        try: p,q=self.positions(start),self.positions(end)
        except ValueError as e: return dict(status='invalid',reason=str(e),nodes=0,leaves=[],failed_interval=[0.,1.],minimum_gap_lower_bound=None)
        leaves=[];nodes=0;failed=None;why=0;pair=None
        def visit(t0,t1,depth):
            nonlocal nodes,failed,why,pair
            if nodes>=self.options.max_nodes:
                failed=[t0,t1];why=7;return False
            nodes+=1
            r,_=self.call(p,q,t0,t1,self.path_options.gap_threshold)
            if r[0]==0:
                leaves.append(dict(t=[t0,t1],gap_lower_bound=float(r[1]) if np.isfinite(r[1]) else None,checked_pairs=int(r[2])))
                return True
            why=int(r[0]);pair=list(map(int,r[3:5]))
            if depth==self.options.max_depth or np.array_equal(p,q) or why in (8,9):
                failed=[t0,t1];return False
            tm=(t0+t1)/2
            return visit(t0,tm,depth+1) and visit(tm,t1,depth+1)
        ok=visit(0.,1.,0)
        bounds=[l['gap_lower_bound'] for l in leaves if l['gap_lower_bound'] is not None]
        return dict(status='certified' if ok else 'unknown',reason=0 if ok else why,nodes=nodes,leaves=leaves,
                    failed_interval=failed,failed_pair=None if ok else pair,minimum_gap_lower_bound=min(bounds) if ok and bounds else None)

    def response(self,p,activation=4e-5,stiffness=10.):
        p=self.positions(p)
        cap=max(64,len(self.F)*32)
        while True:
            r,pairs=self.call(p,p,0.,1.,float(np.nextafter(activation,np.inf)),1,cap)
            if r[0]==8: cap*=2;continue
            if r[0]!=0: raise ValueError('response broad phase failed')
            break
        # ContactPenalty does its own face-degeneracy test and exact active-set
        # refinement. This adapter changes only enumeration, not penalty semantics.
        class Subset: pass
        sub=Subset();sub.F=self.F;sub.pairs=pairs;sub.options=self.options;sub.positions=self.positions
        return ContactPenalty(sub,activation,stiffness).evaluate(p)
