##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   'src/helper_func/numeric_boundary.py'
#
#   Phase 1 (build plan): the numpy-version boundary layer.
#   ALL coercion of possibly-numpy / possibly-wrapped values into Python
#   scalars or script text goes through here, so numpy 2.x behavior
#   changes are a one-module concern instead of call-site whack-a-mole.
#
#   Motivating live failure (integration test, surrogate pipeline):
#       float(optimizerParams['rbf_epsilon'][0])
#   raises TypeError when the dataframe cell holds a wrapped value like
#   [1.0] or np.array([1.0]) — which GUI panels and saved projects can
#   produce — and numpy 2.x additionally raises on float() of any
#   non-0-d array. to_scalar() accepts scalars, 0-d arrays, and
#   1-element lists/arrays/Series uniformly.
##--------------------------------------------------------------------\

import numpy as np


def to_scalar(x, kind=float):
    """Coerce a scalar-like value to a Python scalar of type `kind`.

    Accepts: Python scalars, numpy scalars, 0-d arrays, and 1-element
    lists / tuples / arrays / pandas Series (nested one level deep, e.g.
    [[1.0]] from a dataframe cell holding a wrapped list).
    Raises ValueError (with the offending value and shape) for anything
    with more than one element — silently taking element 0 of a real
    array would hide data loss."""
    arr = np.asarray(x, dtype=object).ravel()
    while arr.size == 1 and isinstance(arr[0], (list, tuple, np.ndarray)):
        arr = np.asarray(arr[0], dtype=object).ravel()
    if arr.size != 1:
        raise ValueError(
            f"Expected a scalar-like value, got {np.shape(x)}-shaped {x!r}")
    v = arr[0]
    if isinstance(v, np.generic):
        v = v.item()
    return kind(v)


def to_int(x):
    return to_scalar(x, kind=lambda v: int(round(float(v))))


def to_bool(x):
    """bool-safe: handles numpy bools, 0/1 ints, and 'True'/'False' strings
    (dataframe round-trips through CSV can stringify booleans)."""
    arr = np.asarray(x, dtype=object).ravel()
    if arr.size == 1 and isinstance(arr[0], str):
        return arr[0].strip().lower() in ("true", "1", "yes")
    return to_scalar(x, kind=lambda v: bool(v))


def to_str(x, fmt=None):
    """Numpy-safe string for template/script generation: guarantees '3.5',
    never 'np.float64(3.5)' or '[3.5]'. Non-scalar input falls back to
    plain str() (caller wants the sequence rendered)."""
    try:
        v = to_scalar(x, kind=lambda s: s)
    except (ValueError, TypeError):
        return str(x)
    if isinstance(v, np.generic):
        v = v.item()
    return format(v, fmt) if fmt else str(v)


def to_1d(x, dtype=float):
    """Flatten scalar-or-sequence to a 1-D numpy array of `dtype`
    (bounds, targets, weight lists)."""
    return np.atleast_1d(np.asarray(x, dtype=dtype)).ravel()
