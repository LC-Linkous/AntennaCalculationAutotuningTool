## What this changes

<!-- One or two sentences. Link the issue: Fixes #123 -->

## Type

- [ ] Bug fix
- [ ] New feature / template / simulator / optimizer
- [ ] Refactor (no behaviour change)
- [ ] Tests / CI / tooling
- [ ] Documentation

## Checklist

- [ ] `pytest` passes locally (`pytest -m "not slow"` at minimum)
- [ ] No new raw `float()` / `int()` / `str()` on values that may be numpy scalars or dataframe cells outside `helper_func/numeric_boundary.py`
- [ ] Generated-script changes: golden files updated **on purpose** (`pytest tests/golden --update-golden`) and the diff reviewed
- [ ] Optimizer panel fields added/renamed: `tests/optimizer_harness.py` `PANEL_DEFAULTS` updated
- [ ] Project-file schema touched: `docs/ancat_format.md` updated and `FORMAT_VERSION` bumped only if the change is breaking
- [ ] Vendored optimizer changed: the same change is (or will be) made in the standalone repository — link:

## How I tested it

<!-- Simulator + version if relevant, optimizer + params if relevant, OS, numpy/pandas versions. -->
