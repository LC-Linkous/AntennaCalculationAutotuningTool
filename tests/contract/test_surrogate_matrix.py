##--------------------------------------------------------------------\
#   'tests/contract/test_surrogate_matrix.py'
#   Surrogate-assisted optimization through the real controllers:
#     base optimizer x surrogate model x internal optimizer.
#   Asserts the surrogate is actually fit and used (not silently disabled),
#   that no errors are logged, and that the run still converges.
#
#   The full 12 x 7 x 12 cube is ~1000 runs; CI runs the three faces of it
#   (vary one axis at a time around PSO_PYTHON / RBF / PSO_BASIC), which
#   catches every per-model, per-internal and per-base code path.
##--------------------------------------------------------------------\

import logging

import numpy as np
import pytest

import project.config.antennaCAT_config as c
from optimizer_harness import (
    ALL_SURROGATE_MODELS, INTERNAL_OPTIMIZERS, SURROGATE_CAPABLE,
    ErrorRecorder, best_value, build_params, himmelblau, make_controller, run_until,
)

# Base optimizers whose VENDORED class has no surrogate hook (minimize_surrogate_model):
# use_surrogate_bool=True must be a graceful no-op for them.
BASE_WITHOUT_SURROGATE_HOOK = {c.OPT_MULTI_GLODS, c.OPT_GRID_SWEEP, c.OPT_RANDOM_SWEEP}
BASE_WITH_HOOK = [b for b in SURROGATE_CAPABLE if b not in BASE_WITHOUT_SURROGATE_HOOK]


@pytest.fixture
def errors():
    rec = ErrorRecorder()
    root = logging.getLogger()
    root.addHandler(rec)
    yield rec
    root.removeHandler(rec)


def _instrument_fit(ctl):
    fits = []
    orig = ctl.fit_model

    def fit(x, y):
        fits.append((np.shape(x), np.shape(y)))
        return orig(x, y)
    ctl.fit_model = fit
    return fits


def _run_surrogate(base, model, internal, errors, max_iterations=150):
    params = build_params(base, surrogate_model=model, internal_optimizer=internal,
                          max_iterations=max_iterations, sm_max_iterations=60)
    integ, ctl = make_controller(base, params, himmelblau)
    assert ctl.useSurrogateModel is True, \
        f"surrogate silently disabled: {integ.parent.status[-4:]}"
    assert ctl.sm_approx is not None and ctl.sm_opt is not None
    fits = _instrument_fit(ctl)
    run_until(ctl, 800)
    assert fits, "surrogate was configured but never fit"
    for xs, ys in fits:
        assert xs[0] == ys[0], f"fit got {xs[0]} positions but {ys[0]} fitness rows"
    assert not errors.messages(), f"errors during surrogate run: {errors.messages()[:3]}"
    return ctl


@pytest.mark.parametrize("model", ALL_SURROGATE_MODELS)
def test_every_surrogate_model_fits_and_runs(model, repo_root_cwd, seeded_optimizers, errors):
    ctl = _run_surrogate(c.OPT_PSO_PYTHON, model, c.OPT_PSO_PYTHON, errors)
    assert type(ctl.sm_approx).__name__ in {
        "RBFNetwork", "GaussianProcess", "Kriging", "PolynomialRegression",
        "PolynomialChaosExpansion", "KNNRegression", "DecisionTreeRegression",
    }, type(ctl.sm_approx).__name__
    assert np.isfinite(best_value(ctl))


@pytest.mark.parametrize("internal", INTERNAL_OPTIMIZERS)
def test_every_internal_optimizer_solves_the_surrogate(internal, repo_root_cwd, seeded_optimizers, errors):
    ctl = _run_surrogate(c.OPT_PSO_PYTHON, c.SM_RADIAL_BASIS_FUNC, internal, errors)
    assert best_value(ctl) < 10.0


@pytest.mark.parametrize("base", BASE_WITH_HOOK)
def test_every_base_optimizer_uses_the_surrogate(base, repo_root_cwd, seeded_optimizers, errors):
    ctl = _run_surrogate(base, c.SM_RADIAL_BASIS_FUNC, c.OPT_PSO_BASIC, errors)
    assert best_value(ctl) < 10.0


@pytest.mark.parametrize("base", sorted(BASE_WITHOUT_SURROGATE_HOOK))
def test_bases_without_hook_ignore_surrogate_gracefully(base, repo_root_cwd, seeded_optimizers, errors):
    """These vendored classes have no minimize_surrogate_model; turning the
    surrogate on must not break the plain run. (Adding the hook upstream would
    make this test's 'fits == []' assertion fail -- then move the optimizer to
    BASE_WITH_HOOK.)"""
    params = build_params(base, surrogate_model=c.SM_RADIAL_BASIS_FUNC,
                          internal_optimizer=c.OPT_PSO_BASIC, max_iterations=100)
    _, ctl = make_controller(base, params, himmelblau)
    fits = _instrument_fit(ctl)
    run_until(ctl, 400)
    assert fits == []
    assert np.isfinite(best_value(ctl))
    assert not errors.messages()


def test_bayesian_refuses_internal_surrogate(repo_root_cwd, seeded_optimizers, errors):
    params = build_params(c.OPT_BAYESIAN, max_iterations=6)
    params["use_surrogate_bool"] = [True]
    params["sm_optimizer_name"] = [c.OPT_PSO_BASIC]
    _, ctl = make_controller(c.OPT_BAYESIAN, params, himmelblau)
    assert ctl.useSurrogateModel is False
    run_until(ctl, 6)
    assert not errors.messages()


def test_surrogate_state_export_excludes_runtime_objects(repo_root_cwd, seeded_optimizers, errors):
    from project import ancat_format as af
    ctl = _run_surrogate(c.OPT_PSO_PYTHON, c.SM_GAUSSIAN_PROCESS, c.OPT_CAT_SWARM, errors, max_iterations=60)
    state = ctl.get_export_configuration()
    text = af.dumps(state)      # TypeError if the surrogate/parent leaked in
    assert "GaussianProcess" not in text
    back = af.loads(text)
    _, ctl2 = make_controller(c.OPT_PSO_PYTHON, build_params(c.OPT_PSO_PYTHON), himmelblau)
    ctl2.set_import_configuration(back)
    np.testing.assert_allclose(np.ravel(ctl2.get_optimized_outs()), np.ravel(ctl.get_optimized_outs()))
