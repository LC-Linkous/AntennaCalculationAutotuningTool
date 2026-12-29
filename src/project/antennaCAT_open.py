##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   './src/project/antennaCAT_open.py'
#   Class for opening antennaCAT project
#
#   Format sniffing + decoding lives in project/ancat_format.py. This class
#   validates FIRST and only then applies the loaded state to DC/PC/SO, so a
#   corrupt file can never half-overwrite the live project. Legacy pickle
#   projects are converted in memory and flagged (self.loaded.legacy) so the
#   GUI can prompt the user to save/upgrade.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\

import os
import copy
import logging

import project.config.antennaCAT_config as c
from project import ancat_format
from project import machine_local

logger = logging.getLogger(__name__)

class OpenAntennaCATProject():
    def __init__(self, DC, PC, SO):
        self.DC = DC
        self.PC = PC
        self.SO = SO
        self.loaded = None       # ancat_format.LoadedProject after a successful open
        self.lastError = None    # user-readable message when open fails

    def openProjectFile(self, filepath):
        self.lastError = None
        if not os.path.exists(filepath):
            self.lastError = f"project file not found: {filepath}"
            logger.error(self.lastError)
            return False

        # 1) read + validate without touching DC/PC
        try:
            loaded = ancat_format.load_any(filepath)
        except ancat_format.AncatFormatError as e:
            self.lastError = str(e)
            logger.error(self.lastError)
            return False
        for issue in loaded.issues:
            (logger.warning if issue.severity == "warning" else logger.error)(str(issue))

        # 2) apply. Location fields in PC_import already point at the file's
        #    current location (portable projects), so set paths from them.
        noErrorDC = self.DC.import_DC(copy.deepcopy(loaded.DC_import))
        PC_import = self.fillMissingPCKeys(loaded.PC_import)
        self.deriveCreatedFlagsFromDC(PC_import, loaded.DC_import)
        noErrorPC = self.PC.import_PC(copy.deepcopy(PC_import))
        if not (noErrorDC and noErrorPC):
            self.lastError = "project file loaded but some sections could not be applied (see log)"
            logger.error(self.lastError)

        # 3) machine-local EM software settings for this software family
        try:
            found = machine_local.apply_to_PC(self.PC)
            if not found:
                logger.warning("no machine-local EM software settings stored for "
                               f"{self.PC.getSimulationSoftware()!r}; set them in Settings")
        except Exception as e:
            logger.warning(f"machine-local settings not applied: {e}")

        # 4) SO is rebuilt from PC (it holds live integrator objects, which
        #    are not project state)
        try:
            if self.PC.getSimulationSoftware():
                self.SO.openFileSetupSI()
        except Exception as e:
            logger.error(f"simulation integrator setup failed after open: {e}")

        self.loaded = loaded
        # after these are imported, higher up in the project structure
        # it has to go down the list of major pages and set everything.
        # That does not happen HERE
        return noErrorDC and noErrorPC


    def deriveCreatedFlagsFromDC(self, PC_import, DC_import):
        """The PC 'bool_*Created' flags are set by GUI button handlers and were
        never updated from data, so a saved project could carry a 1 KB design
        script next to designScriptCreated=False. The script arrays in DC are
        the truth: a non-empty array means it was created."""
        def has(key):
            arr = DC_import.get(key, [[]])[0]
            try:
                return bool(len(arr)) and any(str(l).strip() for l in arr)
            except TypeError:
                return False
        mapping = {
            "bool_designScriptCreated": "arr_designScript",
            "bool_simulationConfigCreated": "arr_simulationScript",
            "bool_reportExportConfigCreated": "arr_reportExportScript",
            "bool_parameterEditConfigCreated": "arr_lastParamEditScript",
            "bool_simulationImportedConfigCreated": "arr_importedScript",
        }
        for flag, arr_key in mapping.items():
            if has(arr_key):
                PC_import[flag] = [True]
        # a design config exists if the parameter table has rows
        try:
            dp = DC_import.get("df_designParams", [None])[0]
            if dp is not None and len(dp) > 0:
                PC_import["bool_designConfigCreated"] = [True]
        except TypeError:
            pass

    def getRunId(self):
        if self.loaded is None:
            return None
        return (self.loaded.manifest.get("optimizer") or {}).get("run_id")

    def fillMissingPCKeys(self, PC_import):
        """import_PC is all-or-nothing (one try/except around every key), so a
        portable file -- which deliberately omits machine-local keys -- must be
        topped up with PC's CURRENT values before import."""
        current = self.PC.export_PC()
        merged = dict(PC_import)
        for k, v in current.items():
            merged.setdefault(k, v)
        return merged


    def getOptimizerCheckpoint(self):
        """export_swarm()-style dict from the opened file, or None."""
        return None if self.loaded is None else self.loaded.checkpoint

    def getRunStatus(self):
        if self.loaded is None:
            return "not_started"
        return (self.loaded.manifest.get("optimizer") or {}).get("run_status", "not_started")

    def isLegacyProject(self):
        return bool(self.loaded is not None and self.loaded.legacy)

    def splitPathIntoParts(self, filepath):
        return ancat_format.split_project_path(filepath)
