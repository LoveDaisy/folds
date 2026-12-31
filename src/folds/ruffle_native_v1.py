"""Explicit opt-in C backend. NumPy remains the reference implementation."""
import ctypes
from pathlib import Path
import hashlib
import os
import platform
import subprocess
import numpy as np
from .energy import DegenerateFace


def build(directory):
    source = Path(__file__).with_suffix('.c')
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    compiler = os.environ.get('CC', 'cc')
    flags = ['-O3', '-std=c11', '-shared', '-fPIC']
    version = subprocess.run([compiler, '--version'], check=True, capture_output=True, text=True).stdout.splitlines()[0]
    identity = hashlib.sha256(source.read_bytes()+str((compiler, version, flags, platform.machine())).encode()).hexdigest()[:16]
    lib = directory/f'ruffle-{identity}.so'
    if not lib.exists():
        subprocess.run([compiler, *flags, str(source), '-o', str(lib)], check=True, capture_output=True)
    return lib, dict(backend='serial-c11-v1', compiler=version, flags=flags, source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())


class NativePatchSheet:
    def __init__(self, sheet, library):
        self.reference=sheet
        self.mesh=sheet.mesh
        self.A,self.Q,self.kappa=sheet.A,sheet.Q,sheet.kappa
        self._library=ctypes.CDLL(str(library))
        self._mem=self._library.ruffle_eval
        double=np.ctypeslib.ndpointer(dtype=np.float64,flags='C_CONTIGUOUS')
        integer=np.ctypeslib.ndpointer(dtype=np.int64,flags='C_CONTIGUOUS')
        self._mem.argtypes=[ctypes.c_int,ctypes.c_int,integer,double,double,double,double,integer,integer,double,ctypes.c_double,double,double]
        self._mem.restype=ctypes.c_int
        self._bend=self._library.patch_bend
        self._bend.argtypes=[ctypes.c_int,double,integer,integer,double,double,double,double,double]
        self._bend.restype=ctypes.c_int
        self.F=np.ascontiguousarray(self.mesh.F,dtype=np.int64)
        self.X=np.ascontiguousarray(self.mesh.X,dtype=np.float64)
        self.zero=np.zeros(len(self.F)+1,dtype=np.int64);self.emptyi=np.empty(0,dtype=np.int64);self.empty=np.empty(0)
        op=sheet.ops[0]
        assert all(np.array_equal(a.indptr,op.indptr) and np.array_equal(a.indices,op.indices) for a in sheet.ops)
        self.ptr=op.indptr.astype(np.int64);self.col=op.indices.astype(np.int64)
        self.val=np.array([a.data for a in sheet.ops])
        self.rptr=sheet.R.indptr.astype(np.int64);self.rcol=sheet.R.indices.astype(np.int64)
        self.owner=sheet.owner.astype(np.int64)

    def evaluate(self,P,lam):
        P,lam=np.ascontiguousarray(P,dtype=float),np.ascontiguousarray(lam,dtype=float)
        if P.shape!=(len(self.mesh.X),3) or not np.isfinite(P).all():raise ValueError('invalid positions')
        if lam.shape!=self.A.shape or not np.isfinite(lam).all() or np.any(lam<=0):raise ValueError('invalid growth')
        energy=np.zeros(2);grad=np.empty_like(P)
        status=self._mem(len(P),len(self.F),self.F,P,lam,self.A,self.Q,self.zero,self.emptyi,self.empty,0.,energy,grad)
        bend=np.zeros(1);w=self.kappa*self.reference.natural_weight(lam)
        if not status:status=self._bend(len(P),P,self.ptr,self.col,self.val,self.X,w,bend,grad)
        if status==1:raise DegenerateFace('degenerate face or quadratic patch tangent')
        if status:raise MemoryError('native allocation failed')
        if not np.isfinite(energy).all() or not np.isfinite(bend).all() or not np.isfinite(grad).all():raise ValueError('nonfinite energy/gradient')
        return float(energy[0]),float(bend[0]),grad

    def height_hessian(self,P,lam):return self.reference.height_hessian(P,lam)
