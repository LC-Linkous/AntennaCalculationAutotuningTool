# Optimizer parameter manifests (schema-driven panels)

Build plan 3.1. Since December 2026 the per-optimizer wx panels are **generated**
from JSON manifests instead of hand-written. One manifest describes an
optimizer's tunable parameters once, and that description drives:

| consumer | file |
|---|---|
| the GUI panel (labels, field types, defaults, bounds, tooltips) | `src/gui/page_optimizer/notebook_optimizer/optimizer_panels/manifest_panels.py` |
| the `optimizerParams` frame handed to the controller | `optimizers/manifests.py::to_frame` |
| project load (filling fields from a saved `.ancat`) | `manifest_panels.apply_loaded_params` |
| the test harness defaults | `tests/optimizer_harness.py` |
| the key-agreement tests against the controllers | `tests/unit/test_manifests.py` |

## Files

```
src/optimizers/manifests/<NAME>.json                    13 optimizers (NAME == the c.OPT_* value)
src/optimizers/manifests/surrogate_models/<SM>.json     7 models (SM == the c.SM_* value)
src/optimizers/manifests/surrogate_models/SURROGATE_SEARCH.json   init_samples, xi, num_restarts, tolerance, max_iterations
```

## Manifest format

```json
{
  "schema_version": 1,
  "name": "PSO_PYTHON",
  "display_name": "PSO_time_modulation",      // dropdown text (unchanged from the old GUI)
  "family": "swarm",                          // swarm | quantum | glods | sweep | bayesian
  "supports_surrogate": true,
  "can_be_internal": true,
  "parameters": [
    {"key": "num_particles", "label": "No. of Particles", "type": "int",   "default": 10, "min": 1},
    {"key": "weights", "label": "Weights", "type": "float_list", "default": [0.7, 1.5, 0.5],
     "item_labels": ["Curr Vel Weight", "Local Min Weight", "Global Min Weight"]},
    {"key": "time_modulus", "label": "Time Step Modifier", "type": "float", "default": 3.0, "help": "..."},
    {"key": "search_selection", "type": "int", "default": 1, "hidden": true}     // emitted, never shown
  ]
}
```

`key` is the column the controller reads (`optimizerParams[key]`); when the
optimizer is used as the *internal* optimizer of a surrogate run the GUI emits
the same keys with an `sm_` prefix. Types: `int`, `float`, `bool`, `enum`
(needs `choices`), `float_list` (needs a list default, optional `item_labels`).
`min`/`max` are enforced at input time with a highlighted field and a message
naming the field.

Surrogate-model manifests hold only the model's own parameters plus
`legacy_id` (the old integer `surrogate_model` column) and `min_init_samples`
(Kriging needs 2). The GUI pairs each with the shared `SURROGATE_SEARCH` group,
so the emitted columns are exactly what the old `bayesian_settings_panels`
produced.

## Adding or changing a parameter

1. Edit the manifest. That is the whole GUI change.
2. Read the key in the controller.
3. Run `pytest tests/unit/test_manifests.py`: it fails if the controller reads a
   key the manifest lacks, **or** the manifest declares a key no controller
   reads (a field nobody uses — the Chicken-2015 bug class).
4. On Windows (or CI's `tests-gui` job) `pytest tests/gui_render -m gui` builds
   every panel, round-trips values, and writes `artifacts/panels/*.png` for a
   visual check. CI uploads them as the `panel-screenshots` artifact.

## Adding an optimizer (GUI side)

Drop `<NAME>.json` in `src/optimizers/manifests/`, add the name to the right
list in `manifests.DISPLAY_ORDER`, and the family page's dropdown and panel
exist. No wx code. (The controller/integrator registration is build plan 3.1's
registry step, not done yet.)

## What was deleted

`swarm_settings_panels/`, `quantum_settings_panels/`, `glods_settings_panels/`,
`sweep_settings_panels/`, `bayesian_settings_panels/` (20 files, ~3,000 lines)
and the `TuningPage`/`SettingsNotebook` show-hide chains in the five family
pages. The three `surrogate_settings_panels/` pages were rewritten on the same
stack. Family pages (`panel_SWARM.py` …) keep their layout, buttons and
`getPageOptimizerInputs()` unchanged.
