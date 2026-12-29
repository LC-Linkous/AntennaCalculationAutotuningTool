##--------------------------------------------------------------------\
#   'tests/headless/mock_simulator.py'
#
#   A stand-in for the SimulationIntegrator (SO) that behaves like an EM
#   simulator from the optimizer integrator's point of view, with no EM
#   software installed:
#
#     * accepts the parameter edits the integrator generates per iteration
#     * "runs" instantly and writes the two CSV reports the ANSYS data
#       processing code expects ("Antenna Params Table.csv",
#       "Modal S Parameter Rectangular Plot.csv") into the optimizer data dir
#     * answers the status / lock-file / template queries the integrator makes
#
#   The physics is a toy rectangular-patch model: resonance scales as
#   1/(patch length), match depth depends on the inset-feed position. It is
#   smooth and has a known optimum, which is what an end-to-end test needs.
#   Everything downstream of the CSVs (data_processing_ANSYS, the
#   integrator's metric matching, the controllers) is the REAL code.
#
#   Also provides HeadlessDriver: pumps OptimizerIntegrator.loop() through
#   the integrator's `schedule` hook instead of wx.CallLater.
##--------------------------------------------------------------------\

import csv
import os

import numpy as np

C0 = 299_792_458.0


class MockPatchPhysics:
    """dB(S11) sweep + peak gain/directivity/efficiency for (L, W, feed) in mm."""

    def __init__(self, eps_r=4.4, h_mm=1.6, f_lo=1.5e9, f_hi=3.5e9, n_pts=401):
        self.eps_r, self.h = eps_r, h_mm
        self.freqs = np.linspace(f_lo, f_hi, n_pts)

    def resonance(self, L_mm, W_mm):
        eps_eff = (self.eps_r + 1) / 2 + (self.eps_r - 1) / 2 / np.sqrt(1 + 12 * self.h / max(W_mm, 1e-6))
        dL = 0.412 * self.h * (eps_eff + 0.3) * (W_mm / self.h + 0.264) / ((eps_eff - 0.258) * (W_mm / self.h + 0.8))
        return C0 / (2 * (L_mm + 2 * dL) * 1e-3 * np.sqrt(eps_eff))

    def s11_db(self, L_mm, W_mm, feed_mm):
        f0 = self.resonance(L_mm, W_mm)
        # match depth: best when the inset feed is ~30% of L
        mismatch = abs(feed_mm / max(L_mm, 1e-6) - 0.30)
        depth = -35.0 + 120.0 * mismatch           # -35 dB at ideal feed, shallower away
        q = 40.0
        x = (self.freqs - f0) / f0
        lorentz = 1.0 / (1.0 + (2 * q * x) ** 2)
        return -0.5 + (depth + 0.5) * lorentz      # ~-0.5 dB off resonance

    def table(self, L_mm, W_mm, feed_mm, target_freq):
        f0 = self.resonance(L_mm, W_mm)
        detune = abs(target_freq - f0) / target_freq
        gain = 6.5 - 25.0 * detune
        directivity = 7.0
        eff = max(0.05, 0.9 - 3.0 * detune)
        return directivity, gain, eff


class MockSimulator:
    """Duck-types the slice of SimulationIntegrator that OptimizerIntegrator uses."""

    def __init__(self, DC, PC, target_freq=2.45e9, physics=None,
                 param_names=("patch_L", "patch_W", "feed_x")):
        self.DC, self.PC = DC, PC
        self.target_freq = target_freq
        self.physics = physics or MockPatchPhysics()
        self.param_names = param_names
        self.params = {}            # last parameter edit list -> {name: value}
        self.dataDir = None
        self.running = False
        self.run_count = 0
        self.scripts_run = []
        self._param_edit = []
        self._lock = None

    # -- project / SI lifecycle -----------------------------------------
    def openFileSetupSI(self):
        pass

    def getEMSoftwareProjectName(self):
        return os.path.join(self.PC.getResultsDirectory() or ".", "mock_project.aedt")

    def useOpenProjectDesignScript(self, projectPath):
        pass

    def getExpectedScriptFileExtension(self):
        return ".py"

    def getLockFile(self):
        return self._lock or os.path.join(self.PC.getResultsDirectory() or ".", "mock.lock")

    def useDefaultOptimizerReportSimulationOptions(self, optimizerDir):
        self.dataDir = optimizerDir

    # -- parameter edit script -------------------------------------------
    def clearParamEditTemplateScript(self):
        self._param_edit = []

    def paramEditTemplateGen(self, lst):
        # lst: [[name, value, unit], ...] -- same contract as the real SO
        for name, val, unit in lst:
            self.params[name] = float(val)
            self._param_edit.append(f"oDesign.ChangeProperty('{name}', '{val}{unit}')\n")

    def addSaveToParamEditScript(self):
        self._param_edit.append("oProject.Save()\n")

    def getParamEditTemplateScript(self):
        return list(self._param_edit)

    def getReportEditTemplateScript(self):
        return ["oModule.ExportToFile('Antenna Params Table.csv')\n",
                "oModule.ExportToFile('Modal S Parameter Rectangular Plot.csv')\n"]

    # -- running -----------------------------------------------------------
    def runWithScriptAndExit(self, pth, newSession=True):
        assert os.path.isfile(pth), f"integrator must write the script before running: {pth}"
        self.scripts_run.append(pth)
        self.run_count += 1
        self.running = True
        self._write_reports()
        self.running = False          # instant simulator

    def getSimulationRunningBool(self):
        return self.running, True     # (running, noError)

    def checkRunningProcess(self):
        return self.running

    def terminateRunningProcess(self):
        self.running = False

    # -- the "simulation" --------------------------------------------------
    def _current_geometry(self):
        L = self.params.get(self.param_names[0], 28.0)
        W = self.params.get(self.param_names[1], 37.0)
        feed = self.params.get(self.param_names[2], 8.0)
        return L, W, feed

    def _write_reports(self):
        os.makedirs(self.dataDir, exist_ok=True)
        L, W, feed = self._current_geometry()
        s11 = self.physics.s11_db(L, W, feed)
        with open(os.path.join(self.dataDir, "Modal S Parameter Rectangular Plot.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Freq [GHz]", "dB(S(1,1)) []"])
            for fr, s in zip(self.physics.freqs, s11):
                w.writerow([f"{fr / 1e9:.6f}", f"{s:.6f}"])
        d, g, e = self.physics.table(L, W, feed, self.target_freq)
        with open(os.path.join(self.dataDir, "Antenna Params Table.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Freq [GHz]", "dB(PeakDirectivity) []", "dB(PeakGain) []", "TotalEfficiency []", "BeamArea []"])
            w.writerow([f"{self.target_freq / 1e9:.6f}", f"{d:.6f}", f"{g:.6f}", f"{e:.6f}", "1.0"])


class HeadlessDriver:
    """Replaces wx.CallLater for OptimizerIntegrator: queue + synchronous pump."""

    def __init__(self, integrator):
        self.integrator = integrator
        self.queue = []
        integrator.schedule = self.schedule

    def schedule(self, millis, fn):
        self.queue.append(fn)

    def pump(self, max_calls=100_000, until=None):
        """Run queued loop() calls until the queue drains (optimizer stopped /
        converged / paused) or `until(integrator)` returns True."""
        calls = 0
        while self.queue and calls < max_calls:
            if until is not None and until(self.integrator):
                return calls
            fn = self.queue.pop(0)
            fn()
            calls += 1
        if calls >= max_calls:
            raise RuntimeError("headless pump did not drain: optimizer never stopped")
        return calls
