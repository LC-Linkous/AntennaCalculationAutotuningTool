##--------------------------------------------------------------------\
#   'tests/baseline/test_optimizer_baseline.py'
#   Phase 0.4: characterization tests for the CURRENTLY VENDORED optimizers,
#   pinning behavior before the optimizer swap (new upstream versions) and
#   the Phase 3 registry land.
#
#   Purpose during the swap: run this suite against the old vendored code
#   (green), drop in the new optimizer versions, run again. Differences are
#   then intentional and reviewable rather than silent.
#
#   PSO_PYTHON is implemented as the reference pattern; extending the
#   ALGORITHMS table to the other vendored optimizers follows the same shape
#   (constructor signatures differ slightly per optimizer — add per-entry
#   builders as they are brought under test / swapped).
##--------------------------------------------------------------------\

import numpy as np
import pytest


def _build_pso_python(problem):
    from optimizers.PSO_PYTHON.pso_python.particle_swarm import swarm as PsoSwarm

    opt_df = {
        "NO_OF_PARTICLES": [15],
        "WEIGHTS": [[[0.7, 1.5, 0.5]]],
        "BOUNDARY": [1],
        "VLIM": [0.5],
        "T_MOD": [0.65],
    }
    import pandas as pd
    opt_df = pd.DataFrame(opt_df)

    return PsoSwarm(
        lbound=problem["lbound"],
        ubound=problem["ubound"],
        targets=problem["targets"],
        E_TOL=1e-6,
        maxit=3000,
        obj_func=problem["obj_func"],
        constr_func=problem["constr_func"],
        opt_df=opt_df,
        parent=None,
    )


ALGORITHMS = {
    "PSO_PYTHON": _build_pso_python,
    # "PSO_BASIC": _build_pso_basic,        # extend during the swap
    # "CAT_SWARM": _build_cat_swarm,
    # ...
}


def _run(swarm, max_steps):
    """Drive the state machine the way the controllers do."""
    step = 0
    while not swarm.complete() and step < max_steps:
        swarm.step(suppress_output=True)
        swarm.call_objective(allow_update=True)
        step += 1
    return step


@pytest.mark.baseline
@pytest.mark.slow
@pytest.mark.parametrize("name", sorted(ALGORITHMS), ids=str)
def test_converges_on_himmelblau(name, himmelblau_problem, repo_root_cwd):
    swarm = ALGORITHMS[name](himmelblau_problem)
    _run(swarm, max_steps=200_000)

    best = np.asarray(swarm.get_optimized_outs(), dtype=float).ravel()
    # Loose tolerance: this is a characterization net, not an algorithm exam.
    assert abs(best[0] - himmelblau_problem["known_best"]) < 1.0, (
        f"{name} failed to approach the Himmelblau minimum: best={best}"
    )


@pytest.mark.baseline
@pytest.mark.parametrize("name", sorted(ALGORITHMS), ids=str)
def test_state_export_import_roundtrip(name, himmelblau_problem, repo_root_cwd):
    """export_swarm -> import_swarm into a FRESH instance preserves swarm
    state. RNG state is not currently exported, so trajectories after import
    may diverge; equality is asserted on the exported state itself. The
    Phase 3 contract test strengthens this to exact-continuation once RNG
    export lands upstream."""
    a = ALGORITHMS[name](himmelblau_problem)
    _run(a, max_steps=50)
    export = a.export_swarm()

    b = ALGORITHMS[name](himmelblau_problem)
    b.import_swarm(export)
    reexport = b.export_swarm()

    assert set(export.keys()) == set(reexport.keys())
    for key in export:
        v1 = np.asarray(export[key][0], dtype=object)
        v2 = np.asarray(reexport[key][0], dtype=object)
        assert v1.shape == v2.shape, f"{key!r} shape changed in round-trip"
        np.testing.assert_array_equal(
            np.asarray(export[key][0], dtype=float) if _numericish(export[key][0]) else v1,
            np.asarray(reexport[key][0], dtype=float) if _numericish(reexport[key][0]) else v2,
            err_msg=f"{key!r} changed in round-trip",
        )


def _numericish(x):
    try:
        np.asarray(x, dtype=float)
        return True
    except (TypeError, ValueError):
        return False
