##--------------------------------------------------------------------\
#   'tests/unit/test_sim_integrators_headless.py'
#   Every simulator integrator constructs without wx and exposes the process
#   surface the optimizer loop and the SimulationIntegrator facade call.
##--------------------------------------------------------------------\

import importlib

import pytest

INTEGRATORS = [
    ("simulation_integrator.ANSYS.simIntegrator_ANSYS", "SimIntegrator_ANSYS"),
    ("simulation_integrator.CST.simIntegrator_CST", "SimIntegrator_CST"),
    ("simulation_integrator.COMSOL.simIntegrator_COMSOL", "SimIntegrator_COMSOL"),
    ("simulation_integrator.EMPIRE.simIntegrator_EMPIRE", "SimIntegrator_EMPIRE"),
    ("simulation_integrator.FEKO.simIntegrator_FEKO", "SimIntegrator_FEKO"),
]
SURFACE = ("runWithScriptAndExit", "runBatchAndExit", "runBatchAndWait", "checkRunningProcess",
           "getSimulationRunningBool", "terminateRunningProcess", "markProcessFinished")


@pytest.mark.parametrize("mod,cls", INTEGRATORS)
def test_constructs_headless_with_process_surface(mod, cls, repo_root_cwd):
    m = importlib.import_module(mod)
    assert not hasattr(m, "MessageDialog") and not hasattr(m, "CallLater"), f"{mod} still pulls wx names"
    so = getattr(m, cls)("C:/not/installed/sim.exe", 1)
    for name in SURFACE:
        assert callable(getattr(so, name, None)), f"{cls} missing {name}"
    assert so.getSimulationRunningBool() == (False, True)
    assert so.checkRunningProcess() == -1
    so.terminateRunningProcess()          # no-op when nothing runs
    assert so.getSimulationRunningBool() == (False, True)


def test_ansys_keeps_its_startup_timings(repo_root_cwd):
    from simulation_integrator.ANSYS.simIntegrator_ANSYS import SimIntegrator_ANSYS
    so = SimIntegrator_ANSYS("C:/x/ansysedt.exe", 2)
    assert so.process.startup_grace_s == 10.0 and so.process.recheck_wait_s == 2.0
