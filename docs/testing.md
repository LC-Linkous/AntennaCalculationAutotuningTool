# Testing AntennaCAT

```
uv sync --group dev                         # locked env + pytest/ruff/pre-commit
uv run pytest                               # whole suite, ~25 s without GUI
uv run pytest tests/contract                # optimizer controllers only
uv run pytest -m "not slow"                 # CI default
uv run pytest tests/golden --update-golden  # regenerate template golden files on purpose
uv run pytest tests/integration/test_headless_e2e.py   # new -> run -> save -> reopen -> resume, no GUI
```
(`pip install -r requirements.txt pytest` + plain `pytest` works too; wxPython is
optional for the suite, it is stubbed when missing.)

`tests/conftest.py` puts `src/` and `tests/` on `sys.path`, installs a `wx`
stub when wxPython is not importable (so the nine non-GUI modules that import
`wx` still load), and provides the `seeded_optimizers` fixture that makes the
vendored optimizers deterministic (they construct an unseeded `MT19937()`).

## Layout

| Dir | What it pins |
|---|---|
| `tests/unit/` | `numeric_boundary`, `.ancat` format + save/open drivers, config dict round trips, surrogate model shapes, import smoke |
| `tests/golden/` | byte-for-byte template generation (ANSYS; add other simulators as fixtures arrive) |
| `tests/baseline/` | pre-overhaul behaviour of the raw vendored swarm classes |
| `tests/contract/` | **the optimizer controller contract** — every optimizer through the real `OptimizerIntegrator` with GUI-shaped parameter frames |
| `tests/integration/` | surrogate pipeline, project checkpoint → resume, and the **headless end-to-end** (`test_headless_e2e.py`): real integrator loop pumped without wx against `tests/headless/mock_simulator.py`, which writes ANSYS-format CSVs that the real `data_processing` parses |

## The optimizer harness (`tests/optimizer_harness.py`)

`build_params(name, problem, ...)` produces the exact `optimizerParams`
DataFrame the GUI hands the integrator: one row, list-valued cells for
bounds/targets/weights, `sm_*` section when a surrogate is requested. The
per-optimizer defaults in `PANEL_DEFAULTS` / `SURROGATE_MODEL_DEFAULTS` mirror
the `__init__` defaults of the wx panels — **if you add or rename a panel
field, update them here**; `test_catalogue_matches_panel_defaults` and the
unpack tests will point at the controller that stopped working.

`make_controller(name, params, func)` = `integrator.setOptimizer(name)` +
`unpackOptimizerParameters(params, func)`, i.e. what `firstRun()` does, with an
analytic objective (`himmelblau`, `sphere_2out`, `one_dim`) in place of a
simulation.

## What the contract asserts, per optimizer

1. integrator resolves the name; controller exposes the uniform surface
   (`step`, `callObjective`, `checkOptimizerComplete`, `get_*`,
   `get_export_configuration`, `set_import_configuration`, `fit_model`, ...)
2. unpacks a GUI-shaped frame, a frame whose scalar cells are wrapped
   (`[x]` / `np.array([x])`, the saved-project shape), and a frame that went
   through the `.ancat` JSON codec
3. runs with **no logged errors** (most optimizer failures are logged and
   swallowed, so `ErrorRecorder` is the real assertion)
4. seeded convergence on Himmelblau / 1-D / 2-output stays inside loose bounds
   (regression net, not a benchmark — see the note in the test)
5. state export → JSON → import into a fresh controller preserves best
   solution/outputs and the controller keeps stepping

`test_surrogate_matrix.py` runs the three faces of base × model × internal
optimizer and asserts the surrogate is really fit and used (not silently
disabled by a swallowed exception), with position/fitness row counts matching.

## Known gaps recorded as `xfail(strict=True)`

| Optimizer | Gap |
|---|---|
| BAYESIAN, GRID_SWEEP, RANDOM_SWEEP | vendored `export_configuration()` is a stub returning `{}` → no checkpoint/resume |
| MULTIGLODS | `export_configuration()` returns live objects (`ctl` holds `obj_func`/parent) → not JSON-safe; Save skips the checkpoint with a warning |
| MULTIGLODS, GRID_SWEEP, RANDOM_SWEEP | vendored classes have no surrogate hook (`minimize_surrogate_model`); `use_surrogate_bool=True` is a graceful no-op |

When an upstream repo closes one of these, the strict xfail fails and the
marker gets removed — that is the intended signal.

## Observations the tests surfaced but do not enforce

* `PSO_PYTHON` with the panel default `time_modulus = 3` stalls on ~1 in 4
  seeds (best ≈ 3 on Himmelblau after 3000 iterations); `0.65` converges on
  nearly all. Worth revisiting the panel default.
* Chicken swarm variants with panel defaults frequently stall at f ≈ 8 on
  Himmelblau; cat swarm variants need > 6000 step calls to finish.
* MULTIGLODS handles the 2-output problem poorly (norm ≈ 9) — plumbing is
  what the test checks.

## UI hooks and the wx boundary

Nothing outside `src/gui/` and `src/main.py` imports wx (`test_no_wx_in_core.py`
fails CI otherwise). Core code that needs the user calls
`helper_func.ui_hooks` — `schedule`, `message`, `ask_yes_no`, `ask_open_file`,
`ask_save_file`. Defaults are headless-safe (questions answer `None`, messages
log, `schedule` uses a `threading.Timer`); `gui/ui_hooks_wx.py` swaps in wx at
startup. In a test, `ui_hooks.install(ask_yes_no=lambda *a: True)` scripts an
answer, and `ui_hooks.reset()` restores defaults.

Simulator subprocesses are managed by `simulation_integrator/process_runner.py`
(`SimulatorProcess`, `BatchRunner`) with an injectable `popen`, so the five
`simIntegrator_*` classes are unit-testable without any EM software
(`test_process_runner.py`, `test_sim_integrators_headless.py`).

## Threading model (Phase 4.3)

`helper_func/worker.py::SerialWorker` runs queued jobs one at a time on a daemon
thread. The shared `"simulation"` worker hosts the optimizer loop, batch runs,
one-shot launches and kills, so the integrator state machine stays
single-threaded and the UI stays responsive during the ANSYS startup grace.
`OptimizerIntegrator.run()/pause()/stop()/killSimulation()` are UI-thread entry
points that set flags and post work; `loop()` iterations execute on the worker.
Headless drivers override `integrator.schedule` (tests/headless) and run
synchronously; `test_optimizer_loop_runs_on_worker_thread` exercises the real
worker path including pause/resume from the caller thread.
