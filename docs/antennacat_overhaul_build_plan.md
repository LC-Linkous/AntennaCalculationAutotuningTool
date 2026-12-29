# AntennaCAT Overhaul — Build Plan

**Project:** AntennaCAT (Antenna Calculation and Autotuning Tool)
**Repo:** `LC-Linkous/AntennaCalculationAutotuningTool`
**Plan date:** July 2, 2026
**Scope:** NumPy 2.x compatibility, `.ancat` project file format, optimizer registry + upstream optimizer repo changes, wxPython UI modernization, GUI/logic decoupling, testing & CI.

**Decisions locked in:**

- **Stay on wxPython** (4.2+, Phoenix). The observed UI problems are sizing-discipline problems, not toolkit-ceiling problems. Flet is pre-1.0 with API churn, canvas-rendered (no interactive matplotlib embedding), and community-acknowledged to strain at this app's complexity. PySide6 would be a months-long rewrite producing roughly the same app. Revisit only after Phase 5 decoupling makes a view-layer swap cheap.
- **`.ancat` becomes a zip container with a versioned JSON manifest** (the `.docx`/KiCad model). Pickle is retired as a save format (kept read-only for legacy import).
- **Optimizer state serialization moves from pickle transport to JSON transport**, with the dict schema unchanged. Some improvements are implemented upstream in the standalone optimizer repos so they remain independently testable.
- **Direct-from-source execution is permanently supported:** `python src/main.py` (or F5 in VS Code) must always launch AntennaCAT from a plain git clone + installed dependencies, with no build, install, or freeze step. This is a hard constraint on all packaging/refactoring work — it serves both instant-development workflow and locked-down academic machines where running an .exe is not possible. Every other distribution channel is additive on top of this one.

---

## Current-State Findings (baseline audit, July 2026)

These are the concrete observations driving the plan. Sizes/counts from a fresh clone.

| Area | Finding |
|---|---|
| Codebase | 222 Python files, ~47.5k lines under `src/` |
| NumPy 1.x removed APIs | **Zero hits** for `np.float`, `np.int`, `np.NaN`, `np.Inf`, `np.in1d`, `np.matrix`, `np.core.*`, etc. Breakage is from *subtle* 2.x changes, not removals |
| Risky numeric patterns | `float(optimizerParams['...'][0])`-style scalar extraction ~12 sites in `optimizer_integrator.py` (lines ~319–372); numpy-scalar → string in `simulation_integrator/ANSYS/templateGen_Design.py` (`str(startX) + " " + str(units)` pattern, lines ~181–187 and similar) |
| Optimizer wiring | 15-branch `if/elif` chain in `optimizer_integrator.py` starting line 267; per-optimizer constants; GUI notebook pages mirror the same switch. Every new optimizer touches 4+ files |
| Project save | `.ancat` is currently `pandas.to_pickle` of a DataFrame of dicts of DataFrames (`antennaCAT_save.py:52`); **Save-As still writes the 3-line temp debug format** (`saveTempDebugInfo`, marked `#TODO: switch this to the real format`) |
| Project load | `pd.read_pickle` (`antennaCAT_open.py:61`); `import_DC` is a single try/except around ~15 assignments — no per-field failure reporting |
| Machine-local leakage | Simulation software path and license count are saved *into the project file*, breaking portability across machines |
| GUI sizing | **227** hardcoded pixel sizes (`size=(250, 20)` etc.), 935 `wx.EXPAND` flags, only **2** uses of `SetMinSize`/`Fit()`, **zero** `FromDIP` usage |
| GUI threading | No `threading`/`wx.CallAfter` in `src/gui` — long operations block the UI thread |
| GUI surface | ~100 GUI files, 85 distinct `wx.*` classes, matplotlib embedded in 3 modules, deep notebook-in-notebook nesting |
| Optimizer repos (e.g. `pso_python`) | Clean state-machine structure; `export_swarm()`/`import_swarm()` dict-of-single-element-lists with explicit type re-coercion on import (`np.array(...)`, `int(...)`, `float(...)`); runtime objects correctly excluded; transport is pickle; RNG state not exported; surrogate co-state excluded; `iter` import carries `# NEED 'RESUME' and 'START OVER' options` |

---

## Phase Overview & Sequencing

```
Phase 0  Tooling, CI, safety net                 (unblocks everything)
Phase 1  NumPy 2.x compatibility boundary        (priority per README)
Phase 2  .ancat container format                 (depends on P1 helpers)
Phase 3  Optimizer registry + upstream repos     (co-designed with P2 schema)
Phase 4  wxPython UI modernization               (uses P3 schema-driven panels)
Phase 5  GUI/logic decoupling ("exit ramp")      (continuous; hardened last)
Phase 6  Testing, docs, release                  (continuous; gated at end)
```

Rationale for order: the numpy boundary layer (P1) removes the biggest source of
intermittent breakage and provides the `to_scalar`/`to_str` helpers every later
phase uses. The `.ancat` format (P2) and optimizer registry (P3) share one
canonical schema, so they are designed together but P2 lands first (it has no
upstream-repo dependency). UI work (P4) comes after P3 because the optimizer
parameter panels get *generated* from the registry schema — polishing them
before that would be wasted effort. Decoupling (P5) happens opportunistically
throughout and is verified at the end.

---

## Phase 0 — Tooling, CI, and Safety Net

**Goal:** Make every later change verifiable and reversible before touching behavior.

### 0.1 Packaging & environment

- [ ] Add `pyproject.toml` (hatchling backend) managed with **uv**. Declare runtime deps with floors and researched ceilings: `wxPython>=4.2`, `numpy>=1.26`, `pandas>=2.0`, `matplotlib`, etc.
- [ ] Add dependency groups: `dev` (pytest, ruff, pre-commit), `docs`, `build` (pyinstaller — see Phase 7).
- [ ] Commit `uv.lock` as the reproducible "known good" environment; developer setup becomes `uv sync`, test runs become `uv run pytest`. Optionally export `requirements.txt` from the lock for users not on uv.
- [ ] Document supported Python versions (recommend 3.10–3.12 initially).

### 0.2 Linting & hygiene

- [ ] Add `ruff` with a conservative rule set (pyflakes + import sorting only, at first — this is a working research codebase, not a style crusade).
- [ ] Add `pre-commit` config running ruff + trailing-whitespace + end-of-file fixers.
- [ ] Do **not** mass-reformat in the same commits as behavior changes; if adopting a formatter, do it as one isolated commit.

### 0.3 CI matrix (GitHub Actions)

- [ ] Workflow: `{python: [3.10, 3.12]} × {numpy: [1.26.*, latest 2.x]}` running the test suite on `windows-latest` and `ubuntu-latest`.
  - Windows runner matters: this app is Windows-primary (EM software COM/subprocess integration) and several historical bugs are Windows-specific.
  - Linux runner needs `xvfb` + `wxPython` wheels for GUI smoke tests (or skip GUI tests on Linux initially).
- [ ] Add an import-smoke job: `python -c "import <every module>"` across the matrix. Cheap, catches numpy/pandas API drift instantly.

### 0.4 Baseline characterization tests

Before refactoring, pin down current behavior where it's cheap:

- [ ] Golden-file tests for template generation: for a fixed design-parameter dict, `templateGen_Design.py` (ANSYS) output must match a stored script byte-for-byte. Repeat for one template per simulator family (ANSYS first; CST/EMPIRE/FEKO/COMSOL as fixtures become available).
- [ ] Round-trip tests for `export_DC/import_DC`, `export_PC/import_PC`, `export_SO/import_SO` at the dict level (pre-format-change, so regressions in P2 are attributable).
- [ ] One end-to-end optimizer run per optimizer against the repo's analytic test functions (Himmelblau / Lundquist / 1-D), asserting convergence within loose tolerances. These become the regression net for P1 and P3.

**Exit criteria:** CI green on the full matrix; golden files committed; a `CONTRIBUTING.md` stub documents how to run the suite.

---

## Phase 1 — NumPy 2.x Compatibility Boundary

**Goal:** One migration, no whack-a-mole. All numpy-version sensitivity concentrated in a single audited module.

### 1.1 The boundary module

- [ ] Create `src/helper_func/numeric_boundary.py` with, at minimum:

```python
import numpy as np

def to_scalar(x, kind=float):
    """Coerce scalars, 0-d arrays, 1-element arrays/lists/Series to a Python scalar.
    Raises ValueError with the offending value/shape for anything larger."""
    arr = np.asarray(x)
    if arr.size != 1:
        raise ValueError(f"Expected scalar-like, got shape {arr.shape}: {x!r}")
    return kind(arr.item())

def to_str(x, fmt=None):
    """Numpy-safe string for template/script generation.
    Guarantees '3.5', never 'np.float64(3.5)' or '[3.5]'."""
    v = to_scalar(x) if np.asarray(x).size == 1 else x
    return format(v, fmt) if fmt else str(v)

def to_bool(x): ...
def to_int(x): ...
def to_1d(x, dtype=float): ...   # np.atleast_1d + ravel + dtype, for bounds/targets
```

Notes on why: NumPy 2.x changed scalar `repr` (`np.float64(3.0)` instead of
`3.0`) — any repr/f-string-debug leakage into generated scripts produces
garbage HFSS/CST input. `float(arr)` on non-0-d arrays now raises where it
previously warned. `np.array(..., copy=False)` now errors where it silently
copied. The boundary makes all of these one-time fixes.

### 1.2 Sweep and replace

- [ ] Replace the ~12 `float(optimizerParams['...'][0])` sites in `optimizer_integrator.py` with `to_scalar(...)`.
- [ ] Audit every `str(...)` used to *build script text* in `simulation_integrator/*/templateGen_*.py` and route through `to_str(...)`. (Golden-file tests from P0.4 verify no output change under numpy 1.26, and correct output under 2.x.)
- [ ] Grep-audit for the remaining 2.x subtleties and fix at the boundary, not call sites:
  - implicit size-1-array → scalar conversions in swarm math
  - `copy=False` in `np.array(...)` calls
  - dtype-promotion-sensitive comparisons (NEP 50 changes) in convergence checks
  - pandas cells that may hold arrays where scalars are assumed (the dataframe-of-dataframes pattern makes this easy to hit)
- [ ] Same audit applied to `data_processing/` and `AntennaCalculator/`.

### 1.3 Verify & pin

- [ ] Full test suite green under numpy 1.26 **and** 2.x on both OS runners.
- [ ] Update `pyproject.toml` to `numpy>=1.26,<3`; remove the temporary `numpy==2.1.3`-style pin and the README caveat.
- [ ] Add a short `docs/numpy2_migration.md` noting the boundary-module rule: *no raw `float()/str()` on possibly-numpy values outside `numeric_boundary.py`* (enforceable later with a ruff custom rule or grep check in CI).

**Exit criteria:** CI matrix green including numpy 2.x; golden template files unchanged; README numpy warning removed.

---

## Phase 2 — The `.ancat` Project File Format

**Goal:** A portable, inspectable, versioned, shareable project file; clean separation of portable vs. machine-local vs. regenerable state; graceful migration from legacy pickle projects.

### 2.1 Container specification

`.ancat` = a standard zip archive (rename to `.zip` to browse). Layout:

```
myproject.ancat                     (zip container)
├── manifest.json                   # REQUIRED. Format + provenance + resume info
├── design/
│   ├── design_params.csv           # from DC df_designParams
│   ├── design_features.csv         # from DC df_designFeatures
│   ├── numerical_precision.csv     # from DC df_numericalPrecisionParameters
│   └── layers.json                 # conductor / substrate / superstrate stacks
├── optimizer/
│   ├── optimizer_config.json       # selection + init hyperparameters (registry schema, see P3)
│   └── state/
│       ├── checkpoint_latest.json      # export_swarm() dict, arrays as nested lists
│       ├── checkpoint_iter0140.json    # optional retained history checkpoints
│       └── surrogate_state.json        # optional; present iff surrogate co-state saved
├── simulation/
│   ├── settings.json               # solver setup (from DC df_simulationSettings)
│   ├── reports.json                # requested reports (from DC df_simulationReports)
│   └── environment.json            # target EM software FAMILY + version hints (NOT paths)
├── scripts/                        # last-generated scripts, plain text (.py/.vbs)
│   ├── design_script.py            # regenerable, but tiny + documents exactly what
│   ├── simulation_script.py        #   was sent to the simulator (reproducibility)
│   ├── reports_script.py
│   └── ...
└── notes.md                        # optional free-text user notes (nice-to-have)
```

**manifest.json schema (v1):**

```json
{
  "format_version": 1,
  "app_name": "AntennaCAT",
  "app_version": "2026.2.0",
  "created": "2026-07-02T14:00:00Z",
  "modified": "2026-07-02T16:30:00Z",
  "project_name": "patch_2p4GHz",
  "results_dir": "patch_2p4GHz",
  "simulation_target": {"family": "ANSYS_HFSS", "min_version_hint": "2023R2"},
  "optimizer": {
    "name": "PSO_PYTHON",
    "active_checkpoint": "checkpoint_latest.json",
    "checkpoint_iteration": 140,
    "run_status": "in_progress",
    "surrogate_state_present": false
  },
  "contents": {
    "design/design_params.csv": {"sha256": "..."},
    "...": "checksums for every payload file"
  }
}
```

Rules:

- `format_version` is a **monotonic integer**, bumped only on breaking layout/schema changes. Additive changes (new optional files/keys) do not bump it.
- `results_dir` is a **relative** path — the project folder must be movable/zippable as a unit.
- `run_status` ∈ `{"not_started", "in_progress", "converged", "max_iter", "aborted"}` — drives the Resume dialog (2.5).
- Checksums let the loader detect truncated/corrupted archives and say *which file* is bad.

### 2.2 The three-way state split

This resolves the "how much do I save?" indecision. Every piece of state gets exactly one home:

| Kind | Examples | Home |
|---|---|---|
| **Portable project state** ("the recipe") | design params, layer stacks, optimizer selection + hyperparameters, simulation settings, target metrics, checkpoints | inside `.ancat` |
| **Machine-local state** | ANSYS/CST install path, license count, temp paths, recents | `config_local.json` (already exists at `PROG_CONFIG_FILE`) — **never** in `.ancat` |
| **Bulky / regenerable / result state** | simulation outputs, tuning & batch history logs, exported reports, plots | results directory tree (existing `DIR_LIST` structure), referenced from manifest by relative path |

- [ ] Remove `getSimulationSoftwarePath()` / license count from project export; store only the software **family** in `simulation/environment.json`.
- [ ] On open: match project's declared family against machine config; if the local path for that family is missing, prompt once and store the answer in `config_local.json`.
- [ ] Scripts: include last-generated set inside the zip (tiny, documents exactly what ran); working copies continue to live in the results `scripts/` dir.

### 2.3 Implementation — `src/project/ancat_format.py`

One new module owning the format; the existing `New/Open/Save` classes become thin callers.

- [ ] `save_project(path, DC, PC, SO, *, checkpoints=None) -> None`
  - Build payload files in-memory (or temp dir), compute checksums, write manifest, `zipfile.ZipFile(..., 'w', ZIP_DEFLATED)`.
  - **Atomic write:** write to `path + '.tmp'`, then `os.replace` — a crash mid-save can never destroy the previous good project.
- [ ] `load_project(path) -> LoadedProject` (a small dataclass, not raw dicts)
  - Sniff format first (2.4). Validate manifest. Validate each section against its schema **before** mutating DC/PC/SO, reporting *which file/field* failed (replaces the single opaque try/except in `import_DC`).
  - Missing optional sections → documented defaults, never KeyError.
- [ ] `validate_project(path) -> list[Issue]` — used by loader and exposed as a "Check project file" menu action for user bug reports.
- [ ] Serialization conventions:
  - DataFrames → CSV via `to_csv(index=False)` / `read_csv` (version-stable, diffable). If any DC frame has exotic dtypes, normalize at export.
  - Arrays inside JSON → nested lists via `.tolist()`; re-coercion on import mirrors the optimizer pattern (`np.array(...)` etc., using P1 boundary helpers).
  - All JSON written with `indent=2, sort_keys=True` (stable diffs).

### 2.4 Legacy pickle migration

- [ ] Format sniffing on open: zip magic (`PK\x03\x04`) → new loader; else attempt legacy pickle path.
- [ ] Legacy loader wraps current `pd.read_pickle` flow, immediately converts in memory, and prompts: *"This project uses the old format. Save now to upgrade (a `.bak` of the original will be kept)."*
- [ ] Legacy loading is read-only and clearly marked deprecated; target removal after one or two release cycles.
- [ ] Security note for docs/UI: legacy pickle projects execute code on load — only open legacy files from trusted sources. (New format has no such risk; that's a headline reason for the change.)

### 2.5 Resume semantics (closes the `# NEED 'RESUME' and 'START OVER'` TODO)

- [ ] On opening a project whose manifest says `run_status == "in_progress"` with a checkpoint present, show a three-way dialog:
  1. **Resume** — init optimizer from config, then `import_swarm(checkpoint)`; continue at `checkpoint_iteration`.
  2. **Start over** — init from config only; archive old checkpoints to results dir.
  3. **View only** — load design/results; don't touch optimizer state.
- [ ] Save-time policy: always write `checkpoint_latest.json` on save-during-run; optionally retain every-N-iterations history checkpoints (user setting, default off).

### 2.6 Windows integration & polish

- [ ] Register `.ancat` file association + icon in the install/setup docs (and installer if/when one exists).
- [ ] Update `saveProjectFileAs` to use the real format (removes `saveTempDebugInfo` and its TODO).
- [ ] Recents list (`recent_local.json`) unchanged — paths only.

### 2.7 Tests for the format

- [ ] Round-trip: save → load → save produces byte-identical payloads (modulo `modified` timestamp).
- [ ] Migration: fixture legacy-pickle project → converts → validates → resaves.
- [ ] Corruption: truncated zip, missing manifest, checksum mismatch, unknown `format_version` (too new) → each yields a specific, user-readable error, never a stack trace.
- [ ] Forward-compat: loader ignores unknown files/keys (so v1 app opens v1+additive files).
- [ ] Portability: project + results dir moved to a different absolute path → opens cleanly.

**Exit criteria:** New format default for Save/Save-As; legacy projects convert with backup; format spec section of this document promoted to `docs/ancat_format.md`; format tests green in CI.

---

## Phase 3 — Optimizer Registry & Upstream Optimizer Repo Updates

**Goal:** Adding an optimizer = drop in a folder + write a manifest. One canonical parameter schema feeds the integrator, the GUI panels, "Help Me Choose" persistence, and `.ancat` serialization. Improvements that belong to the algorithms themselves are implemented in the standalone repos (`pso_python`, `cat_swarm`, `chicken_swarm`, `multi_glods`, etc.) so they stay independently testable.

### 3.1 In AntennaCAT: registry pattern

Current: 15-branch `if/elif` (integrator line 267+), mirrored constants, hand-built GUI pages. Replace with:

- [ ] `src/optimizers/registry.py` — discovers optimizer packages at startup (scan `src/optimizers/*/optimizer_manifest.json`, or explicit registration list to start — discovery can come later).
- [ ] Per-optimizer `optimizer_manifest.json`:

```json
{
  "name": "PSO_PYTHON",
  "display_name": "Particle Swarm (time-modulated)",
  "controller": "controller_PSO_PYTHON.PSOPythonController",
  "category": "swarm",
  "supports_surrogate": true,
  "state_schema_version": 1,
  "parameters": [
    {"key": "NO_OF_PARTICLES", "label": "Particles", "type": "int",
     "default": 50, "min": 1, "max": 10000,
     "help": "Swarm size. Larger explores more, costs more simulations."},
    {"key": "T_MOD", "label": "Time modulation", "type": "float",
     "default": 0.65, "min": 0.0, "max": 1.0},
    {"key": "BOUNDARY", "label": "Boundary handling", "type": "enum",
     "choices": ["random", "reflecting", "absorbing", "invisible"],
     "default": "reflecting"}
  ]
}
```

- [ ] `optimizer_integrator.py`: the `if/elif` chain collapses to `registry.get(selection).controller(...)`; the surrogate-model unpacking block (lines ~319+) is likewise driven by surrogate manifests under `surrogate_models/`.
- [ ] Controllers keep their existing uniform surface (`step`, `callObjective`, `get_export_configuration`, `set_import_configuration`, `checkOptimizerComplete`, `get_convergence_data`, `get_optimized_soln`, ...) — codify it as an abstract base class `BaseOptimizerController` so a new optimizer author gets a checklist from the type system.
- [ ] **Schema-driven GUI:** one generic `OptimizerParamsPanel` renders any manifest's `parameters` list (int/float → validated `TextCtrl` or `SpinCtrl`; enum → `ComboBox`; bool → `CheckBox`; help → tooltip). Hand-built per-optimizer notebook pages are deleted as they're replaced. This is the single biggest maintenance win in the plan.
- [ ] **One canonical serialization:** the manifest parameter schema *is* the schema for `optimizer/optimizer_config.json` in `.ancat` *and* for the "Help Me Choose" save/read hooks. Three consumers, one format.
- [ ] Registry validation at startup: duplicate names, malformed manifests, missing controller classes → logged clearly, optimizer excluded from the GUI list rather than crashing.

### 3.2 Upstream (in each optimizer repo) — the standard state contract

These changes belong in the standalone repos so their own test suites cover them, and AntennaCAT consumes releases. Roll out to `pso_python` first as the reference implementation, then propagate.

- [ ] **3.2.1 JSON-safe state transport.** Keep `export_swarm()`/`import_swarm()` dict schemas exactly as-is (the import-side re-coercion — `np.array(...)`, `int(...)`, `float(...)` — already makes them transport-agnostic). Change only the documented persistence recipe from pickle to JSON:
  - Export helper: arrays → `.tolist()`; import unchanged.
  - README section "Importing and Exporting Optimizer State" updated with the JSON recipe; pickle mention removed.
  - (AntennaCAT hosts the one shared `state_to_json`/`state_from_json` helper pair, since all optimizers share the dict-of-single-element-lists convention; repos just document the plain-JSON recipe.)
- [ ] **3.2.2 State schema versioning.** Add `"optimizer_name"` and `"state_schema_version"` keys to every `export_swarm()` dict. Import side: unknown *new* keys in the file are ignored; missing new keys fall back to defaults (never `KeyError`). One integer bump per breaking schema change. This decouples AntennaCAT releases from optimizer repo releases.
- [ ] **3.2.3 RNG state export (reproducible resume).** Migrate module-level `np.random.*` calls to an injected generator: `self.rng = np.random.default_rng(seed)`. Export `self.rng.bit_generator.state` (already a JSON-serializable dict) in `export_swarm()`; restore on import. Result: run-to-completion ≡ save/close/resume, bit-for-bit. Also gives every optimizer a proper `seed` init parameter for the manifest — valuable for publications independent of AntennaCAT.
- [ ] **3.2.4 Consistency nits while in there:** `allow_update` exported as bool but imported via `int(...)` — make both `bool` (JSON has real booleans). Audit each repo's import coercions against P1's numpy-2.x findings (`to_scalar`-equivalent logic where `[0]` indexing assumes scalar cells).
- [ ] **3.2.5 Surrogate co-state (design decision, then implement).** Currently the `surrogateOptimizer` object is correctly excluded from export, meaning surrogate-assisted runs resume with a **cold** surrogate (base swarm resumes, model refits from scratch). Options:
  - **v1 (ship first):** keep cold-resume, but *declare it*: manifest `surrogate_state_present: false`, and the Resume dialog notes "surrogate model will re-initialize."
  - **v2:** add `export_state()`/`import_state()` to the surrogate model classes (sampled points + hyperparameters are the essential state; sampled points are just arrays), saved as `surrogate_state.json` beside the checkpoint.
- [ ] **3.2.6 Per-repo checklist** (apply to: pso_python, pso_basic, pso_quantum, cat_swarm, sand_cat_python, cat_swarm_quantum, chicken_swarm, chicken_swarm_2015, chicken_swarm_quantum, multi_glods, bayesian, sweep):
  1. JSON transport documented; 2. schema-version keys; 3. RNG generator + seed param + state export; 4. bool/int coercion audit; 5. numpy-2.x coercion audit; 6. repo test suite covers export → JSON → import → identical next-step behavior; 7. tag a release; 8. update the vendored/copied version inside AntennaCAT.

### 3.3 New optimizer intake

- [ ] With registry + contract in place, integrating the new (post-dissertation) optimizers = folder + manifest + controller subclass. Document the recipe in `docs/adding_an_optimizer.md` including the controller ABC, manifest schema, and state contract.
- [ ] Add each new optimizer's analytic-function convergence test to the P0.4 regression set.

### 3.4 Tests

- [ ] Registry: manifest validation cases (good/dup/malformed/missing-class).
- [ ] Contract: parametrized test over *all* registered optimizers — init → N steps → export → JSON round-trip → import into fresh instance → next M steps identical to an uninterrupted run (exact with RNG export, tolerance-based before 3.2.3 lands per repo).
- [ ] GUI: schema-driven panel renders every manifest without error; values round-trip panel → config dict → panel.

**Exit criteria:** `if/elif` chain deleted; ≥1 hand-built optimizer GUI page replaced by the generic panel (then the rest); pso_python released with the full contract and consumed by AntennaCAT; new optimizers integrated via manifest only.

---

## Phase 4 — wxPython UI Modernization

**Goal:** Fix sizing/DPI/interactivity properly within wxPython. Mechanical but high-visibility.

### 4.1 DPI correctness (the big Windows 11 fix)

- [ ] Global sweep: every hardcoded `size=(w, h)` (227 sites) becomes either (a) removed in favor of sizer-owned geometry, or (b) `SetMinSize(self.FromDIP(wx.Size(w, h)))` where a minimum is genuinely needed. Rule of thumb: fixed **min** sizes are OK; fixed **sizes** are not.
- [ ] Fixed-height notebooks (`size=(-1, 325)` in `notebook_reports`, `size=(-1, 250)` in `notebook_solution`, etc.) → sizer proportions + `wx.EXPAND`.
- [ ] Frame default size from `constants` → `FromDIP` at construction; persist user's last window size/position in `config_local.json` (machine-local, per P2.2).
- [ ] Verify per-monitor DPI behavior on a mixed-DPI dual-monitor Windows setup (drag between monitors; check text clipping). Document any `SetProcessDpiAwareness` / app-manifest requirement discovered.
- [ ] Fonts: replace any hardcoded point sizes with system-font-relative sizing.

### 4.2 Sizer discipline & layout

- [ ] Per-page audit (design → simulation → optimizer → batch → settings → project): controls resize sensibly from 1280×720 up to 4K; no dead zones; no clipped labels at 125%/150%/200% scaling.
- [ ] `Freeze()`/`Thaw()` around sidebar page swaps in `panel_main.py` (kills flicker).
- [ ] `Layout()`/`Fit()` calls after dynamic content changes (report lists, generated-script text boxes).

### 4.3 Input validation & interactivity

- [ ] Numeric `TextCtrl`s get validators (or migrate to `wx.SpinCtrl`/`SpinCtrlDouble` where ranges are known) — errors at input time, not at run time. The schema-driven optimizer panel (P3) gets this for free from manifest min/max.
- [ ] Long-running operations off the UI thread: simulation launches and optimizer loops move to worker threads with `wx.CallAfter`/custom events for progress; Cancel becomes responsive. (Audit found zero threading in `src/gui` — currently everything blocks.)
- [ ] Progress reporting: reuse the existing logging queue (2025.1.1 work) to feed a status panel/progress indicator during batch runs.
- [ ] Disabled-state correctness: buttons that require a loaded project / completed step are disabled with tooltips explaining why (state machine from P5 makes this systematic).

### 4.4 Diagnostics

- [ ] `logging` config with rotating file handler in the program temp dir; wire `sys.excepthook` (and `wx.App.OnExceptionInMainLoop` path) to log full tracebacks and show a friendly "an error was logged to X" dialog. Transforms Windows bug reports.
- [ ] "Open log folder" and "Check project file" (P2.3) menu items under Help.

### 4.5 Optional cosmetic pass (after correctness)

- [ ] Consistent paddings/margins via shared constants; icon set audit at 2× assets for HiDPI; consider `wx.lib.agw` widgets (e.g., FlatNotebook) only where they solve a real problem. Dark mode: wxPython 4.2 on Win11 partially supports it — evaluate, don't promise.

**Exit criteria:** Zero raw hardcoded sizes outside `FromDIP`-wrapped minimums (CI grep check); all pages pass the 125/150/200% scaling audit; simulations cancellable without freezing; crash reports land in the log file.

---

## Phase 5 — GUI/Logic Decoupling (the "exit ramp")

**Goal:** GUI becomes a thin shell over a toolkit-agnostic core, so (a) the core is testable headlessly and (b) a future toolkit migration is a view-layer swap. This is insurance, not a migration plan.

- [ ] Define the core API surface (plain-Python, no `wx` imports): project lifecycle (`new/open/save/close` via `ancat_format`), design calculation, script generation, simulation run control (start/cancel/status via callbacks), optimizer run control (configure/start/step/pause/resume/checkpoint), results access.
- [ ] Move orchestration out of panel classes: panels currently reach directly into DC/PC/SO and integrator internals; introduce an `AppController` (or per-page controllers) that panels call, and that emits events/callbacks the panels subscribe to. Do this **opportunistically** — whenever P2–P4 touches a panel, its logic moves down; no big-bang rewrite.
- [ ] Enforcement: CI check that `src/optimizers`, `src/simulation_integrator`, `src/project`, `src/data_processing`, `src/AntennaCalculator` contain no `import wx`.
- [ ] Headless smoke test: script that runs new-project → configure → generate scripts → (mock) simulate → optimize (analytic function) → save → reopen → resume, with zero GUI. This doubles as the integration test for everything above.

**Exit criteria:** headless smoke test green in CI; `import wx` confined to `src/gui`.

---

## Phase 6 — Testing, Docs, Release

### 6.1 Test suite structure (pytest, run via `uv run pytest`)

```
tests/
├── conftest.py                  # shared fixtures: analytic problems (Himmelblau,
│                                #   Lundquist, 1-D), tmp project dirs, mock integrator,
│                                #   --update-golden flag
├── unit/
│   ├── test_numeric_boundary.py     # P1 helpers: scalar/str/bool coercions, error cases
│   ├── test_ancat_format.py         # P2: round-trip, migration, corruption, fwd-compat
│   └── test_registry.py             # P3: manifest validation good/dup/malformed
├── contract/
│   └── test_optimizer_contract.py   # ONE file, parametrized over registry.all_optimizers()
├── golden/
│   ├── test_template_generation.py  # generated scripts diffed byte-for-byte vs fixtures
│   └── fixtures/                    # frozen input dicts + known-good scripts per simulator
├── integration/
│   └── test_headless_workflow.py    # new→configure→generate→mock-sim→optimize→save→
│                                    #   reopen→resume, zero GUI (P5 proof)
└── gui/
    └── test_panels_smoke.py         # each panel constructs + lays out; schema-driven
                                     #   panels round-trip values. No click simulation.
```

`pyproject.toml` pytest config (standardization lives here, not in tribal knowledge):

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "gui: requires a wx display (skipped headless)",
    "simsoftware: requires installed EM software (never runs in CI)",
    "slow: long-running optimizer convergence tests",
]
addopts = "-ra --strict-markers"
```

CI runs `pytest -m "not simsoftware and not gui"` on the full matrix, plus a
display-equipped job for `gui`-marked smoke tests. `--strict-markers` makes a
typo'd marker a hard error, keeping the marker vocabulary controlled.

**Test kinds, in one line each:**
- **Unit** — pure logic (boundary, format, registry); prerequisite pattern: constructors accept paths/config as arguments (defaulting to the real config) so `tmp_path` works without monkeypatching.
- **Contract** — the same suite parametrized over *every* registered optimizer: init → step N → export → JSON round-trip → import into fresh instance → step M ≡ uninterrupted run (exact once RNG export lands per repo; tolerance-based before). New optimizers inherit the whole suite by registering. The contract file is also shared upstream so each optimizer repo's own CI runs it — "passes the contract" means the same thing in both places, versioned by `state_schema_version`.
- **Golden files** — stored known-good generated scripts, byte-for-byte diff; `--update-golden` regenerates fixtures on *intentional* changes so the diff appears in code review. What makes the P1 `to_str` sweep and all future templateGen edits safe.
- **Integration/GUI** — headless workflow test against `MockSimulationIntegrator` (canned S-params); real-simulator tests stay `simsoftware`-marked as a manual pre-release checklist; wx tests limited to construct/layout/round-trip smoke (full click simulation via `wx.UIActionSimulator` is brittle — 90% of the value at 10% of the maintenance).
- [ ] **Docs to publish** (promote from this plan): `docs/ancat_format.md` (format spec + manifest schema), `docs/adding_an_optimizer.md`, `docs/numpy2_migration.md`, updated README (remove numpy caveat, new save-format notes, legacy-project conversion instructions).
- [ ] **Release choreography:**
  1. Tag optimizer repo releases (contract-complete) as they land.
  2. AntennaCAT release N: P0+P1 (numpy fix) — user-visible stability release.
  3. Release N+1: P2+P3 (format + registry + new optimizers) — headline release; includes legacy-project auto-conversion.
  4. Release N+2: P4 UI polish (+P5 hardening) — visual release.
  (Collapsing N and N+1 is fine if timing suits; keep P4 separate so UI regressions are attributable.)
- [ ] **Risk register:**
  - *Legacy pickle projects unreadable under numpy 2.x* → keep a numpy-1.26 conversion path (subprocess or documented one-time env) if in-place read fails; test with real old project files early.
  - *Optimizer repos drift from vendored copies in AntennaCAT* → decide vendoring policy explicitly (git submodules vs. copied snapshots with recorded upstream tag); record the choice in CONTRIBUTING.
  - *Surrogate cold-resume surprises users* → explicit in Resume dialog (P3.2.5) until v2 co-state lands.
  - *Windows-only behaviors untested in CI* → keep the Windows runner mandatory; manual EM-software integration checklist per release (CI can't license HFSS).
  - *Scope creep in P4 cosmetics* → correctness sweep first; cosmetic pass is explicitly optional.

---

## Phase 7 — Deployment & Release Packaging

**Goal:** Three coexisting channels, one source of truth: (A) run straight from source — always; (B) pip/uv package; (C) double-clickable Windows installer. A serves development and locked-down academic machines; B serves Python-native users and CI; C serves everyone else.

### 7.1 Channel A — Run from source (always supported; the development + locked-down-machine path)

The baseline channel every other channel builds on. Guarantees:

- [ ] `git clone` → install deps (`uv sync`, or `pip install -r requirements.txt` for machines without uv) → open in VS Code → F5 on `src/main.py` → app launches. No build step, no install of AntennaCAT itself, ever.
- [ ] **Import bootstrap in `main.py`:** replace the scattered `sys.path.insert` hacks with one guarded block at the top of `main.py` only — if the package isn't installed (dev/source mode), add the source root to `sys.path`; if it is installed, the block is a no-op. Everything below `main.py` uses ordinary absolute imports. This is what lets source-run and installed-run coexist without either breaking.
- [ ] **Resource loading works in all three modes** (source, installed wheel, frozen exe): one helper, e.g. `helper_func/resources.py: resource_path(relpath)`, that resolves against the source tree, `importlib.resources`, or `sys._MEIPASS` as appropriate. All icon/media/template/manifest paths route through it (replaces `__file__`-relative and CWD-relative lookups).
- [ ] Commit `.vscode/launch.json` (run `src/main.py`, cwd set correctly, `justMyCode: false` optional) and `.vscode/settings.json` (pytest discovery) so F5-out-of-the-box is a repo guarantee, not a local setup ritual.
- [ ] Keep the exported `requirements.txt` (generated from `uv.lock`, per P0.1) specifically for locked-down machines where installing uv itself may not be possible but `pip install --user` is.
- [ ] **CI guard:** a job that simulates this channel — fresh checkout, install deps, `python src/main.py --smoke` (headless flag that initializes the core, constructs no GUI or a hidden frame, and exits 0). Any refactor that breaks direct execution fails CI immediately.

### 7.2 Channel B — Python package (developers, power users, CI)

- [ ] `uv build` produces sdist + wheel from `pyproject.toml`; publish to PyPI (or GitHub releases only, if PyPI feels premature).
- [ ] Entry point in `pyproject.toml` (`[project.gui-scripts] antennacat = "antennacat.main:run"`) so `uv tool install antennacat` / `pipx install antennacat` gives users a launchable command. The entry point calls the same `run()` that `main.py` calls — one launch path, two front doors.

### 7.3 Channel C — Windows executable (end users)

- [ ] **PyInstaller, one-dir mode** (not one-file): one-file bundles pay a slow self-extract on every launch and trip antivirus heuristics far more often; one-dir starts fast and updates cleanly. wxPython + numpy + pandas + matplotlib all have mature PyInstaller hooks. Expect ~200–350 MB unpacked — normal for the scientific stack.
- [ ] `antennacat.spec` committed to the repo: hidden imports (matplotlib backends), data files (icons, `media/`, optimizer manifests, templates), version metadata, app icon.
- [ ] **Inno Setup installer wrapping the one-dir build.** This is what an .exe alone can't do and AntennaCAT specifically needs: Start-menu shortcut, **`.ancat` file association + icon** (from P2.6), per-user install (no admin needed on lab machines), and clean uninstall.
- [ ] **Code signing decision:** unsigned installers trigger Windows SmartScreen "unrecognized app" warnings. Options: (a) accept it and document the "More info → Run anyway" step in the README (common for academic tools), (b) OV/EV certificate (~$100–400/yr; EV removes warnings immediately, OV builds reputation over downloads), (c) check whether VCU has an institutional signing arrangement. Recommend (a) for the first release, revisit with adoption.
- [ ] Smoke-test the frozen build (launch, open sample project, generate a script) on a clean Windows VM without Python installed — frozen-app path bugs (`__file__`-relative resource loading) only appear here. Use `importlib.resources`/`sys._MEIPASS`-aware resource helpers.

### 7.4 Release automation

- [ ] GitHub Actions release workflow, triggered on tag: run full test matrix (including the Channel A source-run guard) → `uv build` (wheel/sdist) → PyInstaller on `windows-latest` → Inno Setup compile → attach installer + wheel + `SHA256SUMS` to the GitHub Release.
- [ ] Version single-sourced from `pyproject.toml` (surfaced in the GUI About dialog and every `.ancat` manifest's `app_version`).
- [ ] Update story: no auto-updater in v1; the app does a soft version check against the GitHub releases API (opt-out setting) and shows "a newer version is available" with a link. Installer-over-installer upgrade is Inno's default behavior.
- [ ] Note for docs: the EM software itself is licensed/installed by the user as today; the installer bundles Python and all Python deps only.

**Exit criteria:** F5 on `main.py` in a fresh clone launches the app (enforced by the CI source-run guard); a tagged release produces, automatically: a wheel, a Windows installer with `.ancat` association, and checksums; installer verified on a Python-free Windows VM.

---

## Quick-Reference: File-Level Change Map

| File / area | Phase | Change |
|---|---|---|
| `pyproject.toml`, `.github/workflows/` | 0 | new |
| `helper_func/numeric_boundary.py` | 1 | new |
| `optimizers/optimizer_integrator.py` | 1, 3 | `to_scalar` sweep; then `if/elif` → registry |
| `simulation_integrator/*/templateGen_*.py` | 1 | `to_str` routing (golden-file protected) |
| `project/ancat_format.py` | 2 | new — container save/load/migrate/validate |
| `project/antennaCAT_save.py` / `_open.py` / `_new.py` | 2 | become thin callers; `saveTempDebugInfo` TODO removed |
| `project/config/project_config.py` | 2 | machine-local fields out of project export |
| `optimizers/registry.py`, per-optimizer `optimizer_manifest.json` | 3 | new |
| `optimizers/<BASE>/controller_*.py` | 3 | inherit `BaseOptimizerController` |
| upstream repos (pso_python et al.) | 3 | JSON transport docs, schema version, RNG state, coercion audits |
| `gui/page_optimizer/*` | 3, 4 | schema-driven generic params panel |
| `gui/**` (227 size sites) | 4 | FromDIP/sizer sweep, validators, threading, Freeze/Thaw |
| `gui/gui_main/*`, new `core/app_controller.py` | 5 | orchestration moves out of panels |
| `src/main.py`, `helper_func/resources.py`, `.vscode/` | 5, 7 | single import bootstrap (source-run guaranteed), 3-mode resource helper, committed launch config |
| `tests/` tree, pytest config in `pyproject.toml` | 0, 6 | new — structure per §6.1 |
| `antennacat.spec`, `installer.iss`, release workflow | 7 | new — PyInstaller + Inno Setup + tag-triggered CI release |

---

*This plan is a living document — check items off, and when a decision changes, edit the decision here first so the plan stays the source of truth.*
