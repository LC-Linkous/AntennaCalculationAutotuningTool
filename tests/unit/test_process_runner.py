##--------------------------------------------------------------------\
#   'tests/unit/test_process_runner.py'
#   SimulatorProcess / BatchRunner with a fake Popen: status codes, the
#   running/noError contract the integrator loop relies on, conflict policy
#   through ui_hooks, and the batch queue through ui_hooks.schedule.
##--------------------------------------------------------------------\

import pytest

from helper_func import ui_hooks
from simulation_integrator.process_runner import NO_PROCESS, BatchRunner, SimulatorProcess


class FakeProc:
    def __init__(self, cmds, start_new_session=True):
        self.cmds, self.rc, self.terminated = cmds, None, False
    def poll(self):
        return self.rc
    def terminate(self):
        self.terminated = True
        self.rc = -15


class FakePopen:
    def __init__(self):
        self.launched = []
    def __call__(self, cmds, start_new_session=True):
        p = FakeProc(cmds, start_new_session)
        self.launched.append(p)
        return p


@pytest.fixture(autouse=True)
def _reset_hooks():
    ui_hooks.reset()
    yield
    ui_hooks.reset()


def _proc(**kw):
    popen = FakePopen()
    sp = SimulatorProcess("TEST", startup_grace_s=0, recheck_wait_s=0, terminate_wait_s=0, popen=popen, **kw)
    return sp, popen


def test_status_lifecycle():
    sp, popen = _proc()
    assert sp.status() == NO_PROCESS and sp.running_bool() == (False, True)
    assert sp.start(["sim.exe", "-RunScriptAndExit", "a.py"]) is True
    assert sp.status() is None and sp.running_bool() == (True, True)
    popen.launched[0].rc = 0                 # clean exit
    assert sp.status() == 0                  # reported once ...
    assert sp.status() == NO_PROCESS         # ... then cleared
    assert sp.running_bool() == (False, True)


def test_abnormal_exit_reports_error_once_then_clears():
    sp, popen = _proc()
    sp.start(["x"])
    popen.launched[0].rc = 3
    assert sp.running_bool() == (False, False)
    assert sp.running_bool() == (False, True)


def test_conflict_default_refuses_without_ui():
    sp, popen = _proc()
    sp.start(["first"])
    assert sp.start(["second"]) is False      # no UI -> ask_yes_no is None -> refuse
    assert len(popen.launched) == 1 and not popen.launched[0].terminated


def test_conflict_yes_replaces_running_process():
    ui_hooks.install(ask_yes_no=lambda text, title="": True)
    sp, popen = _proc()
    sp.start(["first"])
    assert sp.start(["second"]) is True
    assert popen.launched[0].terminated and len(popen.launched) == 2
    assert sp.last_cmds == ["second"]


def test_terminate_is_safe_when_nothing_runs():
    sp, _ = _proc()
    sp.terminate()
    assert sp.status() == NO_PROCESS


def test_batch_runner_feeds_queue_through_schedule():
    ticks = []
    sp, popen = _proc()
    br = BatchRunner(sp, lambda f: ["sim.exe", f], poll_ms=1, scheduler=lambda ms, fn: ticks.append(fn))
    br.run(["a.py", "b.py", "c.py"])
    ticks.pop(0)()                              # first tick launches a.py
    assert [p.cmds[1] for p in popen.launched] == ["a.py"]
    # each tick: finish the current process, next tick launches the next file
    while ticks:
        if popen.launched and popen.launched[-1].rc is None:
            popen.launched[-1].rc = 0
        ticks.pop(0)()
    assert [p.cmds[1] for p in popen.launched] == ["a.py", "b.py", "c.py"]
    assert br.done


def test_ui_hooks_defaults_never_block():
    assert ui_hooks.ask_yes_no("q") is None
    assert ui_hooks.ask_open_file("t") is None
    assert ui_hooks.ask_save_file("t") is None
    ui_hooks.message("hello", "t", "error")   # logs only
    ran = []
    t = ui_hooks.schedule(1, lambda: ran.append(1))
    t.join(2)
    assert ran == [1]
