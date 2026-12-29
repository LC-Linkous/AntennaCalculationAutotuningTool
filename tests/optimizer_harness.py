##--------------------------------------------------------------------\
#   'tests/optimizer_harness.py'
#   Shared harness for driving every optimizer CONTROLLER exactly the way
#   the GUI does -- through the real OptimizerIntegrator, with a GUI-shaped
#   optimizerParams DataFrame -- but with an analytic objective in place of
#   an EM simulation.
#
#   The parameter defaults below mirror the __init__ defaults of the wx
#   panels under src/gui/page_optimizer/.../optimizer_panels/ (as of Nov
#   2026). If a panel gains/renames a key, update PANEL_DEFAULTS here; the
#   contract tests will tell you which controller stopped unpacking.
#
#   Nothing in here imports wx (the conftest stub covers the modules that do).
##--------------------------------------------------------------------\

import logging

import numpy as np
import pandas as pd

import project.config.antennaCAT_config as c
from optimizers.optimizer_integrator import OptimizerIntegrator

# ---------------------------------------------------------------------------
# optimizer catalogue
# ---------------------------------------------------------------------------

ALL_OPTIMIZERS = [
    c.OPT_PSO_BASIC, c.OPT_PSO_PYTHON, c.OPT_PSO_QUANTUM,
    c.OPT_CAT_SWARM, c.OPT_SAND_CAT_SWARM, c.OPT_CAT_QUANTUM,
    c.OPT_CHICKEN_SWARM, c.OPT_CHICKEN_2015, c.OPT_CHICKEN_QUANTUM,
    c.OPT_MULTI_GLODS, c.OPT_BAYESIAN,
    c.OPT_GRID_SWEEP, c.OPT_RANDOM_SWEEP,
]

# Optimizers that can serve as the INTERNAL optimizer solving a surrogate
# model (anything with create_internal_optimizer that the GUI offers).
INTERNAL_OPTIMIZERS = [
    c.OPT_PSO_BASIC, c.OPT_PSO_PYTHON, c.OPT_PSO_QUANTUM,
    c.OPT_CAT_SWARM, c.OPT_SAND_CAT_SWARM, c.OPT_CAT_QUANTUM,
    c.OPT_CHICKEN_SWARM, c.OPT_CHICKEN_2015, c.OPT_CHICKEN_QUANTUM,
    c.OPT_MULTI_GLODS, c.OPT_GRID_SWEEP, c.OPT_RANDOM_SWEEP,
]

# Base optimizers that accept a surrogate (BAYESIAN refuses one by design).
SURROGATE_CAPABLE = [o for o in ALL_OPTIMIZERS if o != c.OPT_BAYESIAN]

ALL_SURROGATE_MODELS = [
    c.SM_RADIAL_BASIS_FUNC, c.SM_GAUSSIAN_PROCESS, c.SM_KRIGING,
    c.SM_POLY_REGRESSION, c.SM_POLY_CHAOS_REGRESSION, c.SM_KNN,
    c.SM_DECISION_TREE_REGRESSION,
]

# Optimizers whose convergence on Himmelblau within the default step budget is
# a reliable regression signal. Sweeps and Bayesian are excluded on purpose:
# sweeps sample a grid/random set (no convergence notion) and Bayesian with a
# handful of restarts is slow and noisy.
CONVERGING_OPTIMIZERS = [
    c.OPT_PSO_BASIC, c.OPT_PSO_PYTHON, c.OPT_PSO_QUANTUM,
    c.OPT_CAT_SWARM, c.OPT_SAND_CAT_SWARM, c.OPT_CAT_QUANTUM,
    c.OPT_CHICKEN_SWARM, c.OPT_CHICKEN_2015, c.OPT_CHICKEN_QUANTUM,
    c.OPT_MULTI_GLODS,
]

# ---------------------------------------------------------------------------
# GUI panel defaults, per optimizer (base-optimizer keys, no 'sm_' prefix)
# ---------------------------------------------------------------------------

_PSO_COMMON = {"num_particles": 10, "weights": [[0.7, 1.5, 0.5]], "velocity_limit": 0.3}
_CAT_COMMON = {"num_particles": 5, "weights": 2, "velocity_limit": 1.5, "mixture_ratio": 0.02,
               "seeking_pool": 5, "seeking_range": 0.45, "mutation_dim": 2, "self_position": True}
_CHICKEN_COMMON = {"rooster_number": 2, "hen_number": 3, "mother_number": 2, "chick_number": 5,
                   "generation": 70}

PANEL_DEFAULTS = {
    c.OPT_PSO_BASIC:      {**_PSO_COMMON},
    c.OPT_PSO_PYTHON:     {**_PSO_COMMON, "time_modulus": 3},
    c.OPT_PSO_QUANTUM:    {"num_particles": 10, "weights": [[0.7, 1.5, 0.5]], "beta": 0.5},
    c.OPT_CAT_SWARM:      {**_CAT_COMMON},
    c.OPT_CAT_QUANTUM:    {**_CAT_COMMON, "beta": 0.5},
    c.OPT_SAND_CAT_SWARM: {"num_particles": 5, "weights": [[0.7, 1.5, 0.5]]},
    c.OPT_CHICKEN_SWARM:  {**_CHICKEN_COMMON},
    c.OPT_CHICKEN_2015:   {**_CHICKEN_COMMON, "weight_min": 0.4, "weight_max": 0.9, "c_factor": 0.4},
    c.OPT_CHICKEN_QUANTUM: {**_CHICKEN_COMMON, "beta": 0.5, "quantum_roosters": True},
    c.OPT_MULTI_GLODS:    {"beta": 0.9, "gamma": [1.1], "search_frequency": 2, "rad_tolerance": 1e-4},
    c.OPT_BAYESIAN:       {"init_samples": 2, "xi": [0.01], "num_restarts": 3, "surrogate_model": 1},
    c.OPT_GRID_SWEEP:     {"num_particles": 2, "search_selection": 1, "min_res": [0.1], "max_res": 1.1},
    c.OPT_RANDOM_SWEEP:   {"num_particles": 2, "search_selection": 2, "min_res": [0.1], "max_res": 1.1},
}

# surrogate-model panel defaults (shared keys + model-specific)
_SM_COMMON = {"init_samples": 1, "xi": [0.01], "num_restarts": 3}
SURROGATE_MODEL_DEFAULTS = {
    c.SM_RADIAL_BASIS_FUNC:        {**_SM_COMMON, "rbf_kernel": "gaussian", "rbf_epsilon": 1.0},
    c.SM_GAUSSIAN_PROCESS:         {**_SM_COMMON, "gp_noise": 1e-10, "gp_length_scale": 1.0},
    c.SM_KRIGING:                  {**_SM_COMMON, "init_samples": 2, "k_noise": 1e-10, "k_length_scale": 1.0},
    c.SM_POLY_REGRESSION:          {**_SM_COMMON, "pr_degree": 5},
    c.SM_POLY_CHAOS_REGRESSION:    {**_SM_COMMON, "pc_degree": 5},
    c.SM_KNN:                      {**_SM_COMMON, "knn_n_neighbors": 3, "knn_weights": "uniform"},
    c.SM_DECISION_TREE_REGRESSION: {**_SM_COMMON, "dtr_max_depth": 5},
}

# ---------------------------------------------------------------------------
# analytic problems (AntennaCAT objective convention: f(X, NO_OF_OUTS) -> (Flist, noError))
# ---------------------------------------------------------------------------

def himmelblau(X, NO_OF_OUTS=1):
    try:
        F = (X[0] ** 2 + X[1] - 11) ** 2 + (X[0] + X[1] ** 2 - 7) ** 2
        return [F], True
    except Exception:
        return [np.inf], False


def sphere_2out(X, NO_OF_OUTS=2):
    """Two outputs: [x^2, y^2]; optimum (0,0) -> [0,0]. Exercises multi-output plumbing."""
    try:
        return [X[0] ** 2, X[1] ** 2], True
    except Exception:
        return [np.inf, np.inf], False


def one_dim(X, NO_OF_OUTS=1):
    """(x-1.5)^2 on [-5, 5]; optimum 1.5 -> 0."""
    try:
        return [(X[0] - 1.5) ** 2], True
    except Exception:
        return [np.inf], False


PROBLEMS = {
    "himmelblau": dict(func=himmelblau, lb=[-5.0, -5.0], ub=[5.0, 5.0], targets=[0.0],
                       metrics=["F"], best=0.0),
    "sphere_2out": dict(func=sphere_2out, lb=[-3.0, -3.0], ub=[3.0, 3.0], targets=[0.0, 0.0],
                        metrics=["F1", "F2"], best=0.0),
    "one_dim": dict(func=one_dim, lb=[-5.0], ub=[5.0], targets=[0.0], metrics=["F"], best=0.0),
}

# ---------------------------------------------------------------------------
# building the GUI-shaped dataframe
# ---------------------------------------------------------------------------

def _wrap(v):
    """page_optimizer / panels wrap every value as a 1-row Series; list-valued
    cells are wrapped one level deeper ([[...]]) so the cell IS the list."""
    if isinstance(v, list):
        return [v] if (len(v) == 0 or not isinstance(v[0], list)) else v
    return [v]


def build_params(name, problem="himmelblau", *, tolerance=1e-6, max_iterations=400,
                 boundary=1, numerical_precision=4,
                 surrogate_model=None, internal_optimizer=None,
                 sm_max_iterations=150, sm_tolerance=1e-4, overrides=None):
    """A full optimizerParams DataFrame as the GUI would hand the integrator.

    surrogate_model + internal_optimizer: add the sm_* section for a
    surrogate-assisted run (use_surrogate_bool=True)."""
    prob = PROBLEMS[problem]
    base = dict(PANEL_DEFAULTS[name])
    base.update({
        "optimizer_name": name,
        "tolerance": tolerance, "max_iterations": max_iterations, "boundary": boundary,
        "lower_bounds": [list(prob["lb"])], "upper_bounds": [list(prob["ub"])],
        "target_values": [list(prob["targets"])],
        "target_threshold": [["="] * len(prob["targets"])],
        "target_metrics": [list(prob["metrics"])],
        "num_output": len(prob["targets"]),
        "numerical_precision": numerical_precision,
        "use_surrogate_bool": surrogate_model is not None,
    })
    if name == c.OPT_BAYESIAN:
        # Bayesian is itself model-based: it needs a model section even without a 'surrogate'
        sm = surrogate_model or c.SM_GAUSSIAN_PROCESS
        base.update(SURROGATE_MODEL_DEFAULTS[sm])
        base["sm_model_name"] = sm
        base["use_surrogate_bool"] = False

    if surrogate_model is not None and name != c.OPT_BAYESIAN:
        internal = internal_optimizer or c.OPT_PSO_PYTHON
        base.update(SURROGATE_MODEL_DEFAULTS[surrogate_model])
        base["sm_model_name"] = surrogate_model
        base["sm_optimizer_name"] = internal
        base["sm_init_samples"] = SURROGATE_MODEL_DEFAULTS[surrogate_model]["init_samples"]
        base["sm_max_iterations"] = sm_max_iterations
        base["sm_tolerance"] = sm_tolerance
        base["sm_boundary"] = boundary
        for k, v in PANEL_DEFAULTS[internal].items():
            base["sm_" + k] = v
        base["sm_surrogate_model"] = 0

    if overrides:
        base.update(overrides)
    return pd.DataFrame({k: _wrap(v) for k, v in base.items()})


def wrap_every_cell(df):
    """The shape a frame can take after a save/load round trip or a sloppy
    panel: every scalar cell becomes [x] / np.array([x])."""
    out = {}
    for i, col in enumerate(df.columns):
        v = df[col][0]
        if isinstance(v, (list, np.ndarray, str, bool, np.bool_)):
            out[col] = [v]
        else:
            out[col] = [[v]] if i % 2 else [np.array([v])]
    return pd.DataFrame(out)


# ---------------------------------------------------------------------------
# driving a controller
# ---------------------------------------------------------------------------

class FakeGuiParent:
    def __init__(self):
        self.status = []
    def updateStatusText(self, t):
        self.status.append(str(t))


def make_integrator():
    return OptimizerIntegrator(FakeGuiParent(), DC=None, PC=None, SO=None)


def make_controller(name, params, func):
    """(integrator, controller) configured exactly like firstRun() does."""
    integ = make_integrator()
    ctl = integ.setOptimizer(name)
    assert ctl is not None, f"integrator does not know optimizer {name!r}"
    integ.OO = ctl
    ctl.unpackOptimizerParameters(params, func)
    return integ, ctl


def run_until(ctl, max_steps):
    steps = 0
    while not ctl.checkOptimizerComplete() and steps < max_steps:
        ctl.step()
        ctl.callObjective()
        steps += 1
    return steps


def best_value(ctl):
    return float(np.linalg.norm(np.ravel(ctl.get_optimized_outs())))


UNIFORM_SURFACE = (
    "unpackOptimizerParameters", "step", "callObjective", "checkOptimizerComplete",
    "get_convergence_data", "get_optimized_soln", "get_optimized_outs",
    "get_export_configuration", "set_import_configuration",
    "fit_model", "model_predict", "model_get_variance", "fit_and_create_surogate",
)


class ErrorRecorder(logging.Handler):
    """Collects ERROR records so a test can assert the optimizer path ran clean
    (most optimizer failures are logged-and-swallowed, not raised)."""
    def __init__(self):
        super().__init__(level=logging.ERROR)
        self.records = []
    def emit(self, record):
        self.records.append(record)
    def messages(self):
        return [r.getMessage() for r in self.records]


# ---------------------------------------------------------------------------
# determinism: the vendored optimizers construct an unseeded MT19937() in
# __init__. Point every optimizer module's MT19937 name at a seeded factory
# so contract tests are repeatable. (Build plan 3.2.3 adds a real seed param.)
# ---------------------------------------------------------------------------

def seed_all_optimizers(monkeypatch, seed=20261106):
    import importlib
    import pkgutil
    import sys

    import optimizers as _opt_pkg
    # make sure every vendored module is imported, then patch
    for m in pkgutil.walk_packages(_opt_pkg.__path__, "optimizers."):
        try:
            importlib.import_module(m.name)
        except Exception:
            pass
    counter = {"n": 0}

    def factory(*args, **kwargs):
        counter["n"] += 1
        return np.random.MT19937(seed + counter["n"])

    for name, mod in list(sys.modules.items()):
        if name.startswith("optimizers.") and hasattr(mod, "MT19937"):
            monkeypatch.setattr(mod, "MT19937", factory)
    monkeypatch.setattr(np.random, "random", np.random.default_rng(seed).random)  # multiglods seeds from np.random.random()
