##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/simulation_integrator/process_runner.py'
#
#   One place for "launch the EM simulator as a subprocess and know whether
#   it is still running". Replaces five copy-pasted runProcess /
#   checkRunningProcess / terminateRunningProcess blocks in the
#   simIntegrator_* classes (which also pulled wx into them for a dialog).
#
#   Status codes are kept exactly as the integrator loop expects them:
#       -1    no process (never started, or finished and cleared)
#       None  running
#       0     exited cleanly (then cleared to -1 by status())
#       other exited with that return code
#
#   Policy for "launch requested while one is running" is a hook
#   (`on_conflict`), default: ask via ui_hooks.ask_yes_no; if there is no UI
#   the answer is None and the new launch is refused (logged). That is what
#   the ANSYS integrator effectively did (its dialog was commented out).
#
#   No wx anywhere in here.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import logging
import subprocess
import time
from queue import Queue

from helper_func import ui_hooks
from helper_func import worker as _worker

logger = logging.getLogger(__name__)

NO_PROCESS = -1


class SimulatorProcess:
    def __init__(self, name="simulator", startup_grace_s=0.0, recheck_wait_s=0.0,
                 terminate_wait_s=5.0, on_conflict=None, popen=subprocess.Popen):
        """
        startup_grace_s   sleep after Popen so the simulator can open its pipe
                          (ANSYS historically needed ~10 s; others 0)
        recheck_wait_s    if the last poll said 'running', wait and poll again
                          before deciding (ANSYS: 2 s)
        terminate_wait_s  sleep after terminate() before clearing
        on_conflict       callable(name) -> True to replace a running process
        popen             injectable for tests
        """
        self.name = name
        self.startup_grace_s = startup_grace_s
        self.recheck_wait_s = recheck_wait_s
        self.terminate_wait_s = terminate_wait_s
        self.on_conflict = on_conflict or self._ask_conflict
        self._popen = popen
        self.p = NO_PROCESS
        self.last_cmds = None
        self.launch_count = 0

    # -- status ------------------------------------------------------------
    def status(self):
        """-1 none | None running | int return code. Clears a clean exit."""
        if self.p is NO_PROCESS or self.p is None or isinstance(self.p, int):
            return NO_PROCESS
        try:
            stat = self.p.poll()
        except Exception as e:
            logger.error(f"{self.name}: poll failed: {e}")
            return NO_PROCESS
        if stat == 0:
            self.mark_finished()
        return stat

    def is_running(self):
        return self.status() is None

    def running_bool(self):
        """(running: bool, noError: bool) -- the integrator loop's contract."""
        val = self.status()
        if val == NO_PROCESS:
            return False, True
        if val is None or val == 1 or val == 0:
            return True, True
        logger.error(f"{self.name}: abnormal termination (return code {val})")
        self.mark_finished()
        return False, False

    def mark_finished(self):
        self.p = NO_PROCESS

    # -- launch / stop -------------------------------------------------------
    def start(self, cmds, new_session=True):
        """Launch unless something is already running. Returns True if launched."""
        stat = self.status()
        if stat is None and self.recheck_wait_s:
            time.sleep(self.recheck_wait_s)
            stat = self.status()
        if stat is not NO_PROCESS and stat is None:
            replace = bool(self.on_conflict(self.name))
            if not replace:
                logger.warning(f"{self.name}: launch refused, a simulation is still running")
                return False
            self.terminate()
        logger.info(f"{self.name}: launching {cmds}")
        self.p = self._popen(cmds, start_new_session=new_session)
        self.last_cmds = list(cmds)
        self.launch_count += 1
        if self.startup_grace_s:
            time.sleep(self.startup_grace_s)
        return True

    def terminate(self):
        if self.p is not NO_PROCESS and self.p is not None and not isinstance(self.p, int):
            try:
                self.p.terminate()
            except Exception as e:
                logger.error(f"{self.name}: exception when terminating process: {e}")
            if self.terminate_wait_s:
                time.sleep(self.terminate_wait_s)
        self.p = NO_PROCESS

    def _ask_conflict(self, name):
        ans = ui_hooks.ask_yes_no(
            f"A {name} simulation is still running. Stop it and start another?", "Stop simulation?")
        return ans is True


class BatchRunner:
    """Feed a queue of script files to a SimulatorProcess one at a time,
    polling through ui_hooks.schedule (wx.CallLater in the GUI)."""

    def __init__(self, process, build_cmds, poll_ms=5000, scheduler=None):
        self.process = process
        self.build_cmds = build_cmds      # callable(script_path) -> cmds list
        self.poll_ms = poll_ms
        # polling + launching happen on the shared 'simulation' worker (the
        # launch sleeps 10 s for ANSYS); pass scheduler=ui_hooks.schedule or a
        # test pump to override
        self.scheduler = scheduler
        self.queue = Queue()
        self.done = True
        self.started = []

    def run(self, files, num_licenses=1):
        # TODO multi-license parallelism (num_licenses) -- sequential for now, as before
        self.queue = Queue()
        for f in files:
            self.queue.put(f)
        self.done = False
        self._schedule(0, self._tick)

    def _schedule(self, ms, fn):
        if self.scheduler is not None:
            self.scheduler(ms, fn)
        else:
            _worker.get_shared_worker("simulation").schedule(ms, fn)

    def _tick(self):
        if self.process.status() == NO_PROCESS and not self.queue.empty():
            script = self.queue.get()
            if self.process.start(self.build_cmds(script)):
                self.started.append(script)
        if self.queue.empty() and self.process.status() == NO_PROCESS:
            self.done = True
            logger.info("batch complete")
            return
        self._schedule(self.poll_ms, self._tick)
