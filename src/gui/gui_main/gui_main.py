##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/gui/gui_main/gui_main.py'
#   Class for GUI layout and basic functionality
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: October 29, 2025
##--------------------------------------------------------------------\

import sys
import os
import wx

import logging
logger = logging.getLogger(__name__)

sys.path.insert(0, './gui')
from gui.gui_main.panel_buttonMenu import ButtonMenuPanel
from gui.gui_main.panel_main import MainPanel
from gui.gui_main.menu_bar import MenuBar

sys.path.insert(0, './simulation_integrator/')
from simulation_integrator.simulation_integrator import SimulationIntegrator
sys.path.insert(0, './project/')
from project.antennaCAT_project import AntennaCATProject

import project.config.antennaCAT_config as c
import helper_func.fileIO_helperFuncs as fIO
from helper_func import diagnostics
from project.config.design_config import DesignConfiguration
from project.config.project_config import ProjectConfiguration

# default frame/panel sizes and visuals
#CHANGE IN CONSTANTS.PY FOR CONSISTENCY ACROSS PROJECT
WIDTH = c.WIDTH
HEIGHT = c.HEIGHT
MAIN_BACKGROUND_COLOR = c.MAIN_BACKGROUND_COLOR
SIDEBAR_COLOR = c.SIDEBAR_COLOR
ANTENNACAT_ICON_FILE = c.ANTENNACAT_ICON_FILE


PROG_DIR_LIST = c.PROG_DIR_LIST
PROG_FILES_LIST = c.PROG_FILES_LIST
PROG_TEMP_PATH = c.PROG_TEMP_PATH

#######################################################################
# Classes for basic GUI frame creation
#######################################################################

class GFrame(wx.Frame):
    def __init__(self, parent, title):
        wx.Frame.__init__(self, parent=parent, title=title, size=(WIDTH, HEIGHT))
        self.SetIcon(wx.Icon(ANTENNACAT_ICON_FILE, wx.BITMAP_TYPE_PNG))
        self.Bind(wx.EVT_CLOSE, self.onClose)

        # core modules have no wx; route their file-IO errors to a dialog here
        fIO.error_hook = lambda msg: wx.MessageBox(msg, 'Error', wx.OK | wx.ICON_ERROR)
        # uncaught exceptions: full traceback is already in the log; tell the user where
        diagnostics.on_uncaught = self.onUncaughtException

        self.DC = DesignConfiguration()
        self.PC = ProjectConfiguration()
        #this is where the initial object is made. can be changed based on loaded sim config settings
        self.SO = SimulationIntegrator(self.DC, self.PC) 

        mb = MenuBar(self)
        self.SetMenuBar(mb) 
        self.panel_btnMenu = ButtonMenuPanel(self)
        self.panel_mainUI = MainPanel(self, self.DC, self.PC, self.SO)

        self.mainSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.mainSizer.Add(self.panel_btnMenu, 0, wx.EXPAND)
        self.mainSizer.Add(self.panel_mainUI, 3, wx.EXPAND)
        self.SetSizer(self.mainSizer)


        #config and check calls
        self.loadAntennaCATSystemFiles()


    #btn events called from children
    def onClose(self, evt=None):
        self.Destroy()
    
    def saveProject(self):
        acp = AntennaCATProject(self.DC, self.PC, self.SO, OO=self.panel_mainUI.getOptimizerIntegrator())
        acp.saveProject() 

    def saveAsProject(self):
        with wx.FileDialog(self, "Save antennaCAT project", wildcard="AntennaCAT files (*.ancat)|*.ancat",
                style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as fileDialog:
            logger.info("user attempt: saveas project")
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                logger.info("user cancelled: saveas project")
                return   # user cancelled
            pathname = fileDialog.GetPath()
            try:
                acp = AntennaCATProject(self.DC, self.PC, self.SO, OO=self.panel_mainUI.getOptimizerIntegrator())
                acp.saveAsProject(pathname)
                logger.info("project saved")
            except Exception as e:
                logger.error(e)   

    def openSettings(self):
        self.panel_btnMenu.btnSettingsClicked()

    # --- Help menu diagnostics -------------------------------------------

    def onUncaughtException(self, exc_type, exc_value, tb, log_file):
        msg = ("AntennaCAT hit an unexpected error:\n\n"
               + f"{exc_type.__name__}: {exc_value}\n\n"
               + f"The full traceback was written to:\n{log_file}\n\n"
               + "Help -> Open Log Folder opens that location. Please attach the log "
               + "(and the project file, if any) to a bug report.")
        try:
            wx.CallAfter(wx.MessageBox, msg, 'Unexpected error', wx.OK | wx.ICON_ERROR)
        except Exception:
            pass

    def openLogFolder(self):
        folder = diagnostics.get_log_dir()
        if not diagnostics.open_folder(folder):
            wx.MessageBox("Log folder:\n" + folder, 'Log folder', wx.OK | wx.ICON_INFORMATION)

    def checkProjectFile(self):
        with wx.FileDialog(self, "Check antennaCAT project file", wildcard="AntennaCAT files (*.ancat)|*.ancat|All files (*.*)|*.*",
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as fileDialog:
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                return
            pathname = fileDialog.GetPath()
        issues = AntennaCATProject.validateProjectFile(pathname)
        if not issues:
            try:
                from project.ancat_format import read_manifest
                m = read_manifest(pathname)
                detail = (f"format v{m.get('format_version')}, saved by AntennaCAT {m.get('app_version')} "
                          f"on {m.get('modified')}\noptimizer: {(m.get('optimizer') or {}).get('name')}, "
                          f"run status: {(m.get('optimizer') or {}).get('run_status')}")
            except Exception:
                detail = ""
            wx.MessageBox("Project file is valid.\n\n" + detail, 'Check Project File', wx.OK | wx.ICON_INFORMATION)
            return
        errors = [str(i) for i in issues if i.severity == "error"]
        warnings = [str(i) for i in issues if i.severity != "error"]
        text = ""
        if errors:
            text += "Errors (file will not open):\n  " + "\n  ".join(errors) + "\n\n"
        if warnings:
            text += "Warnings:\n  " + "\n  ".join(warnings)
        wx.MessageBox(text, 'Check Project File', wx.OK | (wx.ICON_ERROR if errors else wx.ICON_WARNING))
    
    def openHome(self):
        self.panel_btnMenu.btnProjectClicked()

    def btnNewProjectClicked(self, evt=None):
        #called from page_project.py
        #select save location
        with wx.FileDialog(self, "Save antennaCAT project", wildcard="AntennaCAT files (*.ancat)|*.ancat",
                style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as fileDialog:
            logger.info("user attempt: new project")
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                logger.info("user cancelled: new project")
                return   # user cancelled
            pathname = fileDialog.GetPath()
            try:
                acp = AntennaCATProject(self.DC, self.PC, self.SO)
                acp.createNewProject(pathname)
                logger.info("new project created")
                #open settings page to finish the project setup
                self.panel_btnMenu.btnSettingsClicked()
            except Exception as e:
                logger.info(e) 

    def btnOpenProjectClicked(self, evt=None):
        #called from page_project.py
        #TODO:
            # if edits have been made, 
            # prompt to save or discard current design

        # open file browser
        with wx.FileDialog(self, "Open an AntennaCAT project", wildcard="AntennaCAT files (*.ancat)|*.ancat",
                style=wx.FD_OPEN|wx.FD_FILE_MUST_EXIST) as fileDialog:
            logger.info("user attempt: open project")
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                logger.info("user cancelled: open project")
                return     # user cancelled
            # get pathname
            pathname = fileDialog.GetPath()
        #attempt to open
        try:
            self.openProjectCheck(pathname)
        except Exception as e:
            logger.info(e)
           

    def recentProjectClicked (self, pathname):
        #called from page_project notebook
        self.openProjectCheck(pathname)
        

    def openProjectCheck(self, pathname):
        # called by the open file btn and clicking recent from panel
        logger.info("open project selected")
        acp = AntennaCATProject(self.DC, self.PC, self.SO)
        ok = acp.openExistingProject(pathname) #sets PC, DC, and SO -- only if the file validates
        if not ok:
            msg = "Could not open project:\n" + str(acp.lastError or pathname)
            logger.error(msg)
            wx.MessageBox(msg, 'Open Project', wx.OK | wx.ICON_ERROR)
            return

        if acp.openedLegacyProject():
            msg = ("This project uses the old (pickle) AntennaCAT format.\n"
                   "It has been loaded. Save it to upgrade to the new .ancat format.")
            logger.warning("legacy project opened: " + pathname)
            wx.MessageBox(msg, 'Legacy project', wx.OK | wx.ICON_INFORMATION)

        if self.PC.getSimulationSoftwarePath() in (None, ""):
            # machine-local setting is not stored in the project (portable format)
            msg = ("No EM simulation software path is configured on this computer for "
                   + str(self.PC.getSimulationSoftware()) + ".\nSet it in Settings.")
            logger.warning(msg)
            wx.MessageBox(msg, 'Simulation software', wx.OK | wx.ICON_WARNING)

        #apply settings - this is where the bulk of the work is still happening Jul. 2025
        noError = self.applyLoadedProjectSettings()

        # Resume semantics (build plan 2.5): project saved mid-run?
        checkpoint = acp.getOptimizerCheckpoint()
        if checkpoint is not None and acp.getRunStatus() == "in_progress":
            self.offerResumeFromCheckpoint(checkpoint)

        if noError == False:
            # there's been an error, likely with the import of the EM sim software path
            # open settings so the user can fix it
            self.panel_btnMenu.btnSettingsClicked()
        else:
            # trigger design button push to show design page as first page
            self.panel_btnMenu.btnDesignClicked()            

    def offerResumeFromCheckpoint(self, checkpoint):
        """Three-way choice for a project saved mid-optimization."""
        OI = self.panel_mainUI.getOptimizerIntegrator()
        if OI is None:
            return
        it = None
        try:
            it = int(checkpoint.get("iter", [None])[0])
        except Exception:
            pass
        surrogate_note = ""
        try:
            if bool(self.DC.getOptimizerParameters()["use_surrogate_bool"][0]):
                surrogate_note = ("\n\nNote: this run used a surrogate model. The optimizer state is "
                                  "restored, but the surrogate is NOT saved and will be refit from "
                                  "scratch as new simulations come in (cold resume).")
        except Exception:
            pass
        msg = ("This project was saved while an optimization was in progress"
               + (f" (iteration {it})." if it is not None else ".")
               + surrogate_note
               + "\n\nYes: RESUME from the saved checkpoint when Run is pressed."
               + "\nNo: START OVER with the saved optimizer settings."
               + "\nCancel: view only (do not touch optimizer state).")
        dlg = wx.MessageDialog(None, msg, 'Resume optimization?',
                               wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
        result = dlg.ShowModal()
        dlg.Destroy()
        if result == wx.ID_YES:
            OI.pendingCheckpoint = checkpoint
            logger.info("user action: resume optimizer from project checkpoint")
        elif result == wx.ID_NO:
            OI.pendingCheckpoint = None
            logger.info("user action: start optimizer over")
        else:
            logger.info("user action: view only")

    def applyLoadedProjectSettings(self):
        # no PC pass bc it calls UP
        noError = self.panel_mainUI.applyLoadedProjectSettings()
        
        return noError


   
    def loadAntennaCATSystemFiles(self):
        # needs access to self.DC, self.PC, self.SO

        #TODO when AntennaCAT is avilable as an .exe:
            # root folder starts with where the EXE is installed. 
            # shortcut option placed on desktop to exe



        # For when running AntennaCAT in an IDE
            # currently no extra code needed
            # set path vars in config files
            

        # Folders, cache, and error checks for both options
            # directory checking
                # tmp folder (genreal cache)
                # any EM simulation software configs needed (if templates need versioning)
                # last user information for faster project creation


        for dirPath in PROG_DIR_LIST:
            if not os.path.exists(dirPath):
                os.makedirs(dirPath)

        for filePath in PROG_FILES_LIST:
            # NOTE: this should not generate any of the .json files until user config and customization is better set
            print(filePath)
            if not os.path.exists(filePath):
                with open(filePath, 'w') as file:
                    file.write("")




    def clearProjectCache(self):
        #called from settings folder to reset projects that have recurring issues
        msg = "This action will permanently delete the local settings for this project. \n" +\
             "It cannot be undone. Delete project cache?"

        dlg = wx.MessageDialog(None, msg,'Delete Project Cache',wx.CANCEL|wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        result = dlg.ShowModal()
        logger.info("user action: clear project cache prompt")
        if result == wx.ID_OK:
            if os.path.exists(PROG_TEMP_PATH):
                os.remove(PROG_TEMP_PATH)
            output_msg = "Project cache has been cleared"
            logger.info(output_msg)
            self.loadAntennaCATSystemFiles()
        else:
            output_msg = "Project cache has not been deleted"
            logger.info(output_msg)

        return output_msg


    def clearAntennaCATCache(self):
        #called from settings folder to reset projects that have recurring issues
        msg = "This action will permanently delete the local cache and custom settings for AntennaCAT. \n" +\
             "It cannot be undone. Reset AntennaCAT settings?"

        dlg = wx.MessageDialog(None, msg,'Reset AntennaCAT Settings',wx.CANCEL|wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        result = dlg.ShowModal()
        logger.info("user action: reset AntennaCAT settings")
        if result == wx.ID_OK:
            for dirPath in PROG_DIR_LIST:
                if os.path.exists(dirPath):
                    os.remove(dirPath)
            output_msg = "AntennaCAT cache and settings have been reset"
            logger.info(output_msg)
            self.loadAntennaCATSystemFiles()
        else:
            output_msg = "AntennaCAT settings have not been deleted"
            logger.info(output_msg)

        return output_msg