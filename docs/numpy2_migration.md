# NumPy 2.x / pandas 3.x compatibility notes

Build plan Phase 1. Status (Nov 2026): the test suite passes on
**numpy 2.1.3 + pandas 2.2.3** and **numpy 2.5.3 + pandas 3.0.5**
(Python 3.13). There is no numpy 3; the supported range is `numpy>=2.1,<3`.

## The rule

> No raw `float()` / `int()` / `bool()` / `str()` on a value that might be a
> numpy scalar, a 1-element array, or a dataframe cell, outside
> `src/helper_func/numeric_boundary.py`.

Use `to_scalar`, `to_int`, `to_bool`, `to_str`, `to_1d` from that module.
All 12 optimizer controllers and `optimizer_integrator.py` now extract their
`optimizerParams[...]` values this way (222 sites). The helpers accept plain
scalars, numpy scalars, 0-d arrays, and wrapped `[x]` / `np.array([x])`
cells, which the GUI panels and saved projects both produce.

## What actually changed in numpy 2 that bit this codebase

| Change | Where it mattered | Fix |
|---|---|---|
| `float(arr)` on a non-0-d array raises (was a warning) | `float(optimizerParams[k][0])` when the cell holds `[1.0]` | `to_scalar` |
| scalar `repr` is `np.float64(3.5)` | any `str(list_of_numpy_scalars)` that ends up in a generated HFSS/CST script, or in a JSON file | `to_str` / the `.ancat` JSON encoder converts numpy scalars to Python; golden-file test `tests/golden/` guards the template path |
| pickle of numpy-2 objects is not readable by numpy-1 | project files and optimizer "Export State" were pickles | both are JSON now (`docs/ancat_format.md`) |

A grep of `src/` found **zero** uses of removed APIs (`np.float`, `np.NaN`,
`np.in1d`, `np.core.*`, `copy=False`, ...), and zero chained-assignment
patterns that pandas 3's Copy-on-Write would silently turn into no-ops.

## Latent bugs the new tests exposed (fixed)

These were not numpy-version issues but were hidden by the same silent
`try/except` blocks, and they are why "the optimizers act weird":

1. **Surrogate-assisted runs never used the surrogate.** `fit_model`,
   `model_predict`, `model_get_variance` were commented out in every controller
   but still called from `fit_and_create_surogate`, so the base swarm's
   `minimize_surrogate_model` hit `AttributeError`, logged it, and continued
   without a surrogate. Restored.
2. **Surrogate prediction shape.** The base optimizer hands `model_predict` one
   candidate as a 1-D `(n_dims,)` vector; every surrogate model treats axis 0
   as the *sample* axis, so a 2-D problem produced 2 predictions and the
   internal optimizer failed with `could not broadcast (2,) into (1,)` on every
   step. `model_predict` now promotes to `(1, n_dims)` and flattens the result.
3. **Optimizer state import was a no-op.** `set_import_configuration(import_df)`
   called `self.optimizer.import_swarm()` with no argument in all 12 controllers.
4. `selectOptimizerIntegrator` raised `UnboundLocalError` for an unknown
   optimizer name instead of returning `None`.
5. `page_settings.btnSaveClicked` called `acp.saveProject(pathname)` (wrong
   method / arity) for a project with no directory yet.

Found by the optimizer contract suite (`tests/contract/`, see `docs/testing.md`):

6. **BAYESIAN never configured.** The vendored `bayesian_optimizer.py` reads
   `opt_df['SM_MODEL']` (the approximator object — the standalone repo's
   `main_test.py` passes it) but the controller never put it in `opt_df`.
7. **GRID_SWEEP crashed on numpy 2** (`new_location[i] += resolution` with a
   1-element array). Same one-line `.item()` fix the standalone `sweep_python`
   repo made on 2026-06-06.
8. **Polynomial Chaos Expansion surrogate never fit**: `check_model_approximator`
   tested `PR_DEGREE` instead of `PC_DEGREE` (`UnboundLocalError`, swallowed).
9. **Sweeps as internal optimizer never fit**: `controller_SWEEP.create_internal_optimizer`
   still did `int(sm_model_name)` on what is now a string name.
10. **Chicken 2015 / Quantum had a phantom 13th particle**: first position
    initialised as `rng.random((n_dims, 1))` instead of `(1, n_dims)`, which
    broadcast to an `(n_dims, n_dims)` block. Harmless to plain runs, fatal to
    the surrogate fit (`lstsq: Incompatible dimensions`).
11. **Chicken 2015 panel** never read its weight-min/max/learning-factor fields
    and wrote empty Series for them (NaN weights in the controller).
12. `pso_quantum.export_swarm()` exported `'weughts'`, `import_swarm()` read
    `'weights'` → state import failed. (Standalone repo already fixed.)
13. Cat swarm `mutation_dim` (panel default 2) on a 1-D problem made
    `rng.choice(..., replace=False)` raise; controller now clamps to n_dims.
14. Ten vendored optimizers call `np.seterr(all='raise')` **process-wide at
    import**, so any fp underflow anywhere in AntennaCAT raised. Now
    `under='ignore'`; removing the global call altogether is an upstream
    decision (build plan 3.2).
15. Decision-tree surrogate collapsed multi-output leaves to one scalar and
    mis-detected `np.float32` leaves.

## Not done yet (next steps)

* Re-vendor the **June 2026 standalone optimizer repos** (`pso_python` etc.,
  "updated for numpy 2.x"). Their constructors dropped `useSurrogateModel` /
  `surrogateOptimizer`; the abandoned `pretest_fixes` working copy planned an
  `optimizers/surrogate_support/surrogate_swarm.py` mixin to re-add the
  surrogate hook. The controllers in this tree still target the vendored
  Nov-2025 classes (which have the hooks), so that shim is **not** needed
  until the re-vendoring happens. Build plan §3.2.
* `tests/golden/` only covers the ANSYS design template. Add CST/EMPIRE/FEKO/
  COMSOL fixtures as they become available.
* ~~`antennaCAT_config.py` imports wx~~ Done: nothing outside `src/gui` and
  `src/main.py` imports wx any more (`tests/unit/test_no_wx_in_core.py`
  enforces it). UI from core code goes through `helper_func/ui_hooks.py`;
  `gui/ui_hooks_wx.py` installs the wx implementations at startup.
