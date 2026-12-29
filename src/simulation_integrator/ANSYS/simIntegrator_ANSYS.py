##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   'simulation_integrator/HFSS/simInterator_HFSS.py'
#   The main class for integrating AntennaCAT with HFSS.
#   This class contains code for tracking running HFSS instances, 
#   and template creation/editing
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 2, 2025
##--------------------------------------------------------------------\
import sys
import os
import subprocess
from subprocess import Popen
from simulation_integrator.process_runner import SimulatorProcess, BatchRunner
from queue import Queue
import time
import logging
logger = logging.getLogger(__name__)

sys.path.insert(0, './src/simulation_integrator')
from simulation_integrator.ANSYS.templateGen_Design import DesignTemplate
from simulation_integrator.ANSYS.templateGen_ParamEdit import ParamEditTemplate
from simulation_integrator.ANSYS.templateGen_ReportExport import ReportExportTemplate
from simulation_integrator.ANSYS.templateGen_Simulation import SimulationTemplate


sys.path.insert(0, './src/config')
import project.config.antennaCAT_config as c


class SimIntegrator_ANSYS():
    def __init__(self, softwarePath, numLicenses):
        self.numSimsRunning = 0
        self.simulationSoftwarePath = softwarePath
        self.numLicense = numLicenses
        # subprocess management lives in process_runner (no wx). ANSYS needs the
        # startup grace: the pipe closes too fast otherwise (historical 10 s).
        self.process = SimulatorProcess("ANSYS", startup_grace_s=10.0, recheck_wait_s=2.0, terminate_wait_s=5.0)
        self.batch = BatchRunner(self.process, self._batchCmdsAndExit)
        self.reportNames = []


        # project paths are ONLY FOR THE SIMULATION FILE BEING RUN
        # this is not the ANTENNACAT directory control. They migh tbe the same path,
        # this this CAN be different, such as when imported
        self.projectName = "generatedProject.aedt" #default project name
        self.fullProjectPath = "generatedProject.aedt" #path with extension

        self.DT = None # design template
        self.PT = None # param edit template
        self.ST = None # simulation export template     
        self.RT = None # report export template

        # self.projDir=None
        #default names
        self.designFileName = "DesignCreation.py"
        # ANSYS_DESIGN_EDIT_SCRIPT_NAME = "DesignEdit.py" #for Tuning/iterative scripts
        self.simulationFileName =  "DesignSimulation.py"
        self.parameterEditFileName = "DesignParamChange.py"
        self.reportExportFileName = "ReportExport.py"

    # def setProjectName(self, pn):
    #     self.projectName = str(pn)

    # def getProjectName(self):
    #     return self.projectName

    # def setProjectDirectoy(self):
    #     self
    
    # def getProjectDirectory(self):
    #     return 

    def getEMSoftwareProjectName(self): 
        logger.info("GETTING EMSOFTWARE PROJECT NAME FROM simIntegrator_ANSYS.py")
        logger.info(self.fullProjectPath) 
        return self.fullProjectPath

    def createDesignTemplate(self, fullPath, needsFilename=False):#, fullPath): #projName="generatedProject.aedt", projDir=None):
        if needsFilename == True: #add the default filename to the path
            self.fullProjectPath = fullPath + "\\generatedProject.aedt"
        else:
            self.fullProjectPath = fullPath        
        self.DT = DesignTemplate(self.fullProjectPath)#fullPath) #projName, projDir)

    def createParamEditTemplate(self):
        self.PT = ParamEditTemplate()
    
    def createSimulationTemplate(self):
        self.ST = SimulationTemplate()
    
    def createReportExportTemplate(self, dataDir): # this is a dataDirectory
        self.RT = ReportExportTemplate(dataDir)

    def getDefaultFilePathNames(self):
        return self.designFileName, self.simulationFileName, self.parameterEditFileName, self.reportExportFileName
     
    #######################################################
    # make sure files match expected types for saving
    #######################################################

    def getExpectedScriptFileExtension(self):
        return ".py"

    def getExpectedScriptFileType(self):
        return "Python files (*.py)|*.py"
  
    def getExpectedLockFileExtension(self):
        return ".lock"

    def getExpectedProjectExtension(self):
        return ".aedt"
  
    def getLockFile(self):
        lockFileExt = self.getExpectedLockFileExtension() # get lock file extension
        projFileExt = self.getExpectedProjectExtension()
        simFile = self.getEMSoftwareProjectName() # path with simulation file including extension
        head, tail = os.path.splitext(simFile) #solit to get everything but extension
        lockFilepath = os.path.join(head + projFileExt + lockFileExt) # join
        return lockFilepath

    #######################################################
    # Add comments to file
    #######################################################

    # default option
    def addCommentsToFile(self, t=""):
        self.DT.addCommentsToFile(t)
        self.comments = t
        
    # comments to specific scripts
    def addCommentsToDesignTemplate(self, t):
        self.DT.addCommentsToFile(t)
        

    ########################################################
    # Small Helper Funcs
    ########################################################

    def clearReportNames(self):
        self.ST.clearReportNames()

    def getReportNames(self):
        return self.ST.getReportNames()
    
    # def addNewReportName(self, nameList):
    #     for n in nameList:
    #         if n not in self.reportNames:
    #             self.reportNames.append(n)

    ########################################################
    # Design Template Funcs
    ########################################################

    def getDesignTemplateObject(self):
        return self.DT

    def getDesignTemplateScript(self):
        return self.DT.getTemplateScript()
        
    def setDesignTemplateScript(self, s):
        self.DT.setTemplateScript(s)
    
    def clearDesignTemplateScript(self):
        self.DT.clearTemplateScript()

    def addOpenExistingProjectBase(self, fullPath):
        self.DT.addOpenExistingProjectBase(fullPath)

    ########################################################
    # Antenna Generation pre-made script calls
    # These are straight pass throughs. 
    # NO ADDED DEFAULTS
    ########################################################

    def patchStripFedScriptGenerator(self, w, l, sw, x0, y0, g,  
                                     #groundLength, groundWidth, 
                                     substrateHeight, substrateLength, substrateWidth,
                                     conductorMaterial, groundMaterial,substrateMaterial, units):
        self.DT.patchStripFedScriptGenerator(w, l, sw, x0, y0, g,  
                                     #groundLength, groundWidth, 
                                     substrateHeight ,substrateLength, substrateWidth,
                                     conductorMaterial, groundMaterial,substrateMaterial, units)
    

    def patchProbeFedScriptGenerator(self, w, l, x0, y0, 
                                     #groundLength, groundWidth, 
                                     substrateHeight, substrateLength, substrateWidth,
                                     cMaterial, gpMaterial, sMaterial, units):
        self.DT.patchProbeFedScriptGenerator(w, l, x0, y0, 
                                     #groundLength, groundWidth, 
                                     substrateHeight, substrateLength, substrateWidth,
                                     cMaterial, gpMaterial, sMaterial, units)


    def halfWaveDipoleScriptGenerator(self,l, r, fg, 
                                      cMaterial, units):
        self.DT.halfWaveDipoleScriptGenerator(l, r, fg, 
                                              cMaterial, units)
    

    def quarterWaveMonopoleScriptGenerator(self,l, r, gp, fg, 
                                           cMaterial, units):
        self.DT.quarterWaveMonopoleScriptGenerator(l, r, gp, fg,
                                                    cMaterial, units)
               

    def EMicrostripFedScriptGenerator(self,x, l, ls, lg, ps, ws, w, wg, h, 
                                      cMaterial, gpMaterial, units):
        self.DT.EMicrostripFedScriptGenerator(x, l, ls, lg, ps, ws, w, wg, h,
                                               cMaterial, gpMaterial, units)


    def slottedRectangularPatchScriptGenerator(self,Lr,Lh,Lv,l,fx,Pr,Wr,Wu,w,fy,
                                               substrateHeight, substrateLength, substrateWidth,
                                               cMaterial, gpMaterial, sMaterial, units):
        self.DT.slottedRectangularPatchScriptGenerator(Lr,Lh,Lv,l,fx,Pr,Wr,Wu,w,fy,
                                               substrateHeight, substrateLength, substrateWidth,
                                               cMaterial, gpMaterial, sMaterial, units)


    def dualBandSerpentineScriptGenerator(self,fy, px, py, lp, wp,
                                          ps1, ls1, ws1, ps2, ls2, ws2,
                                          ps3, ls3, ws3, ps4, ls4, ws4, lc,
                                          #groundLength, groundWidth, 
                                          substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.dualBandSerpentineScriptGenerator(fy, px, py, lp, wp,
                                          ps1, ls1, ws1, ps2, ls2, ws2,
                                          ps3, ls3, ws3, ps4, ls4, ws4, lc,
                                          #groundLength, groundWidth, 
                                          substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def coplanarKeyholeScriptGenerator(self, outerRad, innerRad, feedWidth, feedLength, gapDist,
                                       #groundLength, groundWidth, 
                                       substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.coplanarKeyholeScriptGenerator(outerRad, innerRad, feedWidth, feedLength, gapDist,
                                       #groundLength, groundWidth, 
                                       substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def circularLoopScriptGenerator(self, outerRad, innerRad, feedWidth, inset, gapDist,
                                    #groundLength, groundWidth, 
                                    substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.circularLoopScriptGenerator(outerRad, innerRad, feedWidth, inset, gapDist,
                                    #groundLength, groundWidth, 
                                    substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def squareLoopScriptGenerator(self, l, w, feedWidth, gapDist,
                                  #groundLength, groundWidth, 
                                  substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.squareLoopScriptGenerator(l, w, feedWidth, gapDist,
                                  #groundLength, groundWidth, 
                                  substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def doubleSidedBowtieScriptGenerator(self, w2, w3, w4, w5, w6, w7, w8, l2, l3, l4, l5, l6, l7,
                                         groundLength, groundWidth, substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.doubleSidedBowtieScriptGenerator(w2, w3, w4, w5, w6, w7, w8, l2, l3, l4, l5, l6, l7,
                                         groundLength, groundWidth, substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def planarBowtieScriptGenerator(self, l, w, feedWidth, gapDist,
                                    #groundLength, groundWidth, 
                                    substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.planarBowtieScriptGenerator(l, w, feedWidth, gapDist,
                                    #groundLength, groundWidth, 
                                    substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)


    def twoArmSquareSpiralScriptGenerator(self, initLength, initWidth, width, x0, y0, spacing, 
                                          #groundLength, groundWidth, 
                                          substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units):
        self.DT.twoArmSquareSpiralScriptGenerator(initLength, initWidth, width, x0, y0, spacing, 
                                          #groundLength, groundWidth, 
                                          substrateHeight, substrateLength, substrateWidth,
                                                        cMaterial, gpMaterial, sMaterial, units)



    ########################################################
    # Param Edit Template Funcs
    ########################################################

    def getParamEditTemplateObject(self):
        return self.PT

    def getParamEditTemplateScript(self):
        return self.PT.getTemplateScript()
        
    def setParamEditTemplateScript(self, s):
        self.PT.setTemplateScript(s) 
    
    def clearParamEditTemplateScript(self):
        self.PT.clearTemplateScript()

    def addSaveToParamEditScript(self):
        self.PT.addSaveProject()

    def updateProjectParametersWithList(self, s):
        self.PT.updateProjectParametersWithList(s)

    def updatePortLocation(self, startX, startY, startZ, stopX, stopY, stopZ, units="mm", networkType="modal", portID=1):
        self.PT.updatePortLocation(startX, startY, startZ, stopX, stopY, stopZ, units, networkType, portID)

    ########################################################
    # Simulation Template Funcs
    ########################################################
    def addBaseSimTemplateSetup(self, freq, useMult, minFreq, maxFreq, maxDelta, numPasses, numPoints):
        self.ST.addBaseSimTemplateSetup(f=freq, useMult= useMult, minR=minFreq, maxR=maxFreq, delta=maxDelta,
                                   numPass=numPasses, numPts=numPoints)

    def getSimulationTemplateObject(self):
        return self.ST 

    def getSimulationTemplateScript(self):
        return self.ST.getTemplateScript()
        
    def setSimulationTemplateScript(self, s):
        self.ST.setTemplateScript(s)

    def getSimulationReportOnlyScript(self):
        return self.ST.getReportOnlyScript()

    def clearSimulationTemplateScript(self):
        self.ST.clearTemplateScript()

    def useDefaultOptimizerReportSimulationOptions(self):
        return self.ST.getDefaultOptimizerReports()
        
    def generateTerminalReportsFromList(self, terminalList, terminalFtList, paramNameArr):
        self.ST.generateTerminalReportsFromList(terminalList, terminalFtList, paramNameArr)
       
    def generateModalReportsFromList(self, modalList, modalFtList, paramNameArr):
        self.ST.generateModalReportsFromList(modalList, modalFtList, paramNameArr)

    def generateFarFieldReportsFromList(self, farFieldList, farFieldFtList, paramNameArr, freq):
        self.ST.generateFarFieldReportsFromList(farFieldList, farFieldFtList, paramNameArr, freq)

    def generateDataTableReportsFromList(self, DTModalFtList, DTTerminalFtList, DTFarFieldFtList, paramNameArr, freq):
        self.ST.generateDataTableReportsFromList(DTModalFtList, DTTerminalFtList, DTFarFieldFtList, paramNameArr, freq)

    def generateAntennaParameterTableReportsFromList(self, antennaParamTableFtList, paramNameArr):
        self.ST.generateAntennaParameterTableReportsFromList(antennaParamTableFtList, paramNameArr)

    def addSimulationSaveProject(self):
        self.ST.addSaveProject()

    def addSimulationRunAnalysis(self):
        self.ST.analyzeAll()
    
    def addSimulationReportSetup(self):
        self.ST.reportSetup()
        

    ########################################################
    # Report Export Template Funcs
    ########################################################

    def getReportEditTemplateObject(self):
        return self.RT

    def getReportEditTemplateScript(self):
        return self.RT.getTemplateScript()
        
    def setReportEditTemplateScript(self, s):
        self.RT.setTemplateScript(s)

    def clearReportEditTemplateScript(self):
        self.RT.clearTemplateScript()
    
    def addClearSimulatedReports(self):
        self.RT.addClearSimulatedReports()
    
    def addRunNewAnalysis(self):
        self.RT.addRunNewAnalysis()
    
    def addReportSetup(self):
        self.RT.addReportSetup()

    def incrementExportReportGroupCounter(self):
        self.RT.incrementExportReportGroupCounter()
        
    def exportFarFieldReportData(self, lst, ctr=False):
        self.RT.exportFarFieldReportData(lst, ctr)

    def exportModalReportData(self, lst, ctr=False):
        self.RT.exportModalReportData(lst, ctr)
    
    def exportTerminalReportData(self, lst, ctr=False):
        self.RT.exportTerminalReportData(lst, ctr)

    def exportReportsByName(self, lst, ctr=False):
        self.RT.exportReportsByName(lst, ctr)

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

    def runWithScript(self, sim, newSession=True):
        cmds = [self.simulationSoftwarePath, "-RunScript", sim]
        return self.process.start(cmds, new_session=newSession)

    def runWithScriptAndExit(self, sim, newSession=True):
        cmds = [self.simulationSoftwarePath, "-RunScriptAndExit", sim]
        return self.process.start(cmds, new_session=newSession)

    def _batchCmdsAndExit(self, sim):
        return [self.simulationSoftwarePath, "-RunScriptAndExit", sim]

    def _batchCmdsAndWait(self, sim):
        return [self.simulationSoftwarePath, "-RunScript", sim]

    def runBatchAndExit(self, files, numLicenses=1, newSession=True):
        self.numLicense = numLicenses
        self.batch = BatchRunner(self.process, self._batchCmdsAndExit)
        self.batch.run(files, numLicenses)

    def runBatchAndWait(self, files, numLicenses, newSession=True):
        self.numLicense = numLicenses
        self.batch = BatchRunner(self.process, self._batchCmdsAndWait)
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



if __name__ == "__main__":
    pass
