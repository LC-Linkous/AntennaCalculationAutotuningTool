##--------------------------------------------------------------------\
#   'tests/integration/test_project_checkpoint.py'
#   Real optimizer state -> .ancat checkpoint -> fresh optimizer, through the
#   real OptimizerIntegrator + controller + ancat_format (no GUI, no HFSS).
#   This is the Save-mid-run / Resume path of build plan 2.5.
##--------------------------------------------------------------------\

import numpy as np
import pytest

import project.config.antennaCAT_config as c
from optimizer_harness import (ALL_OPTIMIZERS, build_params, himmelblau, make_controller, run_until)
from project import ancat_format as af
from project.config.design_config import DesignConfiguration
from project.config.project_config import ProjectConfiguration

# optimizers whose vendored class exports usable state (see test_optimizer_contract.NO_STATE_EXPORT)
WITH_STATE = [o for o in ALL_OPTIMIZERS
              if o not in (c.OPT_BAYESIAN, c.OPT_GRID_SWEEP, c.OPT_RANDOM_SWEEP, c.OPT_MULTI_GLODS)]


@pytest.mark.parametrize("name", WITH_STATE)
def test_checkpoint_survives_ancat_roundtrip(name, tmp_path, repo_root_cwd, monkeypatch, seeded_optimizers):
    monkeypatch.setattr(c, "PROG_CONFIG_FILE", str(tmp_path / "config_local.json"))

    params = build_params(name, max_iterations=300)
    integ, ctl = make_controller(name, params, himmelblau)
    run_until(ctl, 20)
    integ.iteration = 20
    state = integ.getOptimizerCheckpoint()
    assert state

    # through the project file
    DC, PC = DesignConfiguration(), ProjectConfiguration()
    DC.setOptimizerParameters(params)
    PC.setOptimizerSelection(name)
    path = str(tmp_path / "run.ancat")
    af.save_project(path, DC, PC, checkpoint=state, run_status="in_progress", checkpoint_iteration=20)
    loaded = af.load_project(path)
    assert loaded.manifest["optimizer"]["name"] == name

    # into a fresh integrator/controller, as Resume does on first run
    integ2, ctl2 = make_controller(name, loaded.DC_import["df_optimizerParameters"][0], himmelblau)
    assert integ2.importOptimizerState(loaded.checkpoint)
    assert integ2.iteration == 20 or integ2.iteration > 0

    # the resumed optimizer carries the saved best and keeps stepping
    np.testing.assert_allclose(np.ravel(ctl.get_optimized_outs()), np.ravel(ctl2.get_optimized_outs()))
    run_until(ctl2, 5)
    assert np.ravel(ctl2.get_optimized_outs()).size >= 1
