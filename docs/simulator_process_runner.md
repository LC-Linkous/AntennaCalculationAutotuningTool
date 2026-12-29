# Simulator process management: what changed, why, and where to look first

**Status:** changed December 2026 (commit "Phase 5: no wx outside src/gui").
**Risk:** HIGH. This code decides when AntennaCAT believes an EM simulation
is running, when it may launch the next one, and when it kills one. It was
tuned by hand against HFSS 2021–2025 on Windows 10/11 and the timings are
empirical. If optimizer runs start double-launching, hanging on "simulation
running", or killing HFSS mid-solve after any update, **start here.**

This document records, line by line, what the pre-change code did and what the
post-change code does, so the two can be compared without `git blame`.

---

## 1. One-paragraph summary

Before: each of the five `simIntegrator_<SIM>.py` classes carried its own copy of
`runProcess / checkRunningProcess / getSimulationRunningBool / markProcessFinished /
terminateRunningProcess` plus (ANSYS only) two batch polling loops, and imported
`wx` for a "stop and restart?" dialog and `CallLater`. After: that logic lives once
in `src/simulation_integrator/process_runner.py` (`SimulatorProcess`, `BatchRunner`).
Each integrator holds `self.process = SimulatorProcess(...)` and its old methods are
one-line forwarders. **The command lines, the status codes, the return contract and
the ANSYS timings are unchanged.** What moved is *where the `Popen` object is kept*
(`self.p` → `self.process.p`) and *who shows the dialog* (`ui_hooks.ask_yes_no`
instead of `wx.MessageDialog`).

---

## 2. Who calls what (unchanged call graph, new implementation)

```text
 src/gui (wx)                                core (no wx)
 ------------                                ------------------------------------------------------------
 page_simulation ---- runWithScript -------> |                                                          |
 page_batch --------- runBatchAndExit -----> |  SimulationIntegrator facade (simulation_integrator.py)  |
                                             |      forwards every call 1:1 to self.SO                  |
 optimizer_integrator                        |                                                          |
   runSimulation ---- runWithScriptAndExit ->|                                                          |
   loop ------------- getSimulationRunningBool                                                          |
   checkIfComplete -- terminateRunningProcess|                                                          |
   cleanup ---------- getLockFile ---------> |                                                          |
                                             ------------------------------+-----------------------------
                                                                           |
                                                                           v
                                   simIntegrator_ANSYS / _CST / _COMSOL / _EMPIRE / _FEKO
                                   (templates + command lines; process methods are
                                    one-line wrappers onto self.process / self.batch)
                                              |                          |
                                              | runWithScript*           | runBatchAndExit / AndWait
                                              v                          v
                                   SimulatorProcess  <-------------  BatchRunner
                                   (process_runner.py)    start()   (process_runner.py)
                                     |          |                        |
                                     |          | on conflict:           | every 5000 ms:
                                     |          | ui_hooks.ask_yes_no    | ui_hooks.schedule
                                     v          v                        v
                              subprocess.Popen   helper_func/ui_hooks  (defaults: log, None, Timer)
                               (ansysedt.exe)            ^
                                                         | installed at startup by
                                                 gui/ui_hooks_wx.py  (wx.MessageDialog, wx.CallLater)
```

Nothing above the facade changed. The facade did not change. The integrators'
*method names* did not change. Everything below the integrators is new code with
the old behaviour.

---

## 3. Status codes: the contract the optimizer loop depends on

`checkRunningProcess()` (now `SimulatorProcess.status()`) returns:

| value | meaning | source |
|---|---|---|
| `-1` | no process: never started, or finished and cleared | `NO_PROCESS` sentinel |
| `None` | running | `Popen.poll()` returned `None` |
| `0` | exited cleanly — **reported once**, then the next call returns `-1` | `poll()` → `mark_finished()` |
| other int | exited with that return code | `poll()` |

`getSimulationRunningBool()` (now `running_bool()`) maps that to the pair the
optimizer loop uses, `(simRunningBool, noError)`:

| `status()` | returns | old code |
|---|---|---|
| `-1` | `(False, True)` | identical |
| `None`, `1`, `0` | `(True, True)` | identical |
| anything else | `(False, False)` and logs "abnormal termination" | identical, **plus** the process is now cleared so the next poll is `(False, True)` instead of reporting the same error forever |

```text
                    construct
                        |
                        v
                 +-------------+     start(cmds): Popen, then sleep(startup_grace_s)
         +------>| NO_PROCESS  |-------------------------------------------------+
         |       |  status()=-1|                                                 |
         |       +-------------+                                                 v
         |          ^   ^   ^                                            +-------------+
         |          |   |   |            status() -> None (poll None)    |   RUNNING   |<---+
         |          |   |   +--------------------------------------------|  status()=  |    | status()
         |          |   |     terminate(): p.terminate(), sleep(5 s)     |    None     |----+
         |          |   |                                                +------+------+
         |          |   |                                                  |         |
         |          |   |   poll() == 0                                    |         |  poll() == n != 0
         |          |   |   status() returns 0 ONCE, then mark_finished()  |         |
         |          |   +--------------------------------------------------+         v
         |          |                                                        +--------------+
         |          |   running_bool(): logs "abnormal termination (rc n)",  |   EXITED_N   |
         |          +--------------------------------------------------------|  status()=n  |
         |                 returns (False, False) ONCE, then clears          +--------------+
         |
         +--- terminate() while NO_PROCESS: no-op
```

The one behavioural delta is the `EXITED_N → NO_PROCESS` edge. Old code left `self.p`
pointing at the dead process, so every subsequent `getSimulationRunningBool()` kept
returning `(False, False)` and the integrator kept trying "error recovery" (terminate +
re-poll) on a process that was already gone. New code reports the abnormal exit once.
If the old behaviour is ever wanted back, remove the `self.mark_finished()` line in
`running_bool()`.

---

## 4. Launch: `start()` versus the old `runProcess()`

```text
 optimizer loop                SimulatorProcess.start(cmds)                 ui_hooks         subprocess
 --------------                ----------------------------                 --------         ----------
 start([ansysedt,
   -RunScriptAndExit,
   script]) --------------->  stat = status()
                              |
                              |-- stat is None (running) and recheck_wait_s > 0   [ANSYS: 2 s]
                              |      sleep(recheck_wait_s); stat = status()
                              |
                              |-- still running?
                              |      yes --> ask_yes_no("A ANSYS simulation is  -->  GUI: dialog
                              |               still running. Stop it and start       headless: None
                              |               another?")
                              |            True  --> terminate() [sleep terminate_wait_s], continue
                              |            None/False --> log WARNING "launch refused"
   <--- return False ---------|                       return False  (nothing launched)
                              |
                              |-- Popen(cmds, start_new_session=new_session) ------------------>  process
                              |-- sleep(startup_grace_s)                                [ANSYS: 10 s]
   <--- return True ----------+
```

### What the old ANSYS `runProcess` did, step by step

1. `proc = self.checkRunningProcess()`
2. `if proc == None:` (i.e. running) → `time.sleep(2)` → poll again.
   *(Wrapped in a bare `try/except` because comparing an int to `None` was feared to
   throw; it never did. New code just does it.)*
3. `if proc == -1:` → `Popen(cmds, start_new_session=newSession)` → `time.sleep(10)`.
4. `else: pass` — i.e. **if something was running, silently do nothing.** The
   "stop and restart?" dialog was present but commented out.

### What the new `start()` does differently

- Step 4 is no longer silent: it logs a warning and returns `False`. In the GUI it
  first asks the user (the dialog that was commented out, now live again through
  `ui_hooks`). Headless (tests, batch scripts) `ask_yes_no` returns `None` → refuse,
  which is exactly the old ANSYS behaviour.
- `start()` **returns** `True/False`. The old method returned nothing. No caller
  uses the return value yet; the integrator still relies on `getSimulationRunningBool()`
  on the next loop tick, as before.

### The four non-ANSYS integrators

Their `runProcess` had the dialog **live**, not commented out — but nothing could
reach it, because their `runWithScript*` methods were `pass`. They also lacked
`getSimulationRunningBool`, `runBatchAndExit` and `runBatchAndWait` entirely, so
selecting CST/COMSOL/EMPIRE/FEKO and pressing Run would have raised
`AttributeError` from the facade at the first status check. They now have the full
surface via the shared runner; `runWithScript*` log a warning and return `False`
until a real command line is written in `_cmds()`.

---

## 5. Timings (empirical, do not change casually)

| parameter | ANSYS | others | where it was | why it exists |
|---|---|---|---|---|
| `startup_grace_s` | **10 s** | 0 | `time.sleep(10)` after `Popen` in `runProcess` | "give the process 10 seconds to start up properly" — HFSS closes the pipe if polled too early; shorter values caused double launches |
| `recheck_wait_s` | **2 s** | 0 | `time.sleep(2)` before re-polling a running process | "in some instances the pipe closes too fast for the program" |
| `terminate_wait_s` | **5 s** | 5 s | `time.sleep(5)` in `terminateRunningProcess` | "2 seconds was not enough in all cases, but 10 is too much" |
| batch poll | 5000 ms | 5000 ms | `CallLater(5000, …)` in the batch loops | polling interval between queued scripts |

They are constructor arguments of `SimulatorProcess` now and are set in each
integrator's `__init__`:

```python
# simIntegrator_ANSYS.py
self.process = SimulatorProcess("ANSYS", startup_grace_s=10.0, recheck_wait_s=2.0, terminate_wait_s=5.0)
```

`tests/unit/test_sim_integrators_headless.py::test_ansys_keeps_its_startup_timings`
fails if these numbers drift.

**The sleeps are unchanged, but they no longer run on the wx main thread.**
Everything that launches or polls a simulator runs on the shared
`helper_func.worker.get_shared_worker("simulation")` thread (one job at a time):
the optimizer loop (`OptimizerIntegrator.schedule` posts there), `BatchRunner`
ticks, the simulation page's one-shot `runWithScript`, and `killSimulation`'s
terminate. UI updates from that thread go through `ui_hooks.call_on_ui`
(`wx.CallAfter`); questions (`ask_yes_no`, file dialogs) block the worker while
the dialog runs on the main thread. Because the worker is serial, the
SimulatorProcess is still only ever touched by one thread at a time, so no
locking was added to it. If you ever see two "launching" lines within 10 s of
each other in the log, something bypassed the worker (grep for direct
`runWithScript` calls).

---

## 6. Batch runs

Old (ANSYS only): `runBatchAndExit(files)` filled a `Queue`, then
`runBatchLoopAndExit()` did: *if queue not empty → `CallLater(5000, self)`;
if `checkRunningProcess() == -1` → pop a file and `runProcess`.* Note the order:
it re-armed the timer **before** checking whether to launch, and it re-armed even
when the queue was empty but a process was still running (the final poll).

New: `BatchRunner._tick()` does: *if nothing running and queue not empty → launch;
if queue empty **and** nothing running → done; else `ui_hooks.schedule(5000, _tick)`.*
Same cadence, same one-at-a-time behaviour; the only difference is that it stops
re-arming once the last process has exited (the old loop stopped one tick earlier
and could leave the last process unobserved). `numLicenses` is accepted and ignored,
as before (the multi-license parallelism was a TODO then and still is).

```text
 BatchRunner.run(files)            queue = [a.py, b.py, c.py]; _tick()
                                           |
          +--------------------------------+-----------------------------------+
          |                                                                    |
          v                                                                    |
   _tick():                                                                    |
     status() == NO_PROCESS and queue not empty ?                              |
         yes --> start(build_cmds(queue.get()))      (one at a time)           |
     queue empty and status() == NO_PROCESS ?                                  |
         yes --> done = True, log "batch complete", STOP                       |
         no  --> ui_hooks.schedule(5000 ms, _tick) -----------------------------+
                 (wx.CallLater in the GUI; a queue in headless drivers)

 Old loop (ANSYS only) did the same two checks in the opposite order and re-armed the
 timer BEFORE deciding, so it stopped one tick early and could leave the last process
 unobserved. Cadence (5 s) and one-at-a-time behaviour are identical.
```

---

## 7. Where the `Popen` object lives now

| | before | after |
|---|---|---|
| handle | `SimIntegrator_ANSYS.p` (`-1`, `None`, or `Popen`) | `SimIntegrator_ANSYS.process.p` (`NO_PROCESS` or `Popen`) |
| sentinel | literal `-1` | `process_runner.NO_PROCESS` (== -1) |
| batch queue | `SimIntegrator_ANSYS.fileQueue` | `SimIntegrator_ANSYS.batch.queue` |
| license count | `self.numLicense` | unchanged (still on the integrator) |

Anything that reached into `SO.SO.p` directly would break. A grep of `src/` found no
such access outside the integrators themselves.

---

## 8. If something goes wrong: check in this order

1. **Double launch / "simulation already running" warnings in the log** —
   `SimulatorProcess.start()` was asked to launch while `status()` was `None`.
   Check: did the previous process exit? Is `startup_grace_s` still 10 for ANSYS?
   Did someone call `runWithScriptAndExit` from a path other than
   `optimizer_integrator.runSimulation()` (which only launches in the *launch*
   phase of the two-phase handshake)?
2. **Loop stuck on "simulation running"** — `status()` keeps returning `None`.
   HFSS really is running, or the `Popen` handle points at a zombie. Compare
   `process.p.pid` with Task Manager. `terminateRunningProcess()` → `terminate()`
   clears it.
3. **Loop stuck on "error in last simulation run. attempting recovery"** —
   `running_bool()` returned `(False, False)`: the simulator exited with a non-zero
   code. The code is in the log line "abnormal termination (return code N)". This
   is now reported once (see §3); if you see it repeatedly, the simulator is
   genuinely failing each launch — look at the generated script, not here.
4. **HFSS killed mid-solve** — only `terminate()` does that. Callers:
   `optimizer_integrator` error-recovery branch, `checkIfComplete()` overshoot
   kill, and the conflict path in `start()` after a **Yes** answer. Grep the log
   for "launching" and "exception when terminating" around the timestamp.
5. **Nothing launches, no error** — in a headless context `ask_yes_no` is `None`
   and a conflicting launch is refused with a *warning*, not an error. Also check
   `runWithScript*` for CST/COMSOL/EMPIRE/FEKO: they are stubs that return `False`.
6. **Dialog never appears in the GUI** — `gui/ui_hooks_wx.install()` must run
   before any launch; it is called in `GFrame.__init__`. If a new entry point
   constructs integrators without the GUI frame, the defaults (log, `None`) apply.

Tests that pin all of this: `tests/unit/test_process_runner.py` (fake `Popen`,
all status transitions, conflict policy, batch cadence),
`tests/unit/test_sim_integrators_headless.py` (surface + timings),
`tests/integration/test_headless_e2e.py` (the integrator loop driving a mock
simulator end to end).

---

## 9. Appendix A — the pre-change ANSYS block, verbatim

`src/simulation_integrator/ANSYS/simIntegrator_ANSYS.py` at commit `e16ac0e`,
lines 427–560. Kept here so the comparison does not depend on git history.

```python
    def runWithScript(self, sim, newSession=True):
        cmds = [self.simulationSoftwarePath, "-RunScript", sim]
        self.runProcess(cmds, newSession)
      
    def runWithScriptAndExit(self, sim, newSession=True):
        cmds = [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
        self.runProcess(cmds, newSession)
    
    def runBatchAndExit(self, files, numLicenses=1, newSession=True):
        #TODO: add in the multi threading 
        self.fileQueue = Queue()
        [self.fileQueue.put(f) for f in files]
        self.numLicense = numLicenses
        self.runBatchLoopAndExit()

    def runBatchLoopAndExit(self):
        #used CallLater to make this non blocking
        #check if anything left in queue
        if (self.fileQueue.empty() ==False):
            CallLater(5000, self.runBatchLoopAndExit) #1000 = 1 second 
        else:
            logger.info("done looping")
            pass
        #check if sim running
        if self.checkRunningProcess() == -1:
                sim = self.fileQueue.get() #first sim
                cmds = [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
                self.runProcess(cmds, newSession=True)
                logger.info(self.fileQueue)        

    def runBatchAndWait(self, files, numLicenses, newSession=True):
        #TODO: add in the multi threading 
        self.fileQueue = Queue()
        [self.fileQueue.put(f) for f in files]
        self.numLicense = numLicenses
        self.runBatchLoopAndWait()

    def runBatchLoopAndWait(self):
        #used CallLater to make this non blocking
        #check if anything left in queue
        if (self.fileQueue.empty() ==False):
            CallLater(5000, self.runBatchLoopAndWait) #1000 = 1 second 
        else:
            logger.info("done looping")
            pass
        #check if sim running
        if self.checkRunningProcess() == -1:
                sim = self.fileQueue.get() #first sim
                cmds = [self.simulationSoftwarePath, "-RunScript", sim]
                self.runProcess(cmds, newSession=True)
                logger.info(self.fileQueue)

    def runProcess(self, cmds, newSession):
        # time.sleep(3) # wait 3 seconds because in some instances the pipe closes too fast for the program
        proc = self.checkRunningProcess()
        try:
            if (proc == None):
                # wait 2 seconds because in some instances the pipe closes too fast for the program
                time.sleep(2)
                proc = self.checkRunningProcess()  
        except:
            # if proc is an int, the type comparison mismatch might throw an error. 
            # It's not actually an error that needs to be dealt with. Just double checked
            pass
             
        if (proc == -1):
            self.p = subprocess.Popen(cmds, start_new_session=newSession)
            time.sleep(10) # give the process 10 seconds to start up properly
        else: 
            pass
            # dlg = MessageDialog(None, "simulation thread is currently running. Do you want to stop it and start another?\
            #                     If you are getting this in mistake, go to simIntegrator_ANSYS.py and comment out the proc == None option",'Stop simulation?', YES_NO| ICON_QUESTION)
            # result = dlg.ShowModal()
            # if result == ID_YES:
            #     #self.p.kill()
            #     try:
            #        self.p.terminate() 
            #        time.sleep(2) # make sure the process is fully shut down
            #     except Exception as e:
            #         logger.error("EXCEPTION raised when attempting to terminate process. " + str(e))
                
            #     self.p = None
            #     self.p = subprocess.Popen(cmds, start_new_session=newSession)
            #     time.sleep(10) # give the process 10 seconds to start up properly

    def checkRunningProcess(self):
        try:
            stat = self.p.poll()
            #print("stat: " + str(stat))
            if stat == 0:
                self.markProcessFinished()
            return stat
        except:
            return -1
        
    def getSimulationRunningBool(self):
        # interprets the running process values as a bool
        # -1: no simulation created
        #  1: simulation active (some systems)
        # None: running
        # 0: shutting down
        noError = True
        val = self.checkRunningProcess()
        if (val == -1):
            return False, noError
        elif (val == 1) or (val == None) or (val == 0):
            return True, noError
        else:
            logger.error("Abnormal termination in simIntegrator_ANSYS.py")
            return False, False
             
        
    def markProcessFinished(self):
        self.p = -1
        
    def terminateRunningProcess(self):
        # self.p.terminate() 
        # time.sleep(5) # make sure the process is fully shut down. 
        #             # 2 seconds was not enough in all cases, but 10 is too much
        # self.p = -1

        try:
            self.p.terminate() 
        except Exception as e:
            logger.error("exception when attempting to kill thread. no thread to terminate")
            logger.error(e)

        time.sleep(5) # make sure the process is fully shut down. 
        # 2 seconds was not enough in all cases, but 10 is too much
        self.p = -1



if __name__ == "__main__":
```

## 10. Appendix B — the pre-change CST block (representative of CST/COMSOL/EMPIRE/FEKO), verbatim

`src/simulation_integrator/CST/simIntegrator_CST.py` at commit `e16ac0e`,
lines 73–118. Note `runWithScript*` are `pass`, and there is no
`getSimulationRunningBool` / `runBatch*`.

```python
    def runWithScript(self, sim, newSession=True):
        #TODO: update with script command
        
        # cmds = [self.simulationSoftwarePath, "-RunScript", sim]
        # self.runProcess(cmds, newSession)
        pass
      
    def runWithScriptAndExit(self, sim, newSession=True):
        # cmds = [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
        # self.runProcess(cmds, newSession)
        #TODO: update with script command
        pass

    def runProcess(self, cmds, newSession):
        proc = self.checkRunningProcess()
        if proc == -1:
            self.p = subprocess.Popen(cmds, start_new_session=newSession)
        else: 
            dlg = MessageDialog(None, "A simulation thread is currently running. Do you want to stop it and start another?",'Stop simulation?', YES_NO| ICON_QUESTION)
            result = dlg.ShowModal()
            if result == ID_YES:
                #self.p.kill()
                try:
                   self.p.terminate() 
                except Exception as e:
                    print("EXCEPTION raised when attempting to terminate process. " + str(e))
                
                self.p = None
                self.p = subprocess.Popen(cmds, start_new_session=newSession)

    def checkRunningProcess(self):
        try:
            stat = self.p.poll()
            if stat == 0:
                self.markProcessFinished()
            return stat
        except:
            return -1

    def markProcessFinished(self):
        self.p = -1
        
    def terminateRunningProcess(self):
        self.p.terminate()
        self.p = -1
```

## 11. Appendix C — the post-change ANSYS methods

```python
def runWithScript(self, sim, newSession=True):
    cmds = [self.simulationSoftwarePath, "-RunScript", sim]
    return self.process.start(cmds, new_session=newSession)

def runWithScriptAndExit(self, sim, newSession=True):
    cmds = [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
    return self.process.start(cmds, new_session=newSession)

def _batchCmdsAndExit(self, sim):  return [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
def _batchCmdsAndWait(self, sim):  return [self.simulationSoftwarePath, "-RunScript", sim]

def runBatchAndExit(self, files, numLicenses=1, newSession=True):
    self.numLicense = numLicenses
    self.batch = BatchRunner(self.process, self._batchCmdsAndExit)
    self.batch.run(files, numLicenses)

def runBatchAndWait(self, files, numLicenses, newSession=True):
    self.numLicense = numLicenses
    self.batch = BatchRunner(self.process, self._batchCmdsAndWait)
    self.batch.run(files, numLicenses)

# thin wrappers kept for the facade / integrator loop
def runProcess(self, cmds, newSession):   return self.process.start(cmds, new_session=newSession)
def checkRunningProcess(self):            return self.process.status()
def getSimulationRunningBool(self):       return self.process.running_bool()
def markProcessFinished(self):            self.process.mark_finished()
def terminateRunningProcess(self):        self.process.terminate()
```

The full new implementation is `src/simulation_integrator/process_runner.py`
(~150 lines, no wx, injectable `popen` for tests).
