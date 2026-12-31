"""Named study inputs. Every case starts independently at the flat sheet."""
import argparse
from dataclasses import replace
from pathlib import Path
import numpy as np
from folds.coil import CoilConfig
from .run import run

BASE=CoilConfig(nx=16,ny=2)
CASES={
    'aligned':(BASE,9.,1.,True),
    'guard_only':(BASE,9.,1.,False),
    'backward':(replace(BASE,diagonal='backward'),9.,1.,True),
    'half_step':(BASE,9.,.5,True),
    'tilted':(replace(BASE,angle=.45),9.,1.,True),
    'tilted_deep':(replace(BASE,angle=.45),13.,1.,True),
    'skew':(replace(BASE,angle=-.35),13.,1.,True),
    'skew_guard_only':(replace(BASE,angle=-.35),13.,1.,False),
    'skew_backward':(replace(BASE,angle=-.35,diagonal='backward'),13.,1.,True),
}


def suite(out,case=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    names=[case] if case else CASES
    for name in names:
        config,stop,step,response=CASES[name]
        run(out/name,config,np.arange(0,stop+step/2,step),response)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True)
    p.add_argument('--case',choices=CASES)
    a=p.parse_args();suite(a.out,a.case)
