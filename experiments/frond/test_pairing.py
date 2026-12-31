"""Relationship and partial-history regressions using real audited trajectories."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np
import pytest
from .test_frond import archive, converged_archive
from .study import simulate, write
from .pairing import checked, validate

HERE = Path(__file__).parent


@pytest.fixture(scope='module')
def pair_root(tmp_path_factory):
    root = tmp_path_factory.mktemp('paired')
    run = dict(mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,
               perturb_rms=.00125,loads=[0,.04,.06,.09])
    for name in ('main','spread'):
        simulate(dict(run,id=name,growth=dict(spread=name=='spread')),root/name)
    return root


def test_real_pair_and_unchanged_comparison_facts(pair_root,tmp_path):
    from .compare import comparisons
    shutil.copytree(pair_root,tmp_path/'pair')
    root=tmp_path/'pair';report=comparisons(root)
    assert len(report['matched'])==4
    assert report['pairing']['post_intervention_observed']
    for row in report['pairing']['frames']:
        assert abs(row['actual_area_difference'])<2e-13
        assert (row['lambda_max_difference']>1e-12)==(row['q']>.06)
    assert all(row['coordinate_rms']==0 for row in report['matched'] if row['q']<=.06)


def damage_pair(root,kind):
    if kind=='same_arm':
        shutil.rmtree(root/'spread');shutil.copytree(root/'main',root/'spread')
        c=json.loads((root/'spread/config.json').read_text());c['id']='spread';write(root/'spread/config.json',c)
    elif kind=='swapped':
        (root/'main').rename(root/'swap');(root/'spread').rename(root/'main');(root/'swap').rename(root/'spread')
        for name in ('main','spread'):
            c=json.loads((root/name/'config.json').read_text());c['id']=name;write(root/name/'config.json',c)
    else:
        with np.load(root/'spread/history.npz') as z:a={k:z[k] for k in z.files}
        a['lam'][-1,-1]+=.001;np.savez_compressed(root/'spread/history.npz',**a)


@pytest.mark.parametrize('entry',['compare','surfaces','inputs','cli'])
@pytest.mark.parametrize('kind',['same_arm','swapped','bad_lambda'])
def test_every_pair_consumer_rejects_bad_pair(pair_root,tmp_path,entry,kind):
    from .compare import comparisons
    from .plot import surfaces,input_fields
    root=tmp_path/'pair';shutil.copytree(pair_root,root);damage_pair(root,kind)
    if entry=='cli':
        p=subprocess.run([sys.executable,'-m','experiments.frond.plot',str(root)],capture_output=True,text=True)
        assert p.returncode!=0
        assert not (root/'figures/intervention.png').exists()
        return
    with pytest.raises(ValueError):
        if entry=='compare':comparisons(root)
        elif entry=='inputs':input_fields(root)
        else:surfaces([(root/'main',0,'main'),(root/'spread',0,'spread')],root/'bad.png')
    assert not (root/'comparison.json').exists()
    assert not (root/'bad.png').exists()
    assert not (root/'figures/inputs.png').exists()


def test_same_path_relabel_and_different_load_refused(pair_root,tmp_path):
    from .plot import surfaces
    with pytest.raises(ValueError,match='distinct archives'):
        surfaces([(pair_root/'main',0,'main'),(pair_root/'main',0,'spread')],tmp_path/'bad.png')
    with pytest.raises(ValueError,match='surface load mismatch'):
        surfaces([(pair_root/'main',0,'main'),(pair_root/'spread',1,'spread')],tmp_path/'bad.png')
    assert not (tmp_path/'bad.png').exists()


@pytest.mark.parametrize('kind',['lambda','initial','prepath','area','seed'])
def test_actual_pair_gate_not_just_id_or_configuration(pair_root,kind):
    archives=checked([pair_root/'main',pair_root/'spread'])
    a,ma=archives[pair_root/'main'];b,mb=archives[pair_root/'spread']
    if kind=='lambda':b['lam'][-1]=a['lam'][-1]
    elif kind=='area':b['lam'][-1]*=1.01
    elif kind=='initial':b['initial'][1,-1,2]+=.01
    elif kind=='prepath':b['P'][2,-1,2]+=.01
    else:archives.configs[pair_root/'spread']['seed']+=1
    with pytest.raises(ValueError):validate(archives,pair_root/'main',pair_root/'spread')


@pytest.mark.parametrize('case',['short','missing_main_load','failed_at_load','missing_arm','empty'])
def test_plot_cli_partial_histories_remain_diagnostic(archive,converged_archive,pair_root,tmp_path,case):
    root=tmp_path/'partial';root.mkdir()
    if case!='empty':
        for name in ('main','spread'):
            if case=='missing_arm' and name=='spread':continue
            source=(pair_root/name if name=='spread' else converged_archive) if case=='missing_main_load' else archive
            shutil.copytree(source,root/name)
            c=json.loads((root/name/'config.json').read_text());c.update(id=name,growth=dict(spread=name=='spread'))
            write(root/name/'config.json',c)
        if case=='failed_at_load':
            for name in ('main','spread'):
                shutil.rmtree(root/name)
                simulate(dict(id=name,mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,
                              perturb_rms=.00125,loads=[0,.09],growth=dict(spread=name=='spread'),
                              solver=dict(maxiter=1,maxfun=100,gtol=2e-8,gradient_accept=1e-7)),root/name)
    (root/'figures').mkdir();(root/'figures/intervention.png').write_bytes(b'stale')
    p=subprocess.run([sys.executable,'-m','experiments.frond.plot',str(root)],capture_output=True,text=True)
    assert p.returncode==0,p.stderr
    assert 'skipped' in p.stdout
    assert not (root/'figures/intervention.png').exists()
    skipped=json.loads((root/'figures/intervention.json').read_text())
    assert skipped['status']=='skipped' and skipped['reason']
    if case!='empty':
        rows=json.loads((root/'figures/main.json').read_text())['selections']
        assert rows
        for row in rows:
            if not row['candidate']:assert row['surface_withheld']
    if case in ('short','empty','missing_arm','missing_main_load'):
        assert json.loads((root/'figures/inputs.json').read_text())['status']=='skipped'
    if case in ('short','empty','failed_at_load','missing_arm'):
        for name in ('comparison','detail'):
            assert json.loads((root/f'figures/{name}.json').read_text())['status']=='skipped'


def test_short_pair_comparison_reports_missing_load(converged_archive,pair_root,tmp_path):
    from .compare import comparisons
    for name,source in [('main',converged_archive),('spread',pair_root/'spread')]:
        shutil.copytree(source,tmp_path/name)
        c=json.loads((tmp_path/name/'config.json').read_text());c.update(id=name,growth=dict(spread=name=='spread'))
        write(tmp_path/name/'config.json',c)
    result=comparisons(tmp_path)
    assert [r['q'] for r in result['matched']]==[0,.04]
    assert result['pairing']['missing']==[dict(q=.06,missing='main'),dict(q=.09,missing='main')]
    assert not result['pairing']['post_intervention_observed']


def test_pair_rejects_extra_intervention_step(pair_root,tmp_path):
    # Same final q and valid growth fields do not make different incoming
    # trajectories a matched counterfactual (halfstep belongs among probes).
    for name in ('main','spread'):shutil.copytree(pair_root/name,tmp_path/name)
    shutil.rmtree(tmp_path/'spread')
    simulate(dict(id='spread',mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,
                  perturb_rms=.00125,loads=[0,.04,.06,.075,.09],growth=dict(spread=True)),tmp_path/'spread')
    archives=checked([tmp_path/'main',tmp_path/'spread'])
    with pytest.raises(ValueError,match='matched loading history'):
        validate(archives,tmp_path/'main',tmp_path/'spread')


@pytest.fixture(scope='module', params=[.09,.12])
def delayed_pair(tmp_path_factory,request):
    """Both arms are valid archives, but q=.09 precedes actual intervention."""
    root=tmp_path_factory.mktemp('delayed-threshold')
    loads=[0,.04,.06,.09]+([.12] if request.param==.12 else [])
    for name in ('main','spread'):
        simulate(dict(id=name,mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,
                      perturb_rms=.00125,loads=loads,
                      growth=dict(spread=name=='spread',broad_q=.09)),root/name)
    archives=checked([root/'main',root/'spread'])
    a,_=archives[root/'main'];b,_=archives[root/'spread']
    assert np.array_equal(a['lam'][3],b['lam'][3])
    if request.param==.12:assert np.max(abs(a['lam'][4]-b['lam'][4]))>1e-12
    return root


@pytest.mark.parametrize('entry',['compare','surfaces','inputs','cli'])
def test_shared_threshold_shift_cannot_claim_original_intervention(delayed_pair,tmp_path,entry):
    from .compare import comparisons
    from .plot import surfaces,input_fields
    root=tmp_path/'pair';shutil.copytree(delayed_pair,root)
    if entry=='cli':
        result=subprocess.run([sys.executable,'-m','experiments.frond.plot',str(root)],capture_output=True,text=True)
        assert result.returncode!=0 and 'original intervention threshold' in result.stderr
        assert not (root/'figures/intervention.png').exists()
        assert (root/'figures/main.png').exists()  # Valid per-frame diagnostics survive.
    else:
        with pytest.raises(ValueError,match='original intervention threshold'):
            if entry=='compare':comparisons(root)
            elif entry=='inputs':input_fields(root)
            else:surfaces([(root/'main',3,'main'),(root/'spread',3,'spread')],root/'bad.png')
        assert not (root/'bad.png').exists()
        assert not (root/'comparison.json').exists()
        assert not (root/'figures/inputs.png').exists()


def test_custom_threshold_still_allows_single_arm_diagnostic(delayed_pair,tmp_path):
    from .plot import surfaces
    out=tmp_path/'diagnostic.png'
    surfaces([(delayed_pair/'main',3,'diagnostic')],out)
    assert out.exists()
