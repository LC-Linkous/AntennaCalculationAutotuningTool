##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   './src/project/antennaCAT_project.py'
#   Driver for new / open / save / save-as project actions.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\

import os
import logging
import project.config.antennaCAT_config as c
#these actions are broken up for easier future expansion
from project.antennaCAT_new import NewAntennaCATProject
from project.antennaCAT_open import OpenAntennaCATProject
from project.antennaCAT_save import SaveAntennaCATProject
from project import ancat_format

logger = logging.getLogger(__name__)

class AntennaCATProject():
    def __init__(self, DC, PC, SO, OO=None):
        self.DC = DC
        self.PC = PC
        self.SO = SO
        self.OO = OO  # optional optimizer integrator: lets Save include a checkpoint

        self.currentActionObj = None #new, save, open obj switch

    def createNewProject(self, pathname):
        self.currentActionObj = NewAntennaCATProject(self.PC)
        self.currentActionObj.createProjectFile(pathname)
        # write a real (default) project file right away instead of a 0-byte
        # placeholder, so the file is always openable
        SaveAntennaCATProject(self.DC, self.PC, self.SO, self.OO).saveProjectFile()

    def openExistingProject(self, pathname):
        """Returns True on success. On failure PC/DC are untouched and
        self.lastError holds a user-readable message."""
        self.currentActionObj = OpenAntennaCATProject(self.DC, self.PC, self.SO)
        ok = self.currentActionObj.openProjectFile(pathname)
        self.lastError = self.currentActionObj.lastError
        return ok

    def saveProject(self):
        self.currentActionObj = SaveAntennaCATProject(self.DC, self.PC, self.SO, self.OO)
        self.currentActionObj.saveProjectFile()

    def saveAsProject(self, pathname):
        self.currentActionObj = SaveAntennaCATProject(self.DC, self.PC, self.SO, self.OO)
        self.currentActionObj.saveProjectFileAs(pathname)

    # --- helpers for the GUI -------------------------------------------------

    def getOptimizerCheckpoint(self):
        """Checkpoint dict from the last opened project (or None)."""
        if isinstance(self.currentActionObj, OpenAntennaCATProject):
            return self.currentActionObj.getOptimizerCheckpoint()
        return None

    def getRunId(self):
        if isinstance(self.currentActionObj, OpenAntennaCATProject):
            return self.currentActionObj.getRunId()
        return None

    def getRunStatus(self):
        if isinstance(self.currentActionObj, OpenAntennaCATProject):
            return self.currentActionObj.getRunStatus()
        return "not_started"

    def openedLegacyProject(self):
        return isinstance(self.currentActionObj, OpenAntennaCATProject) and \
            self.currentActionObj.isLegacyProject()

    @staticmethod
    def validateProjectFile(pathname):
        """List of ancat_format.Issue -- for a 'Check project file' action."""
        return ancat_format.validate_project(pathname)
