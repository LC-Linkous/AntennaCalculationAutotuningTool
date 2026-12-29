##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/optimizers/manifests.py'
#
#   Optimizer / surrogate-model parameter manifests (build plan 3.1).
#   One JSON file per optimizer in src/optimizers/manifests/ and per model
#   in src/optimizers/manifests/surrogate_models/. The manifest is the single
#   description of an optimizer's tunable parameters, consumed by:
#     * the GUI (gui/.../manifest_panels.py renders a panel from it),
#     * the .ancat optimizer_config section (same keys),
#     * the tests (defaults build the GUI-shaped frame every controller reads).
#
#   Parameter schema (each entry of "parameters"):
#     key          column name the controller reads: optimizerParams[key]
#                  (internal-optimizer use prefixes it with "sm_")
#     label        GUI label (omit for hidden constants)
#     type         int | float | bool | enum | float_list
#     default      typed default
#     min, max     optional bounds (int/float; float_list applies per item)
#     choices      enum only
#     item_labels  float_list only: one label per item
#     hidden       true -> emitted with its default, never shown
#     help         tooltip
#
#   No wx in here.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import copy
import json
import logging
import os

import pandas as pd

logger = logging.getLogger(__name__)

MANIFEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manifests")
SM_MANIFEST_DIR = os.path.join(MANIFEST_DIR, "surrogate_models")
TYPES = ("int", "float", "bool", "enum", "float_list")
FAMILIES = ("swarm", "quantum", "glods", "sweep", "bayesian")
SURROGATE_SEARCH = "SURROGATE_SEARCH"


class ManifestError(Exception):
    pass


# ---------------------------------------------------------------------------
# loading + validation
# ---------------------------------------------------------------------------

def _validate(m, path):
    for k in ("name", "display_name", "family", "parameters"):
        if k not in m:
            raise ManifestError(f"{path}: missing '{k}'")
    seen = set()
    for p in m["parameters"]:
        if "key" not in p or "type" not in p or "default" not in p:
            raise ManifestError(f"{path}: parameter needs key/type/default: {p}")
        if p["type"] not in TYPES:
            raise ManifestError(f"{path}: {p['key']}: unknown type {p['type']}")
        if p["key"] in seen:
            raise ManifestError(f"{path}: duplicate key {p['key']}")
        seen.add(p["key"])
        if p["type"] == "enum" and p["default"] not in p.get("choices", []):
            raise ManifestError(f"{path}: {p['key']}: default not in choices")
        if p["type"] == "float_list" and not isinstance(p["default"], list):
            raise ManifestError(f"{path}: {p['key']}: float_list default must be a list")
        if not p.get("hidden") and "label" not in p:
            raise ManifestError(f"{path}: {p['key']}: visible parameter needs a label")
    return m


def _load_dir(d):
    out = {}
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        path = os.path.join(d, fn)
        with open(path, "r", encoding="utf-8") as f:
            m = _validate(json.load(f), path)
        if m["name"] != os.path.splitext(fn)[0]:
            raise ManifestError(f"{path}: file name must equal manifest name {m['name']!r}")
        out[m["name"]] = m
    return out


_cache = {}


def load_all(force=False):
    """{'optimizers': {name: manifest}, 'surrogate_models': {name: manifest}}"""
    if not _cache or force:
        _cache.clear()
        _cache["optimizers"] = _load_dir(MANIFEST_DIR)
        _cache["surrogate_models"] = _load_dir(SM_MANIFEST_DIR)
    return _cache


def optimizers():
    return load_all()["optimizers"]


def surrogate_models():
    return {k: v for k, v in load_all()["surrogate_models"].items() if k != SURROGATE_SEARCH}


def get(name):
    """Optimizer or surrogate-model manifest by name (deep copy)."""
    all_ = load_all()
    m = all_["optimizers"].get(name) or all_["surrogate_models"].get(name)
    if m is None:
        raise KeyError(f"no manifest for {name!r}")
    return copy.deepcopy(m)


def names(family=None, internal_only=False):
    """Optimizer names, optionally filtered by family / can_be_internal, in
    manifest order (which is alphabetical by file; use display order below)."""
    out = []
    for n, m in optimizers().items():
        if family and m["family"] != family:
            continue
        if internal_only and not m.get("can_be_internal"):
            continue
        out.append(n)
    return out


# dropdown order the GUI has always used, per family
DISPLAY_ORDER = {
    "swarm": ["PSO_BASIC", "PSO_PYTHON", "CAT_SWARM", "SAND_CAT_SWARM", "CHICKEN_SWARM", "CHICKEN_2015"],
    "quantum": ["PSO_QUANTUM", "CAT_QUANTUM", "CHICKEN_QUANTUM"],
    "glods": ["MULTIGLODS"],
    "sweep": ["GRID_SWEEP", "RANDOM_SWEEP"],
    "bayesian": ["BAYESIAN"],
    "internal": ["PSO_BASIC", "PSO_PYTHON", "CAT_SWARM", "SAND_CAT_SWARM", "CHICKEN_SWARM", "CHICKEN_2015",
                 "PSO_QUANTUM", "CAT_QUANTUM", "CHICKEN_QUANTUM"],
    "surrogate_model": ["RADIAL_BASIS_FUNC", "GAUSSIAN_PROCESS", "KRIGING", "POLY_REGRESSION",
                        "POLY_CHAOS_REGRESSION", "KNN", "DECISION_TREE_REGRESSION"],
}


def ordered_names(group):
    known = set(optimizers()) | set(surrogate_models())
    return [n for n in DISPLAY_ORDER[group] if n in known]


def display_name(name):
    return get(name)["display_name"]


def name_for_display(display, group=None):
    for n in (ordered_names(group) if group else list(optimizers()) + list(surrogate_models())):
        if get(n)["display_name"] == display:
            return n
    raise KeyError(f"no optimizer with display name {display!r}")


# ---------------------------------------------------------------------------
# values: coercion, defaults, frames
# ---------------------------------------------------------------------------

def coerce_value(p, raw):
    """String/loose value -> typed value per parameter spec. Raises ValueError
    with a user-readable message."""
    t = p["type"]
    label = p.get("label", p["key"])
    try:
        if t == "int":
            v = int(float(raw)) if not isinstance(raw, bool) else int(raw)
            if isinstance(raw, float) and raw != v:
                raise ValueError
        elif t == "float":
            v = float(raw)
        elif t == "bool":
            if isinstance(raw, str):
                if raw.strip().lower() in ("true", "1", "yes", "on"):
                    v = True
                elif raw.strip().lower() in ("false", "0", "no", "off"):
                    v = False
                else:
                    raise ValueError
            else:
                v = bool(raw)
        elif t == "enum":
            v = str(raw)
            if v not in p["choices"]:
                raise ValueError(f"{label}: must be one of {p['choices']}")
        elif t == "float_list":
            if isinstance(raw, str):
                raw = [x for x in raw.replace("[", "").replace("]", "").split(",") if x.strip()]
            v = [float(x) for x in raw]
            if len(v) != len(p["default"]):
                raise ValueError(f"{label}: expected {len(p['default'])} values")
        else:
            raise ValueError(f"{label}: unknown type")
    except ValueError as e:
        if str(e).startswith(label):
            raise
        raise ValueError(f"{label}: {raw!r} is not a valid {t}")
    vals = v if t == "float_list" else [v]
    if t in ("int", "float", "float_list"):
        for x in vals:
            if "min" in p and x < p["min"]:
                raise ValueError(f"{label}: {x} is below the minimum {p['min']}")
            if "max" in p and x > p["max"]:
                raise ValueError(f"{label}: {x} is above the maximum {p['max']}")
    return v


def defaults(name):
    """{key: typed default} for an optimizer or model manifest."""
    return {p["key"]: copy.deepcopy(p["default"]) for p in get(name)["parameters"]}


def coerce_all(name, raw_values):
    """-> (typed {key: value}, [error messages]). Missing keys take defaults."""
    typed, errors = {}, []
    for p in get(name)["parameters"]:
        raw = raw_values.get(p["key"], p["default"])
        try:
            typed[p["key"]] = coerce_value(p, raw)
        except ValueError as e:
            errors.append(str(e))
    return typed, errors


def to_frame(name, values=None, prefix="", include_name=True):
    """One-row DataFrame in the shape the controllers read:
    scalar cells for scalars, list cells for float_list. prefix='sm_' for an
    internal optimizer. include_name adds optimizer_name / sm_optimizer_name
    (or sm_model_name for a surrogate model)."""
    m = get(name)
    vals = defaults(name)
    if values:
        vals.update(values)
    cols = {}
    for p in m["parameters"]:
        v = vals[p["key"]]
        cols[prefix + p["key"]] = [list(v)] if p["type"] == "float_list" else [v]
    if include_name:
        if m["family"] == "surrogate_model":
            cols["sm_model_name"] = [name]
            cols["surrogate_model"] = [m.get("legacy_id", 0)]
        else:
            cols[prefix + "optimizer_name"] = [name]
    return pd.DataFrame(cols)


def values_from_frame(name, df, prefix=""):
    """Inverse of to_frame for a loaded project: {key: value} for the keys
    present in df (missing keys are left out, so the GUI keeps its defaults)."""
    out = {}
    for p in get(name)["parameters"]:
        col = prefix + p["key"]
        if col in df.columns:
            cell = df[col].iloc[0] if hasattr(df[col], "iloc") else df[col][0]
            if p["type"] == "float_list":
                cell = list(cell) if hasattr(cell, "__iter__") and not isinstance(cell, str) else cell
            else:
                try:
                    import numpy as np
                    arr = np.asarray(cell, dtype=object)
                    if arr.ndim and arr.size == 1:
                        cell = arr.reshape(-1)[0]
                except Exception:
                    pass
            out[p["key"]] = cell
    return out
