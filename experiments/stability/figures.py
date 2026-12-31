"""Static actual-scale surfaces; optional locked plot dependency only."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def plot(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from .study import source, write_json

    cfg = json.loads((out/'config.json').read_text())
    fig = plt.figure(figsize=(12, 6.2))
    provenance = []
    for col, case in enumerate(cfg['cases']):
        r = json.loads((out/(case+'.json')).read_text())
        sheet, _, _, _ = source(case, cfg['g'])
        with np.load(out/(case+'.npz'), allow_pickle=False) as a:
            for row, stage in enumerate(['source', 'final']):
                P = a['P_'+stage]
                ax = fig.add_subplot(2, 4, row*4+col+1, projection='3d')
                z = P[sheet.mesh.F, 2].mean(axis=1)
                collection = Poly3DCollection(P[sheet.mesh.F], linewidths=.08,
                                             edgecolors=(0, 0, 0, .15))
                collection.set_facecolor(plt.cm.coolwarm(Normalize(-.35, .35)(z)))
                ax.add_collection3d(collection)
                ax.set(xlim=(-1.3, 1.3), ylim=(-1.3, 1.3), zlim=(-.4, .4))
                ax.set_box_aspect((2.6, 2.6, .8))
                ax.view_init(30, -60)
                ax.set_axis_off()
                diag = r[stage+'_diagnostic']
                ax.set_title(f"{case}\n{stage}: k={diag['observation']['visible_k']}, "
                             f"min={diag['eigenvalues'][0]:+.2e}", fontsize=8)
                provenance.append(dict(case=case, stage=stage, source=r['source'],
                                       coordinates=case+'.npz:P_'+stage))
    fig.suptitle('g=0.18 | fixed inner positions | true xyz scale | color = actual z', fontsize=11)
    fig.tight_layout()
    fig.savefig(out/'surfaces.png', dpi=150)
    plt.close(fig)
    inputs = {case+'.npz': hashlib.sha256((out/(case+'.npz')).read_bytes()).hexdigest()
              for case in cfg['cases']}
    write_json(out/'figure.json', dict(surfaces=provenance, camera=dict(elevation=30, azimuth=-60),
                                       limits=[[-1.3,1.3],[-1.3,1.3],[-.4,.4]], color_z=[-.35,.35],
                                       height_scale=1, input_sha256=inputs,
                                       code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                       sha256=hashlib.sha256((out/'surfaces.png').read_bytes()).hexdigest()))



if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('out', type=Path)
    plot(parser.parse_args().out)
