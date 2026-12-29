##--------------------------------------------------------------------\
#   'tests/integration/test_headless_e2e.py'
#   Build plan Phase 5 headless smoke, as a test:
#
#     new project -> design params -> real ANSYS design template ->
#     optimizer configured exactly as page_optimizer does it ->
#     OptimizerIntegrator.run() pumped without wx, against a mock EM
#     simulator that writes ANSYS-format CSV reports ->
#     real data_processing parses them -> save MID-RUN (checkpoint) ->
#     reopen into fresh DC/PC/integrator -> Resume -> converges.
#
#   Everything except the simulator process and wx is the real code path
#   the GUI exercises. This is the test that would have caught the
#   save/open, set_import_configuration and surrogate bugs together.
##--------------------------------------------------------------------\

import os
import time

import numpy as np
import pandas as pd
import pytest

import project.config.antennaCAT_config as c
from headless.mock_simulator import HeadlessDriver, MockSimulator
from optimizer_harness import FakeGuiParent, build_params
from optimizers.optimizer_integrator import OptimizerIntegrator
from project import ancat_format as af
from project.antennaCAT_project import AntennaCATProject
from project.config.design_config import DesignConfiguration
from project.config.project_config import ProjectConfiguration

TARGET_FREQ = 2.45e9


# ---------------------------------------------------------------------------
# building blocks (what the GUI pages do, without the GUI)
# ---------------------------------------------------------------------------

def _new_project(tmp_path, local_cfg_path, monkeypatch):
    monkeypatch.setattr(c, "PROG_CONFIG_FILE", local_cfg_path)
    DC, PC = DesignConfiguration(), ProjectConfiguration()
    PC.setSimulationSoftware("ANSYS")            # mock speaks ANSYS report format
    PC.setSimulationSoftwarePath("C:/mock/ansysedt.exe")
    SO = MockSimulator(DC, PC, target_freq=TARGET_FREQ)
    path = str(tmp_path / "e2e" / "patch.ancat")
    os.makedirs(tmp_path / "e2e")
    AntennaCATProject(DC, PC, SO).createNewProject(path)
    assert af.is_zip_project(path)
    return DC, PC, SO, path


def _design(DC):
    """Design page: parameters for a rectangular patch + generated script."""
    DC.designParams = pd.DataFrame({
        "param": ["patch_L", "patch_W", "feed_x", "sub_h"],
        "value": [26.0, 37.0, 6.0, 1.6],
        "unit": ["mm", "mm", "mm", "mm"],
    })
    DC.simulationSettings.loc[0, "simulation_frequency"] = TARGET_FREQ
    from simulation_integrator.ANSYS.templateGen_Design import DesignTemplate
    dt = DesignTemplate(fullPath="C:/fake/project/dir/patch.aedt")
    dt.clearTemplateScript()
    dt.addCommentsToFile("headless e2e")
    port = dt.getModalPortText(startX=-1.5, startY=0.0, startZ=0.0, stopX=1.5, stopY=0.0, stopZ=1.6, units="mm")
    assert port and "np." not in port
    DC.designScript = dt.getTemplateScript() + [port]
    DC.simulationScript = ["# sim setup\n"]
    DC.reportsScript = ["# reports\n"]


def _controllable_params():
    """page_optimizer.check_and_set_optimizer_params: one column per design
    parameter, rows [original, unit, lower, upper, ignore]."""
    df = pd.DataFrame({})
    df["patch_L"] = pd.Series([26.0, "mm", 22.0, 34.0, False])
    df["patch_W"] = pd.Series([37.0, "mm", 30.0, 45.0, False])
    df["feed_x"] = pd.Series([6.0, "mm", 2.0, 14.0, False])
    df["sub_h"] = pd.Series([1.6, "mm", 1.6, 1.6, True])     # ignored
    return df


def _optimizer_params(name=c.OPT_PSO_BASIC, **kw):
    p = build_params(name, **kw)
    # overwrite the analytic-problem fields with the antenna problem
    p["lower_bounds"] = [[22.0, 30.0, 2.0]]
    p["upper_bounds"] = [[34.0, 45.0, 14.0]]
    p["target_values"] = [[-30.0]]
    p["target_threshold"] = [["≤"]]
    p["target_metrics"] = [["S_11"]]
    p["num_output"] = [1]
    return p


def _configure_integrator(DC, PC, SO, name=c.OPT_PSO_BASIC, **kw):
    """Exactly the call sequence page_optimizer makes before 'Run'."""
    integ = OptimizerIntegrator(FakeGuiParent(), DC, PC, SO)
    driver = HeadlessDriver(integ)
    integ.setControllableParams(_controllable_params())
    params = _optimizer_params(name, **kw)
    DC.setOptimizerParameters(params)
    PC.setOptimizerSelection(name)
    integ.setOptimizerParams(params)
    integ.setDataCollectionBools(True, True, True)
    msg = integ.selectOptimizer(name)
    assert integ.OO is not None, msg
    integ.enableRun()
    return integ, driver


@pytest.fixture
def local_cfg(tmp_path):
    return str(tmp_path / "config_local.json")


def _s11_at_target(SO, integ):
    """dB(S11) at the target frequency for the optimizer's best geometry.
    (In threshold mode get_optimized_outs() is the distance-to-threshold,
    epsilon when met, so judge the physics instead.)"""
    L, W, feed = (float(v) for v in np.ravel(integ.OO.get_optimized_soln()))
    s11 = SO.physics.s11_db(L, W, feed)
    idx = int(np.argmin(np.abs(SO.physics.freqs - SO.target_freq)))
    return float(s11[idx])


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------

def test_full_run_converges_against_mock_simulator(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, max_iterations=400, tolerance=0.5)

    integ.run()
    driver.pump()

    assert SO.run_count > 5, "simulator was never driven"
    assert integ.OO.checkOptimizerComplete() or integ.stopBool
    best = _s11_at_target(SO, integ)
    assert best <= -20.0, f"did not find a matched patch: best S11 {best} dB"
    assert float(np.ravel(integ.OO.get_optimized_outs())[0]) < 1e-9   # threshold met -> epsilon
    # the integrator wrote the per-iteration optimizer script and the logs
    assert os.path.isfile(integ.optimizerScriptPath)
    assert os.path.isfile(os.path.join(SO.dataDir, "Modal S Parameter Rectangular Plot.csv"))
    # ignored parameter never reached the simulator; controlled ones did
    assert "sub_h" not in SO.params and set(SO.params) == {"patch_L", "patch_W", "feed_x"}


def test_save_mid_run_reopen_and_resume(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, max_iterations=400, tolerance=0.5)

    # run part way, then "Save" (what gui_main.saveProject does, with OO)
    integ.run()
    driver.pump(until=lambda i: i.simulationCounter >= 25)
    assert not integ.OO.checkOptimizerComplete()
    saved_best = float(np.ravel(integ.OO.get_optimized_outs())[0])   # distance-to-threshold
    saved_sims = integ.simulationCounter
    AntennaCATProject(DC, PC, SO, OO=integ).saveProject()

    loaded = af.load_project(path)
    assert loaded.manifest["optimizer"]["run_status"] == "in_progress"
    assert loaded.manifest["optimizer"]["name"] == c.OPT_PSO_BASIC
    assert loaded.checkpoint is not None

    # "another session": fresh objects, open, Resume
    DC2, PC2 = DesignConfiguration(), ProjectConfiguration()
    SO2 = MockSimulator(DC2, PC2, target_freq=TARGET_FREQ)
    acp = AntennaCATProject(DC2, PC2, SO2)
    assert acp.openExistingProject(path), acp.lastError
    assert PC2.getSimulationSoftwarePath() == "C:/mock/ansysedt.exe"   # from config_local.json
    assert PC2.getOptimizerSelection() == c.OPT_PSO_BASIC
    assert DC2.designScript == DC.designScript
    assert acp.getRunStatus() == "in_progress"

    integ2 = OptimizerIntegrator(FakeGuiParent(), DC2, PC2, SO2)
    driver2 = HeadlessDriver(integ2)
    integ2.setControllableParams(_controllable_params())
    integ2.setOptimizerParams(DC2.getOptimizerParameters())
    integ2.setDataCollectionBools(True, True, True)
    integ2.selectOptimizer(PC2.getOptimizerSelection())
    integ2.enableRun()
    integ2.pendingCheckpoint = acp.getOptimizerCheckpoint()      # the Resume choice

    integ2.run()
    driver2.pump()

    assert integ2.pendingCheckpoint is None, "checkpoint was not consumed on first run"
    best2 = float(np.ravel(integ2.OO.get_optimized_outs())[0])
    assert best2 <= saved_best + 1e-9, "resumed run regressed below the saved best"
    assert _s11_at_target(SO2, integ2) <= -20.0
    assert SO2.run_count < saved_sims + 400, "resume did not shorten the run"


def test_open_failure_does_not_touch_live_project(tmp_path, local_cfg, monkeypatch, repo_root_cwd):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    bad = str(tmp_path / "e2e" / "corrupt.ancat")
    data = open(path, "rb").read()
    open(bad, "wb").write(data[: len(data) // 3])
    acp = AntennaCATProject(DC, PC, SO)
    assert acp.openExistingProject(bad) is False
    assert acp.lastError and "validation" in acp.lastError.lower()
    assert len(DC.designScript) > 1 and PC.getProjectName() == "patch.ancat"


@pytest.mark.parametrize("name", [c.OPT_PSO_PYTHON, c.OPT_CAT_SWARM, c.OPT_CHICKEN_SWARM])
def test_other_swarms_drive_the_simulator(name, tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, name, max_iterations=60, tolerance=0.5)
    integ.run()
    driver.pump(until=lambda i: i.simulationCounter >= 30)
    assert SO.run_count >= 30
    assert np.isfinite(float(np.ravel(integ.OO.get_optimized_outs())[0]))


def test_each_point_is_scored_with_its_own_result(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    """Regression for the one-call-per-iteration loop, which handed the
    optimizer the PREVIOUS point's simulation result for the CURRENT point.
    With the two-phase handshake the committed fitness must be the physics of
    the very geometry that was proposed."""
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, c.OPT_PSO_BASIC, max_iterations=40, tolerance=0.5)

    committed = []          # (geometry, F) pairs the optimizer actually commits
    from optimizers.PSO_BASIC.pso_basic import particle_swarm as ps   # swarm is built on first run
    orig_eval = ps.swarm.objective_function_evaluation

    def spy(self, Fvals, targets):
        committed.append((tuple(float(v) for v in np.ravel(self.M[self.current_particle])),
                          float(np.ravel(Fvals)[0])))
        return orig_eval(self, Fvals, targets)
    monkeypatch.setattr(ps.swarm, "objective_function_evaluation", spy)

    integ.run()
    driver.pump(until=lambda i: i.simulationCounter >= 12)
    assert len(committed) >= 10
    idx = int(np.argmin(np.abs(SO.physics.freqs - SO.target_freq)))
    for geo, F in committed:
        truth = float(SO.physics.s11_db(*geo)[idx])
        assert abs(F - truth) < 0.05, f"geometry {geo} committed with F={F}, its own S11 is {truth}"


# ---------------------------------------------------------------------------
# on-disk layout: per-run folders, CSV logs, archived sim exports, rename
# ---------------------------------------------------------------------------

def test_run_folder_layout_and_logs(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    import csv
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, c.OPT_PSO_BASIC, max_iterations=60, tolerance=0.5)
    integ.run()
    driver.pump(until=lambda i: i.simulationCounter >= 6)

    run_dir = integ.getRunDir()
    assert integ.getRunId().startswith("run_")
    assert os.path.dirname(run_dir) == os.path.join(PC.getOptimizerDirectory(), c.OPT_PSO_BASIC)
    assert os.path.isfile(os.path.join(run_dir, "optimizer_script.py"))
    assert os.path.isdir(os.path.join(run_dir, "sim")) and os.path.isdir(os.path.join(run_dir, "logs"))
    # raw simulator exports archived per simulation (saveReportData=True)
    archived = sorted(d for d in os.listdir(os.path.join(run_dir, "sim")) if d.startswith("iter_"))
    assert archived[:3] == ["iter_0001", "iter_0002", "iter_0003"]
    assert os.path.isfile(os.path.join(run_dir, "sim", "iter_0001", "Modal S Parameter Rectangular Plot.csv"))

    # optimizer-log.csv: real CSV, one header, x paired with ITS OWN F
    with open(os.path.join(run_dir, "logs", "optimizer-log.csv"), newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0][:3] == ["simulation", "timestamp", "elapsed_s"]
    assert rows[0][3:] == ["patch_L", "patch_W", "feed_x", "S_11"]
    assert len(rows) >= 6 and all(len(r) == len(rows[0]) for r in rows)
    idx = int(np.argmin(np.abs(SO.physics.freqs - SO.target_freq)))
    for r in rows[1:]:
        L, W, feed, F = (float(v) for v in r[3:])
        assert abs(F - float(SO.physics.s11_db(L, W, feed)[idx])) < 0.05
        assert "[" not in "".join(r) and "np." not in "".join(r)
    with open(os.path.join(run_dir, "logs", "convergence-log.csv"), newline="") as f:
        conv = list(csv.reader(f))
    assert conv[0] == ["simulation", "iteration", "best_eval"] and len(conv) >= 6

    # a second run of the same optimizer gets its own folder; the first is untouched
    n_before = len(rows)
    integ2, driver2 = _configure_integrator(DC, PC, SO, c.OPT_PSO_BASIC, max_iterations=60, tolerance=0.5)
    integ2.run()
    driver2.pump(until=lambda i: i.simulationCounter >= 3)
    assert integ2.getRunDir() != run_dir
    with open(os.path.join(run_dir, "logs", "optimizer-log.csv"), newline="") as f:
        assert len(list(csv.reader(f))) == n_before


def test_resume_continues_same_run_folder(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ, driver = _configure_integrator(DC, PC, SO, c.OPT_PSO_BASIC, max_iterations=400, tolerance=0.5)
    integ.run()
    driver.pump(until=lambda i: i.simulationCounter >= 10)
    AntennaCATProject(DC, PC, SO, OO=integ).saveProject()
    assert af.load_project(path).manifest["optimizer"]["run_id"] == integ.getRunId()

    DC2, PC2 = DesignConfiguration(), ProjectConfiguration()
    SO2 = MockSimulator(DC2, PC2, target_freq=TARGET_FREQ)
    acp = AntennaCATProject(DC2, PC2, SO2)
    assert acp.openExistingProject(path)
    assert acp.getRunId() == integ.getRunId()
    # derived flags (item 5): script arrays present -> created flags true
    assert PC2.getDesignScriptCreatedBool() is True

    integ2 = OptimizerIntegrator(FakeGuiParent(), DC2, PC2, SO2)
    driver2 = HeadlessDriver(integ2)
    integ2.setControllableParams(_controllable_params())
    integ2.setOptimizerParams(DC2.getOptimizerParameters())
    integ2.setDataCollectionBools(True, True, True)
    integ2.selectOptimizer(PC2.getOptimizerSelection())
    integ2.enableRun()
    integ2.pendingCheckpoint = acp.getOptimizerCheckpoint()
    integ2.pendingRunId = acp.getRunId()
    integ2.run()
    driver2.pump(until=lambda i: i.simulationCounter >= 5)
    assert integ2.getRunDir() == integ.getRunDir()
    import csv
    with open(os.path.join(integ.getRunDir(), "logs", "optimizer-log.csv"), newline="") as f:
        rows = list(csv.reader(f))
    assert sum(1 for r in rows if r[0] == "simulation") == 1, "header must appear once across resume"


def test_renamed_project_keeps_results_dir(tmp_path, local_cfg, monkeypatch, repo_root_cwd):
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    AntennaCATProject(DC, PC, SO).saveProject()
    results = PC.getResultsDirectory()
    marker = os.path.join(results, "output", "optimizer", "keep.txt")
    os.makedirs(os.path.dirname(marker), exist_ok=True); open(marker, "w").write("x")
    renamed = os.path.join(os.path.dirname(path), "patch_v2.ancat")
    os.rename(path, renamed)
    DC2, PC2 = DesignConfiguration(), ProjectConfiguration()
    acp = AntennaCATProject(DC2, PC2, MockSimulator(DC2, PC2))
    assert acp.openExistingProject(renamed)
    assert PC2.getResultsDirectory() == results          # still "patch/", not "patch_v2/"
    assert PC2.getProjectName() == "patch_v2.ancat"


# ---------------------------------------------------------------------------
# threaded: the real SerialWorker drives loop(); the caller thread stays free
# ---------------------------------------------------------------------------

def test_optimizer_loop_runs_on_worker_thread(tmp_path, local_cfg, monkeypatch, repo_root_cwd, seeded_optimizers):
    import threading
    from helper_func.worker import SerialWorker
    DC, PC, SO, path = _new_project(tmp_path, local_cfg, monkeypatch)
    _design(DC)
    integ = OptimizerIntegrator(FakeGuiParent(), DC, PC, SO)       # NO HeadlessDriver: default scheduling
    private = SerialWorker("e2e-sim")                              # isolate from the shared worker
    integ.schedule = lambda ms, fn: private.schedule(ms, fn)
    integ.setControllableParams(_controllable_params())
    params = _optimizer_params(c.OPT_PSO_BASIC, max_iterations=200, tolerance=0.5)
    DC.setOptimizerParameters(params); PC.setOptimizerSelection(c.OPT_PSO_BASIC)
    integ.setOptimizerParams(params); integ.setDataCollectionBools(True, False, False)
    integ.selectOptimizer(c.OPT_PSO_BASIC); integ.enableRun()

    status_threads = set()
    orig = integ.parent.updateStatusText
    integ.parent.updateStatusText = lambda t: (status_threads.add(threading.current_thread().name), orig(t))

    t0 = time.monotonic()
    integ.run()                                   # returns immediately: first loop() is posted
    assert time.monotonic() - t0 < 0.5
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not (integ.stopBool and private.pending() == 0):
        time.sleep(0.02)
    assert private.drain(5)
    assert integ.stopBool and integ.OO.checkOptimizerComplete()
    assert SO.run_count > 5
    assert "antennacat-e2e-sim" in status_threads          # loop ran on the worker
    assert status_threads <= {"antennacat-e2e-sim", threading.current_thread().name}
    assert _s11_at_target(SO, integ) <= -20.0

    # pause from the "UI" thread while a run is in flight, then resume
    integ.resetVariables(); integ.enableRun(); integ.firstRunBool = True
    integ.run()
    time.sleep(0.05)
    integ.pause()
    assert private.drain(10)
    assert integ.pauseBool and not integ.stopBool
    n_before = SO.run_count
    integ.run()                                   # resumes
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not integ.stopBool:
        time.sleep(0.02)
    assert SO.run_count > n_before
    private.shutdown(wait=True)
