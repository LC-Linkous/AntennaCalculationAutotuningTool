##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   'simulation_integrator/COMSOL/simInterator_COMSOL.py'
#   The main class for integrating AntennaCAT with COMSOL.
#   This class contains code for tracking running COMSOL multiphysics instances, 
#   and template creation/editing
#
#   NOTE: Redoing with the updated ANSYS template to bring everything up to date
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 2, 2025
##--------------------------------------------------------------------\


import subprocess
from subprocess import Popen
from simulation_integrator.process_runner import SimulatorProcess, BatchRunner

import pandas as pd
import numpy as np
import logging
logger = logging.getLogger(__name__)

import sys
sys.path.insert(0, './src/simulation_integrator')
from simulation_integrator.COMSOL.templateGen_Design import DesignTemplate
# from simulation_integrator.COMSOL.templateGen_ParamEdit import ParamEditTemplate
# from simulation_integrator.COMSOL.templateGen_ReportExport import ReportExportTemplate
from simulation_integrator.COMSOL.templateGen_Simulation import SimulationTemplate


import project.config.antennaCAT_config as c
# COMSOL_PATH = c.COMSOL_PATH
FREQ_PARAM_DATA = "" #i.e: ".\output\data\Terminal_S-Parameter_Rectangular-Plot.csv"
ANTENNA_PARAM_DATA = "" #".\output\data\Antenna-Parameters-Table.csv"
DEFAULT_COMSOL_PROJECT_NAME= "GeneratedProject.mph" 

COMSOL_DESIGN_CREATION_SCRIPT_NAME = "DesignCreation.mph"
COMSOL_DESIGN_EDIT_SCRIPT_NAME = "DesignEdit.mph"
COMSOL_SIMULATION_SCRIPT_NAME =  "DesignSimulation.mph"
COMSOL_PARAM_EDIT_SCRIPT_NAME = "DesignParamChange.mph"
COMSOL_REPORT_EXPORT_SCRIPT_NAME = "ReportExport.mph"


class SimIntegrator_COMSOL:
    def __init__(self, softwarePath, numLicenses):
        self.numSimsRunning = 0
        self.simulationSoftwarePath = softwarePath
        self.numLicense = numLicenses
        self.process = SimulatorProcess("COMSOL")   # subprocess management, no wx
        self.batch = BatchRunner(self.process, self._batchCmds)

        self.DT = None # design template
        self.PT = None # param edit template
        self.RT = None # report export template
        self.ST = None # simulation export template        

        self.projDir=None
    ##########################################################
    # HFSS software integration functions
    ###########################################################
        
    def setConfig(self):
        #TODO
        pass

    def getInstanceInformation(self):
        #TODO
        return 0

    def createInstance(self):
        #TODO
        #instance saved as ['name', '', '']
        return 0

    def _cmds(self, sim, and_exit=True):
        # TODO: COMSOL-specific command line. Kept as a stub, as before; the
        # process plumbing below is shared with the other simulators.
        return [self.simulationSoftwarePath, sim]

    def _batchCmds(self, sim):
        return self._cmds(sim, and_exit=True)

    def runWithScript(self, sim, newSession=True):
        #TODO: update with script command (see _cmds)
        logger.warning("COMSOL: runWithScript is not implemented yet")
        return False

    def runWithScriptAndExit(self, sim, newSession=True):
        #TODO: update with script command (see _cmds)
        logger.warning("COMSOL: runWithScriptAndExit is not implemented yet")
        return False

    def runBatchAndExit(self, files, numLicenses=1, newSession=True):
        self.batch = BatchRunner(self.process, self._batchCmds)
        self.batch.run(files, numLicenses)

    def runBatchAndWait(self, files, numLicenses, newSession=True):
        self.batch = BatchRunner(self.process, self._batchCmds)
        self.batch.run(files, numLicenses)

    # --- process status: thin wrappers kept for the facade / integrator loop ---
    def runProcess(self, cmds, newSession):
        return self.process.start(cmds, new_session=newSession)

    def checkRunningProcess(self):
        return self.process.status()

    def getSimulationRunningBool(self):
        return self.process.running_bool()

    def markProcessFinished(self):
        self.process.mark_finished()

    def terminateRunningProcess(self):
        self.process.terminate()

    ##################################################
    # antenna design and build template functions
    ##################################################
    
    def createDesignTemplate(self, projName, projDir):
        #create the antenna template object
        self.DT = DesignTemplate(projName, projDir)
        self.projDir = projDir

    def addCommentsToFile(self, t=""):
        self.DT.addCommentsToFile(t)
        self.comments = t

    ##################################################
    # antenna simulation template functions
    ##################################################

    def createSimulationScriptObject(self):
        self.ST = SimulationTemplate()
        self.ST.setProjectPath(self.projDir)

    def addDesignTemplateFromMemory(self):
        #specifically uses the already created antenna design
        #does not need to be used to create a sim script for an already RUNNING project
        atnScript = self.DT.getTemplateScript()
        self.ST.addTemplateFromMemory(atnScript)

    ##################################################
    # csv/data manipulation and processing
    ##################################################

    def readInCSV(self, file):
        # read in CSV data
        data = pd.read_csv(file)
        return data


    def getFrequencyParameters(self, targetFreq, file=FREQ_PARAM_DATA):
        logger.info("loading freq parameter file")
        logger.info(f"targetFreq: {targetFreq}")


        data = self.readInCSV(file) 
        xData = data.iloc[:,0] #the freq vals in GHz
        yData = data.iloc[:,1] #the s11 dB data 
        targetFreq = float(targetFreq)#convert from string

        #get the local minimas
        localMinima = self.findLocalMinima(data=yData)

        #Get the closest resonant frequency to the target
        potenitalResFreqs= (data._get_value(localMinima, 0, takeable=True))*1e9 #scale bc this is in GHz. i.e  2.4GHz is 2.4
        #go through the list to get the val that's closest to the target frequency
        idx = np.argmin(abs((potenitalResFreqs - targetFreq)))
        simS11ResFreq = potenitalResFreqs[0]
        logger.info(f"closest resonant freq: {simS11ResFreq}")
        # index of resonant freq
        simS11ResIdx = localMinima[idx]
        #value of the resonant freq in dB
        simS11ResFreqs11dB = data._get_value(simS11ResIdx, 1, takeable=True)

        #find the simulated frequency value that best matches the target frequency 
        # - this is a metric for how well the antenna is simulating at the target frequency
        getDistanceFromTarget = (data.iloc[:,0] - targetFreq/1e9).abs().argmin()
        nearestTargetFreqVal = data._get_value(getDistanceFromTarget, 0, takeable=True)
        nearestTargetFreqValdB = data._get_value(getDistanceFromTarget, 1, takeable=True)
        logger.info("found nearest target value")

        pltData = data
        return simS11ResFreq, simS11ResFreqs11dB, nearestTargetFreqVal, nearestTargetFreqValdB, pltData

    def findLocalMinima(self, data):
        #takes in a 1D array of data
        #outputs a 1D array of indexes
        numElements = len(data)
        ctr = 0
        localMinIdxList = []
        for i in data:
            if ctr == 0: #check fist val special case
                if data[ctr] < data[ctr+1]: #first val is lower, so technically a local min
                    localMinIdxList.append(ctr)
            else:
                if ctr==(numElements-1): #at end of the list
                    if data[ctr-1]>data[ctr]: #last value is technically local minima
                        localMinIdxList.append(ctr)
                else: #not at start or end of list. operate as normal
                    if data[ctr-1] > data[ctr] < data[ctr+1]: #vals on either side are higher, so this is the local minima
                        localMinIdxList.append(ctr)
            ctr = ctr + 1
        return localMinIdxList

   

    def getAntennaParameters(self, file = ANTENNA_PARAM_DATA):
        #TODO: adjust to file format for COMSOL
        data = pd.read_csv(file)
        #Freq, PeakDirectivity, PeakGain, TotalEfficiency
        peakDirectivity = data._get_value(0, 1, takeable=True) #use later
        peakGain = data._get_value(0, 2, takeable=True)
        totalEfficiency = data._get_value(0, 3, takeable=True)
        return peakGain, totalEfficiency

if __name__ == "__main__":
    import time
