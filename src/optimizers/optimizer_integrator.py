##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   '.src/gui/opimizers/optimizer_integrator.py'
#   Main class for managing the optimizer hooks
#   Scripts are NOT written or read to file in this class
#
#   Author(s): Lauren Linkous (LINKOUSLC@vcu.edu), Jonathan Lundquist
#   Last update: November 2, 2025
##--------------------------------------------------------------------\

import os
import csv
import shutil
import datetime as _dt
from helper_func import ui_hooks   # all UI goes through here; no wx in this module
from helper_func import worker as _worker
import pandas as pd
import numpy as np
import logging
logger = logging.getLogger(__name__)
import time


#debug
import project.config.antennaCAT_config as c
DEBUG = False#c.DEBUG

OPT_SELECTION = c.OPT_SELECTION
OPT_RULES = c.OPT_RULES
OPT_PSO_BASIC = c.OPT_PSO_BASIC
OPT_PSO_PYTHON = c.OPT_PSO_PYTHON
OPT_PSO_QUANTUM = c.OPT_PSO_QUANTUM
OPT_CAT_SWARM = c.OPT_CAT_SWARM
OPT_SAND_CAT_SWARM = c.OPT_SAND_CAT_SWARM
OPT_CAT_QUANTUM = c.OPT_CAT_QUANTUM
OPT_CHICKEN_SWARM = c.OPT_CHICKEN_SWARM
OPT_CHICKEN_2015 = c.OPT_CHICKEN_2015
OPT_CHICKEN_QUANTUM = c.OPT_CHICKEN_QUANTUM
OPT_MULTI_GLODS = c.OPT_MULTI_GLODS
OPT_BAYESIAN = c.OPT_BAYESIAN
OPT_GRID_SWEEP = c.OPT_GRID_SWEEP
OPT_RANDOM_SWEEP = c.OPT_RANDOM_SWEEP

SM_RADIAL_BASIS_FUNC = c.SM_RADIAL_BASIS_FUNC
SM_GAUSSIAN_PROCESS = c.SM_GAUSSIAN_PROCESS
SM_KRIGING = c.SM_KRIGING
SM_POLY_REGRESSION = c.SM_POLY_REGRESSION
SM_POLY_CHAOS_REGRESSION = c.SM_POLY_CHAOS_REGRESSION
SM_KNN = c.SM_KNN
SM_DECISION_TREE_REGRESSION = c.SM_DECISION_TREE_REGRESSION





import helper_func.fileIO_helperFuncs as fIO
# from optimizers.data_interpretation. 
## PSO/SWARM optimizers
from optimizers.PSO_PYTHON.controller_PSO_PYTHON import CONTROLLER_PSO_PYTHON
from optimizers.PSO_BASIC.controller_PSO_BASIC import CONTROLLER_PSO_BASIC
from optimizers.CAT_SWARM.controller_CAT_SWARM import CONTROLLER_CAT_SWARM
from optimizers.SAND_CAT_PYTHON.controller_SAND_CAT import CONTROLLER_SAND_CAT
from optimizers.CHICKEN_SWARM.controller_CHICKEN_SWARM import CONTROLLER_CHICKEN_SWARM
from optimizers.CHICKEN_SWARM_2015.controller_CHICKEN_SWARM_2015 import CONTROLLER_CHICKEN_SWARM_2015
## QUANTUM INSPIRED PSO
from optimizers.PSO_QUANTUM.controller_PSO_QUANTUM import CONTROLLER_PSO_QUANTUM
from optimizers.CAT_SWARM_QUANTUM.controller_CAT_QUANTUM import CONTROLLER_CAT_SWARM_QUANTUM
from optimizers.CHICKEN_SWARM_QUANTUM.controller_CHICKEN_QUANTUM import CONTROLLER_CHICKEN_QUANTUM
#BAYESIAN OPTIMIZERS
from optimizers.BAYESIAN.controller_BAYESIAN import CONTROLLER_BAYESIAN
## MULTI GLODS
from optimizers.MULTI_GLODS.controller_MULTI_GLODS import CONTROLLER_MULTI_GLODS
#from optimizers.GLODS_SURROGATE.controller_GLODS_SURROGATE import CONTROLLER_GLODS_SURROGATE
## OTHERS
from optimizers.SWEEP_PYTHON.controller_SWEEP import CONTROLLER_SWEEP

#SURROGATE MODELS (customization to be added)
from optimizers.surrogate_models.RBF_network import RBFNetwork
from optimizers.surrogate_models.gaussian_process import GaussianProcess
from optimizers.surrogate_models.kriging_regression import Kriging
from optimizers.surrogate_models.polynomial_regression import PolynomialRegression
from optimizers.surrogate_models.polynomial_chaos_expansion import PolynomialChaosExpansion
from optimizers.surrogate_models.KNN_regression import KNNRegression
from optimizers.surrogate_models.decision_tree_regression import DecisionTreeRegression


# selection methods
from optimizers.selection.selection import Selection


# data processing
from data_processing.processing_integrator import DataProcessingIntegrator
from helper_func.numeric_boundary import to_scalar, to_int, to_bool  # numpy-2.x boundary (Phase 1)

class OptimizerIntegrator():
    def __init__(self, parent, DC, PC, SO): 
        # class maybe created before config uploaded
        self.parent = parent #for GUI feed back to status page - might remove
        self.DC = DC
        self.PC = PC
        self.SO = SO
        self.OO = None #optimizer object. to be selcted 
        self.pendingCheckpoint = None # export_swarm() dict from an opened .ancat; applied on first run (Resume)
        self.pendingRunId = None      # run folder the checkpoint belongs to (manifest.optimizer.run_id); Resume appends there
        self.runId = None             # output/optimizer/<OPT>/<runId>/ for the current run
        self.runDir = None
        self.logDir = None
        # loop() re-schedules itself through this hook (ui_hooks.schedule; wx.CallLater in the GUI);
        # a headless driver (tests/headless, batch runs) replaces it with a queue
        # and pumps the loop synchronously. Signature: schedule(millis, callable).
        # Default: the shared 'simulation' SerialWorker, so loop() iterations
        # (optimizer step, simulator launch with its 10 s grace, CSV parsing)
        # run OFF the UI thread, one at a time. Headless drivers replace
        # self.schedule with their own pump (tests/headless).
        self.useWorkerThread = True
        self.schedule = self._schedule_default
        self.DP = None # data processing obj. to be selected

        # default constants that will be worked into configs later
        self.numSigFigs  = 8


        # directories
        self.optimizerDir = None #optimizer directory
        self.dataDir = None #default loc for saving generated data
        self.optimizerScriptPath = None

        # data collection
        self.saveLogBool = True
        self.saveOptimizerData = False
        self.saveReportData = False # this edits the script into the EM software

        # optimizer vals
        self.controllableParams = pd.DataFrame({}) # detected/applied vals from page_optimizer
        self.optimizerParams = pd.DataFrame({}) #params processed for the optimizer
        self.targetMetrics = None # class var so not called once per loop
        self.decimalPrecision = 4 # the default for numbers after the decimal

        self.simRunningBool = False
        self.dataProcessingDone = True
        self.resultReady = False       # processDataFromFiles produced F for the launched point
        self.collectingResult = False  # inside the collect phase of the handshake

        self.enableRunBool = False
        self.firstRunBool = True
        self.pauseBool = False
        self.stopBool = False

        self.F = None
        self.xNames = []
        self.x = []
        self.stepCounter = 0
        self.simulationCounter = 0

        self.best_eval = 999
        self.iteration = 0
        self.soln_x_vals = []
        self.soln_y_vals = []


        self.objectiveFuncCounter = 0

####################################################
# Interfacing with GUI
####################################################
    
    #general output
    def _schedule_default(self, millis, fn):
        if self.useWorkerThread:
            _worker.get_shared_worker("simulation").schedule(millis, fn)
        else:
            ui_hooks.schedule(millis, fn)

    def updateStatusText(self, t):
        # may be called from the worker thread: marshal to the UI (no-op headless)
        ui_hooks.call_on_ui(self.parent.updateStatusText, t)

    #parsing optimizer vals into display:
    def formatOptimizerDataForDisplay(self, dataLst, paramLst):
        t = "\n"
        ctr = 0
        # print("optimizer_integrator.py")
        # print("paramLst")
        # print(paramLst)
        # print("dataLst")
        # print(dataLst)

        for d in dataLst:
            # tmpStr = str(paramLst[ctr]) + ":\t" + str(d[0]) + "\n"
            tmpStr = str(paramLst[ctr]) + ":\t" + str(d) + "\n"
            t = t + tmpStr
            ctr = ctr + 1

        self.updateStatusText(t)

####################################################
# Setting objects in class memory
####################################################

    def setControllableParams(self, df):
        self.controllableParams = df

    def getControllableParams(self):
        return self.controllableParams
    
    def setOptimizerParams(self,df):
        self.optimizerParams = df

    def getOptimizerParams(self):
        return self.optimizerParams

    def setDataCollectionBools(self, saveLog, saveOptimizer, saveData):
        self.saveLogBool = saveLog
        self.saveOptimizerData = saveOptimizer
        self.saveReportData = saveData
    
    def setPrecision(self, n):
        self.decimalPrecision = int(n)
    
    def getPrecision(self):
        return self.decimalPrecision



####################################################
# Reset vars
####################################################

    # full reset
    def resetVariables(self):
        msg = "initializing optimizer statemachine"
        self.updateStatusText(msg)

        self.simRunningBool = False
        self.dataProcessingDone = True
        self.resultReady = False       # processDataFromFiles produced F for the launched point
        self.collectingResult = False  # inside the collect phase of the handshake

        self.enableRunBool = False
        self.firstRunBool = True
        self.pauseBool = False
        self.stopBool = False

        self.F = None
        self.xNames = []
        self.x = []
        self.stepCounter = 0
        self.simulationCounter = 0

    def resetVarsSimError(self):
        msg = "resetting optimizer for error recovery"
        self.updateStatusText(msg)

        self.simRunningBool = False
        self.dataProcessingDone = True

        self.enableRunBool = True
        self.firstRunBool = False
        self.pauseBool = False
        self.stopBool = False

####################################################
# Optimizer selection, management, and setup
####################################################

    def selectOptimizer(self, optimizerSelection):
        return self.selectOptimizerIntegrator(optimizerSelection)
    

    def selectOptimizerIntegrator(self,optimizerSelection):

        # if any of the vars aren't in their "default", then an optimizer config has been run before.
        # reset the bools
        if (self.firstRunBool == False) or (self.pauseBool==True) or (self.stopBool==True) or (self.enableRunBool==True):
                self.resetVariables()
                msg = "resetting AntennaCAT optimizer"
                self.updateStatusText(msg)
                self.firstRunBool = True
                # this probably needs to also trigger some file deletions
                # TODO LATER, when cleaning up file paths
                # attempt to delete lock files
                # delete simulation file


        else:
            # reset anyways just to clear any configs
            self.resetVariables()



        # set up optimizer integrator
        self.OO = self.setOptimizer(optimizerSelection)
        self.setupOptimizerIntegration(optimizerSelection) #setup save directories + SO dirs

        #select the data processor based on the current EM software
        emSoftware = self.PC.getSimulationSoftware()
        self.DP = DataProcessingIntegrator(emSoftware)

        msg = "optimizer set to " + str(optimizerSelection)
        return msg
    

    def setOptimizer(self, optimizerSelection):
        # this is called FIRST by the 'select' button on the panels in the 
        # optimzier notebook to create a CONTROLLER
        # panel_XYZ -> notebook_optimizer -> page_optimizer-> THIS CLASS

        # if a SURROGATE MODEL is used, this will be called a SECOND time
        # by the previously created CONTROLLER. A new controller will be created, 
        # but only to get the optimizer class (via the controller), and have the 
        # optimizer settings unpacked into the df that will be used
        # this DOES NOT need to be called repeatedly, because the class and the df
        # can be REUSED to reset the optimizer when it needs to be created


        OO = None  # explicit: callers must handle unknown selections
        if optimizerSelection == OPT_SELECTION:
           OO = Selection(self.DC, self.PC, self.SO)
        elif optimizerSelection == OPT_RULES:
        #    OO = Rules(self.DC, self.PC, self.SO)
            OO = None
        elif optimizerSelection == OPT_PSO_BASIC:
            OO = CONTROLLER_PSO_BASIC(self)
        elif optimizerSelection == OPT_PSO_PYTHON:
            OO = CONTROLLER_PSO_PYTHON(self)
        elif optimizerSelection == OPT_PSO_QUANTUM:
           OO = CONTROLLER_PSO_QUANTUM(self)
        elif optimizerSelection == OPT_CAT_SWARM:
            OO = CONTROLLER_CAT_SWARM(self)
        elif optimizerSelection == OPT_SAND_CAT_SWARM:
            OO = CONTROLLER_SAND_CAT(self)
        elif optimizerSelection == OPT_CAT_QUANTUM:
            OO = CONTROLLER_CAT_SWARM_QUANTUM(self)
        elif optimizerSelection == OPT_CHICKEN_SWARM:
            OO = CONTROLLER_CHICKEN_SWARM(self)
        elif optimizerSelection == OPT_CHICKEN_2015:
            OO = CONTROLLER_CHICKEN_SWARM_2015(self)
        elif optimizerSelection == OPT_CHICKEN_QUANTUM:
            OO = CONTROLLER_CHICKEN_QUANTUM(self)
        elif optimizerSelection == OPT_MULTI_GLODS:
           OO = CONTROLLER_MULTI_GLODS(self)
        elif optimizerSelection == OPT_BAYESIAN:
            OO = CONTROLLER_BAYESIAN(self)
        # these two are the same controller. 
        # same optimizer, different panel options.
        elif optimizerSelection == OPT_GRID_SWEEP:
           OO = CONTROLLER_SWEEP(self)
        elif optimizerSelection == OPT_RANDOM_SWEEP:
           OO = CONTROLLER_SWEEP(self)
        else:
            logger.error(f"ERROR: unrecognized optimizer object: {optimizerSelection}")
            logger.info("check selection in optimizer_integrator.py")
          
        # NOTE: SURROGATE panel doesn't have it's own selection because it's using other optimizers
        # 

        return OO


    def check_model_approximator(self, SURROGATE_MODEL, INIT_SAMPLES, optimizerParams, is_internal_optimizer=False):
        # SURROGATE MODEL VARS
        # inbuilt error correction here. This will be cleaned up in later versions after some testing.

        sm_approx = None
        noError =  False  # must be changed to True
        errMsg = "no surrogate model approximator selected" #will be overwritten


        if SURROGATE_MODEL == SM_RADIAL_BASIS_FUNC:
            # Radial Basis Function Kernel
            # set kernel specific vars
            # if is_internal_optimizer == False:
            RBF_KERNEL = optimizerParams['rbf_kernel'][0]#options: 'gaussian', 'multiquadric'
            RBF_EPSILON = to_scalar(optimizerParams['rbf_epsilon']) 
            # else:
            #     RBF_KERNEL = optimizerParams['sm_rbf_kernel'][0]#options: 'gaussian', 'multiquadric'
            #     RBF_EPSILON = to_scalar(optimizerParams['sm_rbf_epsilon']) 

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if RBF_KERNEL in ['gaussian', 'multiquadric']:
                pass
            else:
                RBF_KERNEL = 'gaussian'
                msg = "ERROR: unknown RBF kernel. Defaulting to gaussian RBF kernel"
                self.updateStatusText(msg)
           
            # setup
            sm_approx = RBFNetwork(kernel=RBF_KERNEL, epsilon=RBF_EPSILON)  
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES, RBF_KERNEL)

        elif SURROGATE_MODEL == SM_GAUSSIAN_PROCESS:
            # Gaussian Process vars
            # set kernel specific vars
            # if is_internal_optimizer == False:
            GP_NOISE = to_scalar(optimizerParams['gp_noise'])#1e-10
            GP_LENGTH_SCALE = to_scalar(optimizerParams['gp_length_scale']) 
            # else:
            #     GP_NOISE = to_scalar(optimizerParams['sm_gp_noise'])#1e-10
            #     GP_LENGTH_SCALE = to_scalar(optimizerParams['sm_gp_length_scale']) 

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)

            sm_approx = GaussianProcess(length_scale=GP_LENGTH_SCALE,noise=GP_NOISE) 
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        elif SURROGATE_MODEL == SM_KRIGING:
            # Kriging vars
            # set kernel specific vars
            #if is_internal_optimizer == False:
            K_LENGTH_SCALE = to_scalar(optimizerParams['k_length_scale'])# 1.0
            K_NOISE = to_scalar(optimizerParams['k_noise']) # 1e-10
            # else:
            #     K_LENGTH_SCALE = to_scalar(optimizerParams['sm_k_length_scale'])# 1.0
            #     K_NOISE = to_scalar(optimizerParams['sm_k_noise']) # 1e-10               

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 2:
                INIT_SAMPLES = 2
                msg = "WARNING: a minimum number of 2 initial sample(s) must be used for this kernel. Setting minimum to 2."
                self.updateStatusText(msg)
   
            sm_approx = Kriging(length_scale=K_LENGTH_SCALE, noise=K_NOISE)
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        elif SURROGATE_MODEL == SM_POLY_REGRESSION:
            # Polynomial Regression vars
            # set kernel specific vars
            # if is_internal_optimizer == False:
            PR_DEGREE = to_int(optimizerParams['pr_degree'])
            # else:
            #     PR_DEGREE = to_int(optimizerParams['sm_pr_degree'])

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if PR_DEGREE < 1:
                PR_DEGREE = 1
                msg = "WARNING: a polynomial degree must be at least 1. Setting to 1."
                self.updateStatusText(msg)
           
            sm_approx = PolynomialRegression(degree=PR_DEGREE)
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        elif SURROGATE_MODEL == SM_POLY_CHAOS_REGRESSION:
            # Polynomial Chaos Expansion vars
            # set kernel specific vars
            # if is_internal_optimizer == False:
            PC_DEGREE = to_int(optimizerParams['pc_degree'])
            # else:
            #     PC_DEGREE = to_int(optimizerParams['sm_pc_degree'])

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if PC_DEGREE < 1:
                PC_DEGREE = 1
                msg = "WARNING: a polynomial degree must be at least 1. Setting to 1."
                self.updateStatusText(msg)

            sm_approx = PolynomialChaosExpansion(degree=PC_DEGREE)
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        elif SURROGATE_MODEL == SM_KNN:
            # KNN regression vars
            # set kernel specific vars
            # if is_internal_optimizer == False:
            KNN_WEIGHTS = optimizerParams['knn_weights'][0]#options: 'uniform', 'distance'
            KNN_N_NEIGHBORS = to_int(optimizerParams['knn_n_neighbors']) 
            # else:
            #     KNN_WEIGHTS = optimizerParams['sm_knn_weights'][0]#options: 'uniform', 'distance'
            #     KNN_N_NEIGHBORS = to_int(optimizerParams['sm_knn_n_neighbors']) 


            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if KNN_N_NEIGHBORS < 1:
                KNN_N_NEIGHBORS = 1
                msg = "WARNING: a minimum number of 1 neighbors must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if KNN_N_NEIGHBORS < INIT_SAMPLES:
                msg = "WARNING: it is suggested that the number of initial samples be equal to the number of neighbors. \n " +\
                    "This is not a fatal error, but the initial predictions may be incorrect or fail to \n " +\
                    "converge until after meeting the number of neighbors + 1"
            if KNN_WEIGHTS in ['uniform', 'distance']:
                pass
            else:
                KNN_WEIGHTS = 'uniform'
                msg = "ERROR: unknown KNN kernel. Defaulting to uniform KNN kernel"
                self.updateStatusText(msg)
           
            sm_approx = KNNRegression(n_neighbors=KNN_N_NEIGHBORS, weights=KNN_WEIGHTS)
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        elif SURROGATE_MODEL == SM_DECISION_TREE_REGRESSION:
            # Decision Tree Regression vars
            # set kernel specific vars
            # if is_internal_optimizer == False:
            DTR_MAX_DEPTH = to_int(optimizerParams['dtr_max_depth']) 
            # else:
            #     DTR_MAX_DEPTH = to_int(optimizerParams['sm_dtr_max_depth']) 

            # error correction (hardcoded for kernel)
            if INIT_SAMPLES < 1:
                INIT_SAMPLES = 1
                msg = "WARNING: a minimum number of 1 initial sample(s) must be used for this kernel. Setting minimum to 1."
                self.updateStatusText(msg)
            if DTR_MAX_DEPTH < 2:
                DTR_MAX_DEPTH = 2
                msg = "WARNING: the lowest max depth is 2. Setting max depth to 2."
                self.updateStatusText(msg)
          
            sm_approx = DecisionTreeRegression(max_depth=DTR_MAX_DEPTH)
            noError, errMsg = sm_approx._check_configuration(INIT_SAMPLES)

        return sm_approx, noError, errMsg
 


    def openSaved(self):
        # AKA import optimizer state (JSON written by exportOptimizerConfigs,
        # or an optimizer/state/checkpoint_latest.json pulled out of a .ancat)
        if self.OO is None:
            msg = "Select and configure an optimizer before importing a saved state."
            ui_hooks.message(msg, 'Error', 'error')
            return False
        logger.info("user prompt: import optimizer state")
        pathname = ui_hooks.ask_open_file("Import optimizer state", "JSON (*.json)|*.json|All files (*.*)|*.*")
        if not pathname:
            logger.info("user action: cancel")
            return False
        return self.importOptimizerStateFromFile(pathname)


    def importOptimizerStateFromFile(self, pathname):
        from project.ancat_format import loads as _ancat_loads
        try:
            with open(pathname, "r", encoding="utf-8") as f:
                state = _ancat_loads(f.read())
            return self.importOptimizerState(state)
        except Exception as e:
            logger.error("ERROR: optimizer_integrator.py import error")
            logger.error(e)
            ui_hooks.message("Could not import optimizer state:\n" + str(e), 'Error', 'error')
            return False


    def importOptimizerState(self, state):
        """Apply an export_swarm()-style dict (e.g. a .ancat checkpoint) to the
        configured optimizer. Returns True on success."""
        if self.OO is None or state is None:
            return False
        try:
            self.OO.set_import_configuration(state)
            try:
                self.iteration = int(state.get("iter", [self.iteration])[0])
            except Exception:
                pass
            msg = "optimizer state imported (iteration " + str(self.iteration) + ")"
            logger.info(msg)
            self.updateStatusText(msg)
            return True
        except Exception as e:
            logger.error("ERROR: optimizer_integrator.py could not apply imported state")
            logger.error(e)
            return False


    def getOptimizerCheckpoint(self):
        """export_swarm()-style dict for project save, or None before any run."""
        if self.OO is None or self.iteration <= 0:
            return None
        try:
            return self.OO.get_export_configuration()
        except Exception as e:
            logger.error(e)
            return None

    
    def setOptimizerFromPC(self):
        # Setting from loaded project
        #called when antennaCAT project is loaded
        optimizerSelection = self.PC.getOptimizerSelection()
        #select the optimizer
        self.selectOptimizerIntegrator(optimizerSelection) 


    def exportOptimizerConfigs(self):
        # Export state as JSON (same codec as the .ancat checkpoint; pickle retired)
        if self.iteration > 0:
            try:
                from project.ancat_format import dumps as _ancat_dumps
                data = self.OO.get_export_configuration()
                text = _ancat_dumps(data)
                logger.info("user prompt: export optimizer state as json file")
                pathname = ui_hooks.ask_save_file("Export optimizer state", "JSON (*.json)|*.json", "optimizer_state.json")
                if not pathname:
                    logger.info("user action: cancel")
                    return     # user cancelled
                logger.info("user action: export confirmed")
                with open(pathname, "w", encoding="utf-8") as f:
                    f.write(text)
            except Exception as e:
                logger.error("ERROR: optimizer_integrator.py export error")
                logger.error(e)

        else:
            msg = "WARNING: Cannot export optimizer state before optimizer runs. \n" \
            "The optimizer can be paused and the current state saved at anytime."
            ui_hooks.message(msg, 'Error', 'error')



####################################################
# Run, pause, stop events
####################################################

    def enableRun(self):
        #run is not enabled until optimizer errors are handled
        self.enableRunBool = True


    def killSimulation(self):
        # UI-thread entry point. terminate() sleeps 5 s inside SimulatorProcess,
        # so the actual kill is posted to the worker, after any loop iteration
        # that is currently executing there.
        self.pauseBool = True
        msg = "interrupting optimizer..."
        self.updateStatusText(msg)
        self.schedule(0, self._killSimulationNow)

    def _killSimulationNow(self):
        self.simRunningBool, noError = self.checkIfSimulationIsRunning()
        if self.simRunningBool == False:
            msg = "no simulation thread to terminate"
            self.updateStatusText(msg)
            return

        msg = "terminating running simulation..."
        self.updateStatusText(msg)
        # kill simulation
        self.SO.terminateRunningProcess()
        msg = "simulation terminated. optimizer paused"
        self.updateStatusText(msg)
        self.postSimulationCleanup()
        msg = "simulation clean up finished. A new process can be started now"
        self.updateStatusText(msg)


# buttons now control multiple conditions in order to resolve conflicing button events.
# start/stop/run can still be toggled in the statemachine while it is running, but this
# stops a condition where start/pause need to be clicked twice to restart a new run

# Tip: a run can be moved from 'stop' to 'pause' by clicking the pause button. 
# That way you don't have to start a new run if the stop button was clicked by accident

    def pause(self):
        msg = "pause button hit"
        self.updateStatusText(msg)
        self.pauseBool = True
        self.stopBool = False

        
    def stop(self): 
        msg = "stop button hit"
        self.updateStatusText(msg)
        self.stopBool = True
        self.pauseBool = False 
        self.stopLooping()


    def stopLooping(self):
        msg = "initiating stop process"
        self.updateStatusText(msg)
        # todo - if there's system level process that has to happen for some configs


    def run(self):
        msg = "run button hit"
        self.updateStatusText(msg)

        # check if optimizer can even run first
        if self.enableRunBool == False:
            msg = "running is not enabled until after optimizer is configured"
            self.updateStatusText(msg)
            return
        
        # check if resuming from pause.
        # this takes priority over stop in case a run was 'stopped' by accident
        if self.pauseBool == True:
            self.pauseBool = False # LAST EDIT. 
            msg = "resuming previous run"
            self.updateStatusText(msg)
            self.schedule(0, self.loop)
            return
            

        # handle the stop state
        if self.stopBool == True:
            answer = ui_hooks.ask_yes_no("Do you want to start a new run?", 'Optimizer')
            if answer is None:      # no UI (headless/batch): a Run after Stop means a new run
                answer = True
            if answer is True:
                self.resetVariables() # this sets stopBool and pauseBool to false
                self.stopLooping() # this is partially an artifact now, but is hanging around until the state machine is fully stress tested
                msg = "optimizer process stopped"
                self.updateStatusText(msg)
                msg = "begining new run"
                self.updateStatusText(msg)
                self.firstRunBool = True
            else:
                msg = "optimizer is stopped.\n select 'pause' to switch state to paused and then resume, \n or 'run' to start a new run."
                self.updateStatusText(msg)
                return #looping is paused.

        
        # loop by default if none of the above conditions are hit. Posted, not
        # called: the first iteration launches the simulator (blocking grace
        # sleeps inside SimulatorProcess) and must not run on the UI thread.
        self.schedule(0, self.loop)


######################################################
# new run setup
#######################################################

    def firstRun(self):
        msg = "initiating first run setup"
        self.updateStatusText(msg)

        #unpack params into something that can be used by the optimizer
        #try:
        self.F, self.targetMetrics = self.OO.unpackOptimizerParameters(self.optimizerParams, self.processDataAndRunSimulation)
        #except:
            #msg = "ERROR in optimizer_integrater. unable to unpack parameters for the controller"

        # Resume from a project checkpoint (set by the GUI after opening a
        # .ancat whose manifest says run_status == in_progress)
        if self.pendingCheckpoint is not None:
            msg = "resuming optimizer from saved project checkpoint"
            self.updateStatusText(msg)
            self.importOptimizerState(self.pendingCheckpoint)
            self.pendingCheckpoint = None
            resumeRun = self.pendingRunId if (self.pendingRunId and
                        os.path.isdir(os.path.join(self.optimizerDir, self.pendingRunId))) else None
            self.pendingRunId = None
            self.startRun(resumeRun)
        else:
            self.startRun()


        
        self.stepCounter = 0
        self.simulationCounter = 0
        self.firstRunBool = False

        self.xNames = []
        # get names of params optimizer is controlling
        for p in self.controllableParams:
            if self.controllableParams[p][4] == False: # only get params that arent being ignored        
                self.xNames.append(p)     

######################################################
# last run cleanup
#######################################################
                
    def postSimulationCleanup(self, includeComment=True):
        if includeComment == True:
            msg = "checking for lock files..."
            self.updateStatusText(msg)
        # remove lock file if it exists
        lockFilepath = self.SO.getLockFile()
        if DEBUG == True:
            self.updateStatusText("checking lockfilePath in optimizer_integrator:")
            self.updateStatusText(str(lockFilepath))

        if os.path.isfile(lockFilepath) == True:
            self.updateStatusText(str(lockFilepath))
            self.updateStatusText("attempting to remove lockfile")
            os.remove(lockFilepath)
            if os.path.isfile(lockFilepath) == False:
                self.updateStatusText("lockfile removed")

        # Leave this commented out - otherwise it's going to print every time MulitGLODS steps without running a simulation
        # else:  
        #     self.updateStatusText("there are no lockfiles to remove")

    
            
        # reset bools here if unusual behavior is noticed
        # but resetting bools will restart the simulation
        # self.resetVariables()

######################################################
# main looping functions
#######################################################

    def loop(self):
        #check if first loop - setup if needed
        if self.firstRunBool == True:
            self.firstRun()
            msg = "starting optimizer"
            self.updateStatusText(msg)

        #check for stop conditions
        ##user
        if self.pauseBool == True:
            msg = "optimizer paused. press 'start' to resume"
            self.updateStatusText(msg)
            return
        if self.stopBool == True:
            msg = "stopping optimizer"
            self.updateStatusText(msg)
            self.postSimulationCleanup()
            return
        
        ##optimizer
        completeBool = self.checkIfComplete()# check number 1
        if completeBool == True:
            return

        #check if simulation is still running
        # TODO later: more specific error recovery from abnormal termination to reset bools
        self.simRunningBool, noError = self.checkIfSimulationIsRunning()

        if noError == False:
            self.postSimulationCleanup(False) #delete lock file if it exists
            # this lingers sometimes and is not an error
        
        #decide if process and enable step, or pass
        if self.simRunningBool == True:   
            if noError == False: # attempt error recovery           
                msg = "error in last simulation run. attempting recovery"
                self.updateStatusText(msg)
                self.SO.terminateRunningProcess() # force kill simulation thread
                self.resetVarsSimError()
                self.simRunningBool, noError = self.checkIfSimulationIsRunning() # check status
            self.schedule(3000, self.loop) #call 2 seconds later

        else: #simulation not running
            self.postSimulationCleanup(False)
            if self.dataProcessingDone == False:
                msg = "processing simulation data"
                self.updateStatusText(msg)
                self.processDataFromFiles()

                # check if optimizer is complete
                completeBool = self.checkIfComplete()
                # self.updateStatusText("after data process complete bool")
                # self.updateStatusText(completeBool)
                if completeBool == True:
                    return # done
                
                # Schedule next loop to run optimizer step
                self.schedule(50, self.loop)
            else:
                # Data is processed. Two-phase objective handshake:
                #
                #   collect : call_objective(allow_update=True)  -> the optimizer
                #             re-asks for the SAME point; we hand back the result
                #             that processDataFromFiles() just produced for it and
                #             the optimizer commits it.
                #   step    : the optimizer updates from the committed fitness and
                #             proposes the next point.
                #   launch  : call_objective(allow_update=False) -> the optimizer
                #             asks for the NEW point; we write the script and start
                #             the simulation, and the optimizer commits nothing.
                #
                # Before this handshake the loop made ONE call per iteration, which
                # (because the simulation is asynchronous) returned the PREVIOUS
                # point's result for the CURRENT point: every candidate was scored
                # with its predecessor's geometry. See tests/integration/
                # test_headless_e2e.py::test_each_point_is_scored_with_its_own_result.
                self.stepCounter = self.stepCounter + 1
                msg = "optimizer running step " + str(self.stepCounter)
                self.updateStatusText(msg)

                if self.resultReady == True:
                    self.collectingResult = True
                    self.OO.setAllowUpdate(True)
                    self.OO.callObjective()      # obj_func returns the cached result, no launch
                    self.collectingResult = False
                    self.resultReady = False
                    self.onResultCollected()

                    completeBool = self.checkIfComplete()
                    if completeBool == True:
                        return # done

                # the optimizer updates from the committed fitness and sets up
                # the NEXT input to be evaluated
                self.OO.step()

                completeBool = self.checkIfComplete()
                if completeBool == True:
                    return # done

                # launch: ask for the new point without committing a result
                simsBefore = self.simulationCounter
                self.OO.setAllowUpdate(False)
                self.OO.callObjective()

                completeBool = self.checkIfComplete()
                if completeBool == True:
                    return # done

                if self.simulationCounter == simsBefore and self.simRunningBool == False:
                    # The optimizer did not call the objective in its non-committing
                    # phase (e.g. an optimizer whose call_objective(False) returns
                    # early). Nothing is running, so the loop would spin forever.
                    msg = "ERROR: optimizer did not request an evaluation; it needs a " \
                          "synchronous objective, which the simulation loop cannot provide. Stopping."
                    logger.error(msg)
                    self.updateStatusText(msg)
                    self.stopBool = True
                    self.stopLooping()
                    return

                # if it's multiGLODS, we might step 200+ times before running another simulation
                # other optimizers will immediately start a new simulation instance if NEEDED
                self.schedule(50, self.loop) 




        
######################################################
# Optimizer step
#######################################################


    def checkIfComplete(self):
        # when replacing the 'while optimizer not complete' loop logic from the normal optimizer of the operators, 
        # this has to be called after step and after the objective function call to get the potential cases where
        # the optimizer could have converged

        # check if optimizer is complete
        # check before step if the optimizer has converged here. 
        # this is the SAME code as what's above. 
        # if converged, NO callback
        completeBool = self.OO.checkOptimizerComplete()
        if completeBool == True:
            msg = "optimizer converged"
            self.updateStatusText(msg)
            self.stopBool = True # this is the only time the LOOP should force a stop
            self.simRunningBool = False
            self.stopLooping()  #only event not triggered from UI
            msg = "optimizer process stopped"
            self.updateStatusText(msg)
            self.updateSolutionValues()
            self.postSimulationCleanup()
            # any other file clean up will be triggered from here
            # this is situationally rare, but some of the optimizer state machines are out of sync by the nature of how 
            # their original authors coupled the algorithm with the return (typically for mathematical models that didn't require a new thread simulation)
            # if this is the case, kill that simulation thread because the optimization is done
            self.simRunningBool, noError = self.checkIfSimulationIsRunning()
            if self.simRunningBool == False:
                # msg = "optimization done"
                # self.updateStatusText(msg)
                #return completeBool
                pass # this way SOMETHING is always returned
            else:
                msg = "The optimizer has converged, but the optimizer state machine is out of sync. \n this is not a problem! " \
                "Some authors have coupled the data processing and the objective function evaluation in a way we haven't decoupled yet. The results are still accurate!"
                self.updateStatusText(msg)
                msg = "terminating overshoot simulation thread..."
                self.updateStatusText(msg)
                # kill simulation
                self.SO.terminateRunningProcess()
                msg = "overshoot simulation terminated."
                self.updateStatusText(msg)

            msg = "optimization done"
            self.updateStatusText(msg)

        return completeBool



    # def optimizerStep(self): 
    #     # step through optimizer processing
    #     self.stepCounter = self.stepCounter + 1
    #     msg = "optimizer running step " + str(self.stepCounter)
    #     self.updateStatusText(msg)
        

    #     # the way the optimizers work, 
    #     # this will EVALUATE the last optimizer input if it's done,
    #     # AND THEN setup the NEXT input to be evaluated 
    #     self.OO.step()

    #     # check if optimizer is complete
    #     completeBool = self.checkIfComplete()

    #     if completeBool == True:
    #         return completeBool

    #     # call the objective function, control 
    #     # when it is allowed to update and return 
    #     # control to optimizer
    #     self.OO.callObjective()
    #     return False # potentially not done


#######################################################
# Post processing
#######################################################

    # This is the func_F objective function passed into the optimizers
    # x is the horizontal list [x1,x2,x3,x4...] of values, 
    # while numOutVars is a hold over from the individual optimizer implementations
    # thi etains the format, but does not need to be used here
    def processDataAndRunSimulation(self, x, numOutVars=2):

        noError = True
        if self.collectingResult == True:
            # collect phase: the optimizer is re-asking for the point whose
            # simulation just finished. Hand back its result; do NOT launch.
            return self.F, True
        #def processDataAndRunSimulation(self, parent, x):
        #inputs:
        #   parent: the parent class passed through
        #   x:  x vals current params in format [[x1], [x2], [x3]...]

        try:
            # update script tempate
            self.updateOptimizerTemplate(x)
        except Exception as e:
            logger.error("problem with root in optimizer_integrator.py, processDataAndRunSimulation()")
            logger.error("unable to update optimizer template")
            logger.error(e)
            noError = False
            #return self.F, noError



        try:
            #run simulation - this starts the simulation and disowns the thread
            self.runSimulation()  
        except Exception as e:
            logger.error("problem with root in optimizer_integrator.py, processDataAndRunSimulation()")
            logger.error("unable to run simulation")
            logger.error(e)
            noError = False
        return self.F, noError
    


    def processDataFromFiles(self):
        
        #call to the processing class with helper funcs
        #inputs: none, uses default report names
        #output: returns values of parameters to optimizer 

        # self.dataProcessingDone = True # Moved this to later
        F_SHAPE = int(np.prod(np.shape(self.F))) #keep the size of F, but clear it
        
        self.F = np.zeros((F_SHAPE, 1))
        # first run has no data to process
        # return the zeros as a default
        if self.simulationCounter < 1:
            # self.OO.setAllowUpdate(True) #???? had some issue with this as error checking. do NOT set/toggle it here
            return
        
        # # call data processing funcs
        df = self.getDefaultOptimizerSimulationData()
        # this reads in the values AS EXPORTED from the EM simulation software
        # since AntennaCAT doesn't change the settings of the software, the rounding for 
        # sig figs has to happen here.


        msg = "pattern matching targets"
        self.updateStatusText(msg)


        #HERE: all vals are now in an array
        #set vals to F(in order)

        try:
            #get num of entries for one category (everything has the same)
            numVals = len(df['s11'][0])


            self.F = []
            ctr = 0 #only works bc categories are grouped together
            
            for tm in self.targetMetrics[0]:
                if tm == "S_11":
                    valArr = float(df['s11'][0][ctr%numVals])
                elif tm == "Gain":
                    valArr = float(df['gain'][0][ctr%numVals])
                elif tm == "BW":
                    valArr = float(df['bw'][0][ctr%numVals])
                elif tm == "Directivity":
                    valArr = float(df['directivity'][0][ctr%numVals])
                elif tm == "Efficiency":
                    valArr = float(df['efficiency'][0][ctr%numVals])
                ctr = ctr +1
                #self.F.append([np.round(valArr, self.numSigFigs)])
                # the above prints out in the format: Gain:	[np.float64(1.57798301)]
                # convert to float after rounding
                self.F.append([float(np.round(valArr, self.numSigFigs))])
        except:
            logger.error("ERROR: file not exported from EM simulation software correctly. attempting to force re-run simulation")
            logger.error("if issue continues, you may need to restart the program.")
            logger.error("A fix to this is in progress!")
            #TODO


        self.dataProcessingDone = True
        self.resultReady = True
        msg = "done processing data"
        self.updateStatusText(msg)

            
          

    def updateOptimizerTemplate(self, x):
        #inputs: current parameter values x
        #       x vals are in the format [[x1], [x2], [x3]...]
        #outputs: none. saves script to template. uses default paths, etc

        ctr = 0
        lst = [] #array of format [[param, val, unit],[param, val, unit],[param, val, unit]....]
        for p in self.controllableParams:
            if self.controllableParams[p][4] == False: # only get params that arent being ignored             
                paramName = p
                paramVal = float(x[ctr]) #current value from optimizer
                paramUnit = self.controllableParams[p][1] # string unit
                lst.append([paramName, paramVal, paramUnit])
                ctr = ctr + 1

        # update parameters by passing in list of vals to change
        logger.info("update script template")
        self.updateScriptTemplate(lst, self.simulationCounter)
        self.x = x # for the log file


#######################################################
# Optimizer save funcs & directory management
#######################################################

    def setupOptimizerIntegration(self, optimizerSelection):
        # per-optimizer base directory. The per-RUN directories are created in
        # startRun() when a run actually begins (first run / resume), so that
        # two runs of the same optimizer never overwrite each other:
        #
        #   output/optimizer/<OPT>/<run_id>/optimizer_script.<ext>   script for the current iteration
        #                                 /sim/                      simulator report exports (what data_processing reads)
        #                                 /sim/iter_NNNN/            archived copy per simulation (saveReportData)
        #                                 /logs/optimizer-log.csv    one row per simulation: step, x..., F...
        #                                 /logs/convergence-log.csv  iteration, best
        baseDir = self.PC.getOptimizerDirectory()
        self.optimizerDir = os.path.join(baseDir, optimizerSelection)
        os.makedirs(self.optimizerDir, exist_ok=True)
        # placeholders until startRun(); kept non-None so old callers don't break
        self.runId = None
        self.runDir = self.optimizerDir
        self.dataDir = os.path.join(self.optimizerDir, "sim")
        self.logDir = os.path.join(self.optimizerDir, "logs")
        fileExt = self.SO.getExpectedScriptFileExtension()
        self.optimizerScriptPath = os.path.join(self.runDir, "optimizer_script" + str(fileExt))

    def startRun(self, runId=None):
        """Create (or re-enter, on Resume) the run directory and point the
        simulator's report export at it. Called from firstRun()."""
        if runId is None:
            runId = "run_" + _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            while os.path.exists(os.path.join(self.optimizerDir, runId)):
                runId = runId + "a"
        self.runId = runId
        self.runDir = os.path.join(self.optimizerDir, runId)
        self.dataDir = os.path.join(self.runDir, "sim")
        self.logDir = os.path.join(self.runDir, "logs")
        for d in (self.dataDir, self.logDir):
            os.makedirs(d, exist_ok=True)
        fileExt = self.SO.getExpectedScriptFileExtension()
        self.optimizerScriptPath = os.path.join(self.runDir, "optimizer_script" + str(fileExt))
        # the report-export template embeds the export directory: regenerate per run
        self.SO.useDefaultOptimizerReportSimulationOptions(self.dataDir)
        msg = "run directory: " + str(self.runDir)
        self.updateStatusText(msg)

    def getRunId(self):
        return self.runId

    def getRunDir(self):
        return self.runDir

    def getOptimizerDir(self):
            #base optimizer dir
            return self.optimizerDir
    
    def getDataDir(self):
            #optimizer/data dir
            return self.dataDir
    
#######################################################
# integration with simulation object (SO)
#######################################################

    def updateScriptTemplate(self, lst, stpCtr):

        if stpCtr < 1: 
            # the first step includes design and simulation scripts
            # design could be either instructions to build the CAD model, 
            #   or to open a project.
            # the simulation script could be simulation setup or no setup
            designScript = self.DC.getDesignScript()
            # COMMENTED OUT JUST FOR THE RFID RUN
            simulationScript = self.DC.getSimulationScript() #simulation setup

            # # change the paramters by list 
            # self.SO.clearParamEditTemplateScript() #clear previous script
            # self.SO.paramEditTemplateGen(lst) #add param change for 1 iteration of changes
            # # add save to param edit script. then don't save after reports (so don't have to clear reports)
            # self.SO.addSaveToParamEditScript()
            
            # # get param edit script
            # paramEditScript = self.SO.getParamEditTemplateScript()
                
            # # report and export do not need to be updated bc they used the same file names
            # # report creations script (simulation, but without the sim setup)
            # reportScript = self.DC.getReportsScript()
            # # get report export script
            # reportExportScript = self.SO.getReportEditTemplateScript()


            # #write all of them out to file to read 
            # with open("designScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(designScript)

            # with open("simulationScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(simulationScript)

            # with open("paramEditScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(paramEditScript)

            # with open("reportScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(reportScript)

            # with open("reportExportScript.txt", "w") as file:
            #     file.writelines(reportExportScript)

            # # time.sleep(25)

            # # combine scripts
            # #use the spacer to see where each script ends - debug only. 
            # script = designScript + simulationScript + paramEditScript + reportScript + reportExportScript

        else:
            #change the design script to be an 'open project' script. (this works for all options, new and imported)
            projectPath = self.SO.getEMSoftwareProjectName()
            self.SO.useOpenProjectDesignScript(projectPath) #resets design template object
            designScript = self.DC.getDesignScript()
            # no sim setup
            simulationScript = ['\n'] #must be a list

            if self.saveReportData == True:
                msg = "report data will be saved in the next code update. toggle in updateScriptTemplate in optimizer_integrator call"
                self.updateStatusText(msg)


            # # change the paramters by list 
            # self.SO.clearParamEditTemplateScript() #clear previous script
            # self.SO.paramEditTemplateGen(lst) #add param change for 1 iteration of changes
            # # add save to param edit script. then don't save after reports (so don't have to clear reports)
            # self.SO.addSaveToParamEditScript()
            
            # # get param edit script
            # paramEditScript = self.SO.getParamEditTemplateScript()
                
            # # report and export do not need to be updated bc they used the same file names
            # # report creations script (simulation, but without the sim setup)
            # reportScript = self.DC.getReportsScript()
            # # get report export script
            # reportExportScript = self.SO.getReportEditTemplateScript()


            # #write all of them out to file to read 

            # with open("designScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(designScript)

            # # with open("simulationScript_"+str(stpCtr)+".txt", "w") as file:
            # #     file.writelines(simulationScript)

            # with open("paramEditScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(paramEditScript)

            # with open("reportScript_"+str(stpCtr)+".txt", "w") as file:
            #     file.writelines(reportScript)

            # with open("reportExportScript.txt", "w") as file:
            #     file.writelines(reportExportScript)

            # # time.sleep(25)

            # # combine scripts
            # #use the spacer to see where each script ends - debug only. 
            # script = designScript + paramEditScript + reportScript + reportExportScript


        # change the paramters by list 
        self.SO.clearParamEditTemplateScript() #clear previous script
        self.SO.paramEditTemplateGen(lst) #add param change for 1 iteration of changes
        # add save to param edit script. then don't save after reports (so don't have to clear reports)
        self.SO.addSaveToParamEditScript()
        
        # get param edit script
        paramEditScript = self.SO.getParamEditTemplateScript()
            
        # report and export do not need to be updated bc they used the same file names
        # report creations script (simulation, but without the sim setup)
        reportScript = self.DC.getReportsScript()
        # get report export script
        reportExportScript = self.SO.getReportEditTemplateScript()

        # combine scripts
        #use the spacer to see where each script ends - debug only. 
        script = designScript + simulationScript + paramEditScript + reportScript + reportExportScript

        # export script to file
        self.saveScriptFile(script, self.optimizerScriptPath)
        

    def runSimulation(self):

        self.dataProcessingDone = False
        self.simRunningBool = True
        # logs are written when the RESULT for this x comes back (collect
        # phase), so a row always pairs x with its own F. See onResultCollected().

        self.simulationCounter = self.simulationCounter + 1
        self.launchTime = _dt.datetime.now()

        # print summary to GUI
        self.formatOptimizerDataForDisplay(self.x, self.xNames)
        self.formatOptimizerDataForDisplay(self.F, self.targetMetrics[0])


        msg = "now calling objective function #" + str(self.simulationCounter)
        self.updateStatusText(msg)

        if os.path.isfile(self.optimizerScriptPath) == False:
            logger.error("ERROR: optimizer_integrator.py. optimizer script does not exist")
            logger.error(f"attempted filepath: {self.optimizerScriptPath}")
            return       
        
        # call the simulation through SO
        self.SO.runWithScriptAndExit(pth=self.optimizerScriptPath)



    def checkIfSimulationIsRunning(self):
        return self.SO.getSimulationRunningBool()


    def saveScriptFile(self, script, filename):
        if fIO.writeOut(filename, script):
            msg = "file exported to " + str(filename)
        else:
            msg = "ERROR: file NOT exported (see log): " + str(filename)
        self.updateStatusText(msg)


####################################################
# integration with data processing object (DP)
####################################################

    def getDefaultOptimizerSimulationData(self):
        # input: list of target metrics ([gain, s11, bandwidth, etc..])
        # output: dataframe from data processing class
        dataDir = self.dataDir #directory for the saved data
        #dataDir = "C:\\Users\\LCLin\\Desktop\\test2\\output" #for testing format only
        df = self.DP.getDefaultOptimizerSimulationData(dataDir)
        return df


####################################################
# Log files:
# * saveStepToLogFile(): save data out to textfile
####################################################

    def onResultCollected(self):
        """Called once the optimizer has committed the result of the last
        simulation: write the per-simulation row (x WITH its own F), the
        convergence row, and archive the raw simulator exports."""
        try:
            self.updateConvergenceData()
            if self.saveLogBool == True:
                self.saveStepToLogFile(self.simulationCounter, self.xNames, self.x, self.targetMetrics[0], self.F)
                self.saveConvergenceData()
            if self.saveReportData == True:
                self.archiveSimulationExports(self.simulationCounter)
        except Exception as e:
            logger.error("optimizer_integrator.py: could not write run logs")
            logger.error(e)

    def updateLogFiles(self):
        # kept for API compatibility; logging happens in onResultCollected()
        pass

    def archiveSimulationExports(self, simNumber):
        """Copy whatever the simulator exported into sim/ to sim/iter_NNNN/ so
        the raw data behind every optimizer step survives (the simulator
        overwrites its export files on every run)."""
        if not self.dataDir or not os.path.isdir(self.dataDir):
            return
        dest = os.path.join(self.dataDir, f"iter_{int(simNumber):04d}")
        os.makedirs(dest, exist_ok=True)
        for name in os.listdir(self.dataDir):
            src = os.path.join(self.dataDir, name)
            if os.path.isfile(src):
                shutil.copy2(src, dest)

    def _csv_cell(self, v):
        """plain python scalar for CSV output (no numpy repr, no brackets)"""
        arr = np.asarray(v)
        if arr.size == 1:
            return arr.reshape(-1)[0].item() if hasattr(arr.reshape(-1)[0], "item") else arr.reshape(-1)[0]
        return ";".join(str(self._csv_cell(a)) for a in arr.reshape(-1))

####################################################
# Log files:
# * saveStepToLogFile(): one CSV row per simulation in logs/optimizer-log.csv
# * saveConvergenceData(): iteration,best in logs/convergence-log.csv
####################################################

    def saveStepToLogFile(self, stpCtr, xNames, x, FNames, F, filename="optimizer-log.csv"):
        os.makedirs(self.logDir, exist_ok=True)
        pathname = os.path.join(self.logDir, filename)
        header = ["simulation", "timestamp", "elapsed_s"] + [str(n) for n in xNames] + [str(n) for n in FNames]
        xs = [self._csv_cell(v) for v in np.ravel(np.asarray(x, dtype=object))] if x is not None else []
        fs = [self._csv_cell(v) for v in np.ravel(np.asarray(F, dtype=object))] if F is not None else []
        now = _dt.datetime.now()
        elapsed = (now - self.launchTime).total_seconds() if getattr(self, "launchTime", None) else ""
        row = [int(stpCtr), now.isoformat(timespec="seconds"), elapsed] + xs + fs
        write_header = not os.path.exists(pathname) or os.path.getsize(pathname) == 0
        with open(pathname, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(header)
            w.writerow(row)

    def updateConvergenceData(self):
        iter, eval = self.OO.get_convergence_data()
        if (eval < self.best_eval) and (eval != 0):
            self.best_eval = eval
        self.iteration = iter

    def saveConvergenceData(self, filename="convergence-log.csv"):
        os.makedirs(self.logDir, exist_ok=True)
        pathname = os.path.join(self.logDir, filename)
        write_header = not os.path.exists(pathname) or os.path.getsize(pathname) == 0
        with open(pathname, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(["simulation", "iteration", "best_eval"])
            w.writerow([int(self.simulationCounter), int(self.iteration), self._csv_cell(self.best_eval)])

    def updateSolutionValues(self, printFinal=True):
        self.soln_x_vals = self.OO.get_optimized_soln()
        self.soln_y_vals = self.OO.get_optimized_outs()

        # print final convergence
        if printFinal == True:
            msg = "Final convergence:"
            self.updateStatusText(msg)
            msg = "\tOptimized Parameter solution values:"
            self.updateStatusText(msg)
            self.updateStatusText(str(self.soln_x_vals.reshape(1, -1))) #print horizontal to make it easier to read
            msg = "\tOptimized output values:"
            self.updateStatusText(msg)
            self.updateStatusText(str(self.soln_y_vals.reshape(1, -1)))

