##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   'main.py'
#   Main class for AntennaCAT.
#       This is the default entry point for the program
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\

import logging
import sys


def setup_logging():
    # rotating per-user log file + crash hook (helper_func/diagnostics.py).
    # Help -> "Open log folder" shows where it went.
    from helper_func import diagnostics, app_dirs
    diagnostics.setup_logging()
    diagnostics.install_excepthook()
    app_dirs.startup()


def smoke_test():
    # Channel A guard (build plan §7.1): verify the direct-from-source path —
    # core config imports and constructs headlessly, no GUI created.
    # Run by CI on every push: `python src/main.py --smoke`
    from project.config.antennaCAT_config import ANTENNACAT_VERSION
    from project.config.design_config import DesignConfiguration
    from project.config.project_config import ProjectConfiguration

    DesignConfiguration()
    ProjectConfiguration()
    print("AntennaCAT " + str(ANTENNACAT_VERSION) + " smoke test OK")
    return 0


def main():
    if "--smoke" in sys.argv:
        sys.exit(smoke_test())

    # GUI imports are deferred so --smoke works on machines without wxPython.
    from gui.antennacat_gui import AntennaCATGUI
    from project.config.antennaCAT_config import ANTENNACAT_VERSION

    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("AntennaCAT application started.")
    t = "AntennaCAT " + str(ANTENNACAT_VERSION)
    anCATgui = AntennaCATGUI(None, title=t)
    logger.info("AntennaCAT application closed.")


if __name__ == '__main__':
    main()
