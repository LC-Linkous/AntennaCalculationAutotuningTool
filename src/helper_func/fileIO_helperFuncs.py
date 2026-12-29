##--------------------------------------------------------------------\
#   Antenna Calculation Autotuning Tool
#   './src/helper_func/fileIO_helperFuncs.py'
#   Helper functions for reading and writing files
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 21, 2024
##--------------------------------------------------------------------\

#######################################################################
# Generic helper functions
#######################################################################

import logging
import os

logger = logging.getLogger(__name__)

# No wx in here: this module is used by optimizer_integrator and the template
# generators. Errors are logged and reported through the returned noErrors
# flag; the GUI layer decides whether to show a dialog. (Set
# fileIO_helperFuncs.error_hook = callable(msg) to get a popup, see gui_main.)
error_hook = None


def _report(msg):
    logger.error(msg)
    if error_hook is not None:
        try:
            error_hook(msg)
        except Exception as e:  # a broken hook must never mask the real error
            logger.error(f"fileIO error_hook failed: {e}")

#######################################################################
# Writing Out Files
#######################################################################
def writeOut(projectPath, inputTxt):
    noErrors = errorCheckOut(projectPath, inputTxt)
    if noErrors:
        writeToFile(projectPath, inputTxt)
    return noErrors

def writeToFile(projectPath, inputTxt):
    filepath = projectPath
    file = open(filepath, "w")
    for l in inputTxt:
        file.write(l)
    file.close()

def errorCheckOut(projectPath, inputTxt):
    noErrors = True
    if projectPath==None:
        noErrors = False
        _report('Invalid path for file.')
        return noErrors
    if inputTxt==[] or inputTxt==[[]] or inputTxt==None or inputTxt==str(None):
        noErrors = False
        _report('No file data. File will not be written.')
    return noErrors

#######################################################################
# Reading in Files
#######################################################################

def readIn(projectPath):
    inputTxt = None
    #error check
    noErrors = errorCheckIn(projectPath)
    if noErrors:
        inputTxt = readFileIn(projectPath)
    return inputTxt, noErrors

def readFileIn(filename):
    txt = []
    file1 = open(filename, 'r')
    while True:
        l = file1.readline()
        txt.append(l)
        if not l:
            break
    return txt

def errorCheckIn(projectPath):
    noErrors = True
    if projectPath==None:
        noErrors = False
        _report('Invalid path for file. No path information.')
        return noErrors
    if os.path.exists(projectPath)==False:
        noErrors = False
        _report('Invalid path for file.')
    return noErrors
