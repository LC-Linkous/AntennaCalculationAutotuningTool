# The `.ancat` project file format (v1)

Implemented in `src/project/ancat_format.py`. Build plan Phase 2.

An `.ancat` file is a **plain zip archive** (rename to `.zip` to browse) with a
versioned JSON manifest and one JSON payload file per section. Pickle is no
longer written; legacy pickle projects are still *readable* (see below).

## Layout

```
myproject.ancat
├── manifest.json                         REQUIRED. format version, provenance, checksums, resume info
├── project/project_config.json           portable ProjectConfiguration fields (paths RELATIVE to the .ancat)
├── design/
│   ├── design_params.json                DC.designParams
│   ├── design_features.json              DC.designFeatures
│   ├── numerical_precision.json          DC.numericalPrecisionParameters
│   └── layers.json                       conductor / substrate / superstrate layer lists
├── optimizer/
│   ├── optimizer_config.json             DC.optimizerParameters (selection name is in project_config + manifest)
│   └── state/checkpoint_latest.json      OPTIONAL. export_swarm()-style dict, present when saved mid-run
├── simulation/
│   ├── settings.json                     DC.simulationSettings
│   ├── reports.json                      DC.simulationReports
│   └── environment.json                  EM software FAMILY only (e.g. "ANSYS") -- never install paths
└── scripts/*.json                        last-generated script arrays (design, simulation, reports, batch, ...)
```

Unknown files and unknown JSON keys are ignored on load (forward compatible
within a `format_version`). `format_version` is bumped only on breaking
changes; a file newer than the running app is refused with a clear message.

## manifest.json

```json
{
  "format_version": 1,
  "app_name": "AntennaCAT",
  "app_version": "2025.1.1",
  "created":  "2026-11-06T21:40:00Z",
  "modified": "2026-11-06T22:10:00Z",
  "project_name": "patch_2p4GHz.ancat",
  "results_dir": "patch_2p4GHz",
  "simulation_target": {"family": "ANSYS"},
  "optimizer": {
    "name": "PSO_PYTHON",
    "active_checkpoint": "optimizer/state/checkpoint_latest.json",
    "checkpoint_iteration": 140,
    "run_id": "run_20261229-141503",
    "run_status": "in_progress",
    "surrogate_state_present": false
  },
  "contents": {"design/design_params.json": {"sha256": "..."}, "...": "..."}
}
```

`run_status` ∈ `not_started | in_progress | converged | max_iter | aborted`.
When it is `in_progress` and a checkpoint is present, the GUI offers
**Resume / Start over / View only** on open; Resume stores the checkpoint on the
optimizer integrator (`pendingCheckpoint`) and it is applied the first time
*Run* is pressed, after the controller has been configured.

## Where everything lives

```
<dir>/<name>.ancat                       the project (this file format)
<dir>/<name>/                            results dir -- bulky, regenerable, never inside the zip
  output/scripts/                        scripts the user exported by hand
  output/batch/                          batch-run output
  output/tmp/
  output/optimizer/<OPTIMIZER>/<run_id>/ one folder PER RUN (never overwritten by a later run)
      optimizer_script.<ext>             the script for the current iteration
      sim/                               the simulator's report exports (what data_processing reads)
      sim/iter_NNNN/                     archived copy of those exports per simulation (data-collection setting)
      logs/optimizer-log.csv             one row per simulation: simulation, timestamp, elapsed_s, x..., F...
      logs/convergence-log.csv           simulation, iteration, best_eval
<per-user config dir>/config_local.json  EM software path + licenses per software family (machine-local)
<per-user cache dir>/recent_local.json   recents
<per-user log dir>/antennaCAT.log        rotating application log (Help -> Open Log Folder)
```

Per-user dirs come from platformdirs (`%LOCALAPPDATA%\AntennaCAT\...` on
Windows). Set `ANTENNACAT_HOME=<dir>` to put config and cache under one folder
(tests do this; portable installs can). The pre-2026 `./config` and `./tmp`
next to the working directory are copied forward once on first start.

`manifest.optimizer.run_id` names the run folder the saved checkpoint belongs
to; Resume keeps logging into that folder, Start over makes a new one. The
log row for a simulation is written when its result is **collected**, so each
row pairs a geometry with its own fitness.

If the `.ancat` is renamed, the stored (relative) results dir is used when it
still exists, so `patch.ancat -> patch_v2.ancat` keeps pointing at `patch/`.

## The three-way state split

| Kind | Examples | Home |
|---|---|---|
| Portable project state | design params, layers, optimizer selection + hyper-parameters, simulation settings, target metrics, checkpoints, generated scripts | inside `.ancat` |
| Machine-local state | EM software install path, license count, single/student license flags | `config/config_local.json` via `project/machine_local.py`, keyed by software family. **Never** in `.ancat` |
| Bulky / regenerable | simulation outputs, batch logs, reports | results directory (`<name>/output/...`), referenced by relative path |

On open, the software family comes from the file; the path/licenses come from
`config_local.json` for that family. If nothing is stored locally the GUI says
so and sends the user to Settings. Every Save also refreshes `config_local.json`.

## Serialization conventions

* `DataFrame`s are tagged JSON (`{"__dataframe__": true, "columns", "index", "data"}`),
  **not CSV**, because several DC frames are one-row frames whose cells hold
  lists / arrays (bounds, target vectors, weights). Scalar-only columns get a
  real dtype back on load; columns holding sequences stay `object`.
* numpy arrays → `{"__ndarray__": true, "dtype", "data"}`; numpy scalars → Python
  scalars; `nan`/`inf` → `{"__float__": "nan"}`; tuples/sets/bytes are tagged too.
* Live objects (controllers, template objects, wx widgets) are **not** project
  state and raise `TypeError` if they reach the encoder. `SO` is therefore no
  longer saved: it is rebuilt from PC on open (`SO.openFileSetupSI()`).
* JSON is written with `indent=2, sort_keys=True` for stable diffs.
* Saves are atomic: write `name.ancat.tmp`, then `os.replace`.

## Legacy pickle projects

`load_any()` sniffs the zip magic. Anything else that is non-empty is read with
`pd.read_pickle` (the pre-2026 format), converted in memory, stripped of
machine-local keys, and flagged `LoadedProject.legacy=True`; the GUI prompts
the user to Save to upgrade. **Unpickling executes code: only open legacy
projects from trusted sources.** A 0-byte file (a project that was created but
never saved by old versions) loads as a blank project.

## Validation

`validate_project(path) -> list[Issue]` runs before anything is applied to
DC/PC (so a corrupt file can never half-overwrite the live project) and is
exposed as `AntennaCATProject.validateProjectFile()`. It reports: bad zip,
missing manifest, missing/extra members, per-file checksum mismatch, invalid
JSON, too-new `format_version`.

## Optimizer state export/import (JSON)

"Export State" in the optimizer page now writes the same JSON as the
`.ancat` checkpoint (`ancat_format.dumps(controller.get_export_configuration())`)
and "Import State" reads it back. A `checkpoint_latest.json` pulled out of a
project archive can be imported directly.
