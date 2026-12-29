##--------------------------------------------------------------------\
#   'tests/unit/test_surrogate_models.py'
#   Shape/interface contract for every surrogate approximator in
#   src/optimizers/surrogate_models/, as consumed by the controllers'
#   fit_model / model_predict / model_get_variance:
#       fit(X (n, d), Y (n, k))
#       predict(X (m, d), k) -> (values with m*k elements, noErrors)
#       calculate_variance() -> array-like, same length as last prediction
#   Also pins the regression the controllers hit: a single (1, d) row must
#   yield exactly k values, and must not be confused with d samples.
##--------------------------------------------------------------------\

import numpy as np
import pytest

from optimizers.surrogate_models.KNN_regression import KNNRegression
from optimizers.surrogate_models.RBF_network import RBFNetwork
from optimizers.surrogate_models.decision_tree_regression import DecisionTreeRegression
from optimizers.surrogate_models.gaussian_process import GaussianProcess
from optimizers.surrogate_models.kriging_regression import Kriging
from optimizers.surrogate_models.polynomial_chaos_expansion import PolynomialChaosExpansion
from optimizers.surrogate_models.polynomial_regression import PolynomialRegression

MODELS = {
    "RBFNetwork": lambda: RBFNetwork(kernel="gaussian", epsilon=1.0),
    "GaussianProcess": lambda: GaussianProcess(length_scale=1.0, noise=1e-10),
    "Kriging": lambda: Kriging(length_scale=1.0, noise=1e-10),
    "PolynomialRegression": lambda: PolynomialRegression(degree=3),
    "PolynomialChaosExpansion": lambda: PolynomialChaosExpansion(degree=3),
    "KNNRegression": lambda: KNNRegression(n_neighbors=3, weights="uniform"),
    "DecisionTreeRegression": lambda: DecisionTreeRegression(max_depth=4),
}


def _data(n=12, d=2, k=1, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.uniform(-5, 5, size=(n, d))
    Y = np.column_stack([((X[:, 0] ** 2 + X[:, 1] - 11) ** 2 + (X[:, 0] + X[:, 1] ** 2 - 7) ** 2)
                         for _ in range(k)])
    return X, Y


@pytest.mark.parametrize("name", sorted(MODELS))
@pytest.mark.parametrize("k", [1, 2])
def test_fit_predict_shapes(name, k):
    model = MODELS[name]()
    X, Y = _data(k=k)
    model.fit(X, Y)
    Xq = X[:3]
    pred, ok = model.predict(Xq, k)
    assert ok
    pred = np.asarray(pred, dtype=float)
    assert pred.size == 3 * k, f"{name}: predicted {pred.shape} for 3 queries x {k} outputs"
    var = np.asarray(model.calculate_variance(), dtype=float)
    assert var.size in (3, 3 * k), f"{name}: variance {var.shape}"


@pytest.mark.parametrize("name", sorted(MODELS))
def test_single_query_row_is_one_sample(name):
    """The controllers pass ONE candidate as a (1, d) row. A d-dimensional
    problem must produce 1 prediction, not d (the bug fixed in model_predict)."""
    model = MODELS[name]()
    X, Y = _data(d=3)
    model.fit(X, Y)
    pred, ok = model.predict(X[:1], 1)
    assert ok
    assert np.asarray(pred, dtype=float).size == 1, f"{name}: {np.shape(pred)}"


@pytest.mark.parametrize("name", sorted(MODELS))
def test_interpolates_training_points_reasonably(name):
    """Not an accuracy benchmark: predictions at training points must be
    finite and correlate with the truth (sign of a working fit)."""
    model = MODELS[name]()
    X, Y = _data(n=25)
    model.fit(X, Y)
    pred, ok = model.predict(X, 1)
    pred = np.asarray(pred, dtype=float).reshape(-1)
    assert ok and np.all(np.isfinite(pred))
    r = np.corrcoef(pred, Y[:, 0])[0, 1]
    assert r > 0.5, f"{name}: correlation with training targets only {r:.2f}"


@pytest.mark.parametrize("name", sorted(MODELS))
def test_check_configuration_contract(name):
    model = MODELS[name]()
    args = (1, "gaussian") if name == "RBFNetwork" else (1,)
    out = model._check_configuration(*args)
    assert isinstance(out, tuple) and len(out) == 2
    noError, msg = out
    assert isinstance(noError, (bool, np.bool_))
    assert isinstance(msg, str)


@pytest.mark.parametrize("name", sorted(MODELS))
def test_numpy_input_types_do_not_matter(name):
    """float32 / int / list inputs behave like float64 arrays (numpy-2 promotion)."""
    model = MODELS[name]()
    X, Y = _data()
    model.fit(X.astype(np.float32), Y.astype(np.float32))
    p1, ok1 = model.predict(X[:2].tolist() if name != "RBFNetwork" else np.asarray(X[:2]), 1)
    assert ok1
    assert np.all(np.isfinite(np.asarray(p1, dtype=float)))
