"""Produce actual grouped statistics from the exported, auditable map."""
import json
from pathlib import Path
from .study import write_json


def collect_statistics(root):
    root=Path(root)
    m=json.loads((root/"map.json").read_text())
    byid={r["id"]:r for r in m["runs"]}
    endpoint_cells=[c for c in m["cells"] if c["g"] in (.03,.06,.18,.3)]
    pairs=[]
    for pair in m["comparisons"]:
        selected=[f for f in pair["frames"] if abs(f["g"]-.18)<1e-10]
        if selected:
            pairs.append(dict(a=pair["a"], b=pair["b"],kind=pair["kind"],**selected[0]))
    result=dict(schema="ring.statistics/1",n_runs=len(byid),
        n_new_runs=sum(r["group"] in ("map","sensitivity") for r in byid.values()),
        n_frames=sum(len(r["frames"]) for r in byid.values()),
        n_usable=sum(f["usable_equilibrium"] for r in byid.values() for f in r["frames"]),
        n_near_flat=sum(f["display_class"]=="near_flat" for r in byid.values() for f in r["frames"]),
        n_geometry_unknown=sum(f["geometry"]!="certified_no_intersection" for r in byid.values() for f in r["frames"]),
        max_force_new=max((f["free_gradient_inf"] for r in byid.values() if r["group"] in ("map","sensitivity") for f in r["frames"]), default=None),
        cells=endpoint_cells, g018_pairs=pairs,
        sensitivity_endpoints=[dict(id=r["id"],mesh=r["config"]["mesh"],
                                    perturb_free_rms=r["config"]["perturb_free_rms"],
                                    load_step=min(b-a for a,b in zip(r["config"]["growth"],r["config"]["growth"][1:])),
                                    observations=[f for f in r["frames"] if abs(f["g"]-.18)<1e-10 or abs(f["g"]-.3)<1e-10])
                               for r in byid.values() if r["group"]=="sensitivity"])
    return result


def statistics(root):
    result=collect_statistics(root)
    write_json(Path(root)/"statistics.json",result)
    return result


if __name__=="__main__":
    import sys
    result=statistics(sys.argv[1])
    print(json.dumps({k:v for k,v in result.items() if k not in ("cells","g018_pairs","sensitivity_endpoints")},indent=2))
