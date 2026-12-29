##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   './src/project/antennaCAT_save.py'
#   Class for saving antennaCAT projects
#
#   The on-disk format lives in project/ancat_format.py (zip + JSON).
#   This class only decides WHERE to save and what optimizer checkpoint,
#   if any, to include. Machine-local EM software settings are written to
#   config_local.json instead of into the project.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\


import os
import logging

import project.config.antennaCAT_config as c
from project import ancat_format
from project import machine_local

logger = logging.getLogger(__name__)

DIR_LIST = c.DIR_LIST

class SaveAntennaCATProject():
    def __init__(self, DC, PC, SO, OO=None):
        self.DC = DC
        self.PC = PC
        self.SO = SO # kept for API compatibility; SO state is rebuilt from PC on open
        self.OO = OO # optional optimizer integrator/controller for checkpointing

    def saveProjectFile(self):
        #checks file exists
        projectDir = self.PC.getProjectDirectory() # base directory for file and results dir
        projectFile = self.PC.getProjectName()
        resultsDir = self.PC.getResultsDirectory() #the project export file base dir
        if projectDir is None or projectFile is None:
            raise ancat_format.AncatFormatError("No project location set. Use Save As to choose one.")
        filepath = os.path.join(projectDir, projectFile)

        #check if directories exist for results. create if needed
        self.checkProjectDirsExist(resultsDir)

        self.writeProject(filepath)


    def saveProjectFileAs(self, filepath):
        #make new project
        resultsDir, projDir, catFile = self.splitPathIntoParts(filepath)
        # make main project directory + subdirectories used by project
        os.makedirs(resultsDir, exist_ok=True)
        self.checkProjectDirsExist(resultsDir)

        #set the project paths - everything else is optional
        self.PC.setProjectDirectory(projDir)
        self.PC.setResultsDirectory(resultsDir) #full path
        self.PC.setProjectName(catFile)
        self.PC.setFullPath(filepath) # this is everything. mostly used for backup if something is weird

        self.writeProject(filepath)


    def writeProject(self, filepath):
        # machine-local EM software settings -> config_local.json (never in the project)
        try:
            machine_local.remember_from_PC(self.PC)
        except Exception as e:
            logger.warning(f"could not store machine-local settings: {e}")

        checkpoint, iteration, status = self.collectOptimizerCheckpoint()
        run_id = getattr(self.OO, "runId", None) if self.OO is not None else None
        ancat_format.save_project(filepath, self.DC, self.PC,
                                  checkpoint=checkpoint,
                                  checkpoint_iteration=iteration,
                                  run_status=status,
                                  run_id=run_id if checkpoint is not None else None)


    def collectOptimizerCheckpoint(self):
        """(export dict | None, iteration | None, run_status). Only when an
        optimizer object was handed in and has run at least one iteration."""
        OO = self.OO
        if OO is None:
            return None, None, "not_started"
        try:
            iteration = int(getattr(OO, "iteration", 0) or 0)
            ctl = getattr(OO, "OO", OO)   # integrator -> controller, or a controller directly
            if iteration <= 0 or ctl is None or not hasattr(ctl, "get_export_configuration"):
                return None, None, "not_started"
            state = ctl.get_export_configuration()
            if not state:
                logger.warning("optimizer has no exportable state (export_configuration() is empty); saving without checkpoint")
                return None, None, "not_started"
            try:
                ancat_format.dumps(state)  # must be JSON-safe; live objects (e.g. MULTIGLODS 'ctl') are not project state
            except TypeError as e:
                logger.warning(f"optimizer checkpoint not JSON-serializable, saving without it: {e}")
                return None, None, "not_started"
            complete = False
            if hasattr(ctl, "checkOptimizerComplete"):
                complete = bool(ctl.checkOptimizerComplete())
            status = "converged" if complete else "in_progress"
            return state, iteration, status
        except Exception as e:
            logger.warning(f"optimizer checkpoint not saved: {e}")
            return None, None, "not_started"


    def splitPathIntoParts(self, filepath):
        return ancat_format.split_project_path(filepath)

    def checkProjectDirsExist(self, newDir):
        # this function checks that needed directories for operation exists,
        # and creates them if they do not
        for dl in DIR_LIST:
            checkDir = os.path.join(newDir, dl)
            os.makedirs(checkDir, exist_ok=True)
