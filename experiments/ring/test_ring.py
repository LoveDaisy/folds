"""Acceptance checks for the scientific measurements and actual archive chain."""
import copy
import json
import numpy as np
import pytest
from folds.mesh import ring
from folds.history import load
from .analysis import rim_metrics, compare_rims, build
from .audit import verify, verify_inputs
from .study import simulate, write_json, validate_spec, run_study


def test_fft_parseval_phase_and_hidden_noise():
    theta = 2*np.pi*np.arange(80)/80
    z = 1.7+.02*np.cos(5*theta+.43)+.006*np.sin(8*theta)
    m = rim_metrics(z)
    assert m["visible_k"] == 5
    assert m["phase_radians"][5] == pytest.approx(.43)
    assert m["amplitude"][5] == pytest.approx(.02)
    assert sum(m["power"]) == pytest.approx(np.var(z))
    assert m["mean_height"] == pytest.approx(1.7)
    assert rim_metrics(.00001*z)["visible_k"] is None
    assert rim_metrics(np.full(80, 2.))["peak_power_fraction"] is None
    # The real Nyquist component must not be double counted.
    assert sum(rim_metrics((-1.)**np.arange(80))["power"]) == pytest.approx(1.)


def test_symmetry_does_not_confuse_amplitude_or_modes():
    t = np.arange(80)*2*np.pi/80
    a = .02*np.cos(4*t)+.004*np.cos(7*t+.2)
    b = -np.roll(a[(-np.arange(80))%80], 13)
    m = compare_rims(a,b)
    assert m["normalized_shape_distance"] < .015  # bounded 1024-angle phase quantization
    assert m["material_reflection"]
    assert m["height_reflection"] == -1
    scaled = compare_rims(a, 2*a)
    assert scaled["normalized_shape_distance"] < 1e-7
    assert scaled["aligned_rms_distance"] == pytest.approx(np.std(a))
    assert scaled["amplitude_ratio"] == pytest.approx(2)
    assert compare_rims(a,.02*np.cos(3*t))["relation"] == "different_visible_k"
    assert compare_rims(a,a*1e-4)["relation"] == "near_flat_involved"
    # Same dominant k with a changed higher harmonic is not a mere phase change.
    assert compare_rims(.02*np.cos(4*t),a)["relation"] == "same_k_different_rim"


@pytest.fixture
def tiny_archive(tmp_path):
    run = dict(id="tiny",group="map",beta=.00002,seed=19,
               mesh=dict(n=16,m=3,r0=.4,diagonal="alternating"),growth=[0.,.03,.06],perturb_free_rms=.02)
    spec = dict(schema="ring.study/1",runs=[run])
    validate_spec(spec)
    write_json(tmp_path/"spec.json", spec)
    simulate(run,tmp_path/"runs"/"tiny")
    build(tmp_path)
    return tmp_path,run


def test_real_loading_browser_roundtrip_and_audit(tiny_archive):
    root, run = tiny_archive
    report=verify(root)
    assert report["numerical_audit"] == "passed"
    assert report["total_frames"] == 3 and report["total_preflights"] >= 2
    a,m=load(root/"runs"/"tiny")
    np.testing.assert_array_equal(a["P"][0],ring(**run["mesh"]).flat())
    meta=json.loads((root/"map.json").read_text())
    desc=meta["runs"][0]["positions"]
    binary=(root/"geometry.bin").read_bytes()
    points=np.frombuffer(binary,dtype=desc["dtype"],count=np.prod(desc["shape"]),
                         offset=desc["byte_offset"]).reshape(desc["shape"])
    np.testing.assert_allclose(points,a["P"],atol=1e-7,rtol=1e-7)
    assert all(f["stability"] == "not_assessed" for f in meta["runs"][0]["frames"])
    # Tampering with a browser scalar cannot be hidden behind valid raw history.
    meta["runs"][0]["frames"][1]["rim_rms"] += .01
    write_json(root/"map.json",meta)
    with pytest.raises(AssertionError, match="derived measurements"):
        verify(root)


def test_reject_changed_load_sequence_and_perturbation(tiny_archive):
    root,run=tiny_archive
    changed=copy.deepcopy(run)
    changed["growth"]=[0.,.03,.07]
    with pytest.raises(AssertionError,match="config/spec"):
        verify_inputs(changed,root/"runs"/"tiny")
    p=root/"runs"/"tiny"/"preflight.npz"
    with np.load(p) as d:
        evidence={k:d[k] for k in d.files}
    # A self-consistent but incomplete higher spectrum cannot pass as lowest.
    evidence["p1_values"] += .01
    np.savez_compressed(p,**evidence)
    with pytest.raises(AssertionError):
        verify_inputs(run,root/"runs"/"tiny")


def test_spec_prevents_unsafe_or_duplicate_ids():
    with pytest.raises(ValueError):
        validate_spec(dict(schema="ring.study/1",runs=[dict(id="../x")]))
    with pytest.raises(ValueError):
        validate_spec(dict(schema="ring.study/1",runs=[dict(id="x"),dict(id="x")]))


def test_reference_archive_backlink_from_arbitrary_output_depth(tmp_path):
    from .study import REPO
    root=tmp_path/"arbitrary"/"depth"/"export"
    root.mkdir(parents=True)
    source="data/results/v1/legacy/beta-0.0002"
    write_json(root/"spec.json",dict(schema="ring.study/1",runs=[dict(id="ref",group="legacy",source=source)]))
    build(root)
    meta=json.loads((root/"map.json").read_text())
    assert (root/meta["runs"][0]["archive"]).resolve() == (REPO/source).resolve()
    assert verify(root)["total_frames"] == 6
