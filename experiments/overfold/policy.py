"""Versioned safety/display contract, shared by producer and reader."""
import math
from dataclasses import asdict
from folds.contact import GuardOptions

VERSION='overfold-safety-display/1'
DISPLAY_FORCE_MAX=1e-7


def force_converged(force, requested):
    if not math.isfinite(requested) or requested<=0:raise ValueError('positive finite force threshold required')
    return math.isfinite(force) and 0<=force<=min(requested,DISPLAY_FORCE_MAX)


def semantics():
    return dict(guard=asdict(GuardOptions(clearance=2e-5,max_depth=12,max_nodes=256)),
                certified_clearance=4e-5,activation=3e-5,stiffness=10.,physical_thickness=None)


def validate_config(config):
    if config.get('safety_contract')!=VERSION:raise ValueError('safety contract version')
    for key,value in semantics().items():
        if config.get(key)!=value:raise ValueError('safety parameter mismatch: '+key)
