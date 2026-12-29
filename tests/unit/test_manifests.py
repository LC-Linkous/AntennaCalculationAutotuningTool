##--------------------------------------------------------------------\
#   'tests/unit/test_manifests.py'
#   The optimizer manifests are the single description of each optimizer's
#   parameters. These tests keep them honest against the code that reads
#   them (the controllers) and the code that writes them (GUI/defaults):
#     * every optimizer the integrator knows has a manifest, and vice versa
#     * every optimizerParams[key] a controller reads is declared (or is a
#       page-level key), and every declared key is actually read
#     * internal-optimizer (sm_) reads are declared by SOME internal optimizer
#     * surrogate-model keys the integrator reads are declared by a model
#     * coercion rules; defaults -> frame -> controller unpack works
##--------------------------------------------------------------------\

import pathlib
import re

import pandas as pd
import pytest

import project.config.antennaCAT_config as c
from optimizers import manifests as mf
from optimizer_harness import ALL_OPTIMIZERS, ALL_SURROGATE_MODELS, himmelblau, make_controller, run_until

SRC = pathlib.Path(__file__).resolve().parents[2] / "src"
_READ = re.compile(r"optimizerParams\[['\"]([A-Za-z_0-9]+)['\"]\]")

# keys assembled by the optimizer PAGE (bounds, targets, boundary ...), not by
# an optimizer's own parameter panel
PAGE_KEYS = {
    "lower_bounds", "upper_bounds", "target_values", "target_threshold", "target_metrics",
    "num_output", "boundary", "numerical_precision", "use_surrogate_bool", "optimizer_name",
    "sm_boundary", "sm_optimizer_name", "sm_model_name", "surrogate_model", "sm_surrogate_model",
}
CONTROLLER_FILES = {
    "PSO_BASIC": "PSO_BASIC/controller_PSO_BASIC.py", "PSO_PYTHON": "PSO_PYTHON/controller_PSO_PYTHON.py",
    "PSO_QUANTUM": "PSO_QUANTUM/controller_PSO_QUANTUM.py", "CAT_SWARM": "CAT_SWARM/controller_CAT_SWARM.py",
    "SAND_CAT_SWARM": "SAND_CAT_PYTHON/controller_SAND_CAT.py", "CAT_QUANTUM": "CAT_SWARM_QUANTUM/controller_CAT_QUANTUM.py",
    "CHICKEN_SWARM": "CHICKEN_SWARM/controller_CHICKEN_SWARM.py", "CHICKEN_2015": "CHICKEN_SWARM_2015/controller_CHICKEN_SWARM_2015.py",
    "CHICKEN_QUANTUM": "CHICKEN_SWARM_QUANTUM/controller_CHICKEN_QUANTUM.py", "MULTIGLODS": "MULTI_GLODS/controller_MULTI_GLODS.py",
    "BAYESIAN": "BAYESIAN/controller_BAYESIAN.py", "GRID_SWEEP": "SWEEP_PYTHON/controller_SWEEP.py",
    "RANDOM_SWEEP": "SWEEP_PYTHON/controller_SWEEP.py",
}


def _reads(relpath):
    text = (SRC / "optimizers" / relpath).read_text(encoding="utf-8", errors="replace")
    code = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))   # ignore commented-out reads
    return set(_READ.findall(code))


def _controller_path(name):
    p = SRC / "optimizers" / CONTROLLER_FILES[name]
    assert p.exists(), f"update CONTROLLER_FILES: {p}"
    return CONTROLLER_FILES[name]


# ---------------------------------------------------------------------------

def test_every_optimizer_has_a_manifest_and_no_strays():
    assert set(mf.optimizers()) == set(ALL_OPTIMIZERS)
    assert set(mf.surrogate_models()) == set(ALL_SURROGATE_MODELS)
    for group in mf.DISPLAY_ORDER:
        assert mf.ordered_names(group), group


@pytest.mark.parametrize("name", ALL_OPTIMIZERS)
def test_manifest_matches_controller_reads(name):
    reads = _reads(_controller_path(name))
    base_reads = {k for k in reads if not k.startswith("sm_")} - PAGE_KEYS
    declared = set(mf.defaults(name))
    if mf.get(name).get("uses_surrogate_model_panel"):
        # BAYESIAN's model params come from the surrogate-model manifests
        for sm in ALL_SURROGATE_MODELS:
            declared |= set(mf.defaults(sm))
        declared |= set(mf.defaults(mf.SURROGATE_SEARCH))
    missing = base_reads - declared
    assert not missing, f"{name} controller reads {sorted(missing)} but the manifest does not declare them"
    # the reverse: no dead manifest parameters (a GUI field nobody reads)
    own = set(mf.defaults(name))
    unread = {k for k in own if k not in reads and k not in PAGE_KEYS}
    assert not unread, f"{name} manifest declares {sorted(unread)} but the controller never reads them"


def test_internal_optimizer_reads_are_declared_by_some_internal_manifest():
    internal_keys = set()
    for n in mf.names(internal_only=True):
        internal_keys |= {"sm_" + k for k in mf.defaults(n)}
    internal_keys |= {"sm_" + k for k in mf.defaults(mf.SURROGATE_SEARCH)}
    for name in ALL_OPTIMIZERS:
        sm_reads = {k for k in _reads(_controller_path(name)) if k.startswith("sm_")} - PAGE_KEYS
        missing = sm_reads - internal_keys
        assert not missing, f"{name} reads internal-optimizer keys {sorted(missing)} no internal manifest declares"


def test_integrator_model_reads_are_declared_by_models():
    reads = _reads("optimizer_integrator.py")
    model_keys = set()
    for sm in ALL_SURROGATE_MODELS:
        model_keys |= set(mf.defaults(sm))
    model_keys |= set(mf.defaults(mf.SURROGATE_SEARCH))
    model_reads = {k for k in reads if not k.startswith("sm_")} - PAGE_KEYS
    missing = model_reads - model_keys
    assert not missing, f"optimizer_integrator reads {sorted(missing)}; no surrogate-model manifest declares them"


# ---------------------------------------------------------------------------

def test_coercion_rules():
    p_int = {"key": "n", "label": "N", "type": "int", "default": 1, "min": 1}
    assert mf.coerce_value(p_int, "10") == 10 and isinstance(mf.coerce_value(p_int, "10"), int)
    with pytest.raises(ValueError, match="below the minimum"):
        mf.coerce_value(p_int, "0")
    with pytest.raises(ValueError, match="not a valid int"):
        mf.coerce_value(p_int, "ten")
    p_f = {"key": "t", "label": "Tol", "type": "float", "default": 1e-5, "min": 0}
    assert mf.coerce_value(p_f, "10e-6") == 1e-5
    p_b = {"key": "b", "label": "B", "type": "bool", "default": True}
    assert mf.coerce_value(p_b, "False") is False and mf.coerce_value(p_b, "true") is True
    p_e = {"key": "k", "label": "K", "type": "enum", "default": "a", "choices": ["a", "b"]}
    with pytest.raises(ValueError, match="one of"):
        mf.coerce_value(p_e, "c")
    p_l = {"key": "w", "label": "W", "type": "float_list", "default": [0.7, 1.5, 0.5]}
    assert mf.coerce_value(p_l, ["0.7", "1.5", "0.5"]) == [0.7, 1.5, 0.5]
    assert mf.coerce_value(p_l, "[0.7, 1.5, 0.5]") == [0.7, 1.5, 0.5]
    with pytest.raises(ValueError, match="expected 3"):
        mf.coerce_value(p_l, [1, 2])


def test_frame_shapes_and_prefix():
    df = mf.to_frame("PSO_PYTHON")
    assert list(df["weights"][0]) == [0.7, 1.5, 0.5] and df["num_particles"][0] == 10
    assert df["optimizer_name"][0] == "PSO_PYTHON"
    sm = mf.to_frame("CAT_SWARM", prefix="sm_")
    assert "sm_seeking_pool" in sm.columns and sm["sm_optimizer_name"][0] == "CAT_SWARM"
    m = mf.to_frame("KRIGING")
    assert m["sm_model_name"][0] == "KRIGING" and m["surrogate_model"][0] == 2 and "k_noise" in m.columns
    # round trip through values_from_frame (what a loaded project does)
    vals = mf.values_from_frame("PSO_PYTHON", df)
    assert vals["weights"] == [0.7, 1.5, 0.5] and vals["time_modulus"] == 3.0


def test_hidden_params_emitted_but_not_shown():
    gs = mf.get("GRID_SWEEP")
    hidden = {p["key"] for p in gs["parameters"] if p.get("hidden")}
    assert hidden == {"search_selection"}
    assert mf.to_frame("GRID_SWEEP")["search_selection"][0] == 1
    assert mf.to_frame("RANDOM_SWEEP")["search_selection"][0] == 2


@pytest.mark.parametrize("name", ALL_OPTIMIZERS)
def test_manifest_defaults_run_in_the_controller(name, repo_root_cwd, seeded_optimizers):
    """Manifest defaults + page keys = a frame the real controller unpacks and steps."""
    from optimizer_harness import build_params
    df = build_params(name, max_iterations=12 if name == c.OPT_BAYESIAN else 50)
    for k, v in mf.defaults(name).items():          # the harness frame must BE the manifest defaults
        if k in ("tolerance", "max_iterations", "num_restarts", "xi"):   # build_params sets these per test
            continue
        cell = df[k][0]
        assert (list(cell) if isinstance(v, list) else cell) == v, (name, k, cell, v)
    _, ctl = make_controller(name, df, himmelblau)
    run_until(ctl, 12 if name == c.OPT_BAYESIAN else 30)
