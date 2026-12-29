##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/helper_func/diagnostics.py'
#
#   Logging + crash diagnostics (build plan 4.4). No wx in here; the GUI
#   layer plugs in a dialog through the `on_uncaught` hook.
#
#     setup_logging()        rotating file log in a per-user log directory
#                            (platformdirs; falls back to ./tmp/logs), plus
#                            console WARNING+. Idempotent.
#     install_excepthook()   sys.excepthook (and threading.excepthook) log the
#                            full traceback, then call the hook so the GUI can
#                            show "an error was logged to <file>".
#     get_log_file()/get_log_dir()
#     open_folder(path)      open a directory in the OS file browser
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import traceback

import project.config.antennaCAT_config as c

APP_NAME = "AntennaCAT"
LOG_FILE_NAME = "antennaCAT.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5

_state = {"configured": False, "log_file": None}
on_uncaught = None   # callable(exc_type, exc_value, tb, log_file) installed by the GUI


def get_log_dir():
    try:
        import platformdirs
        d = platformdirs.user_log_dir(APP_NAME, appauthor=False)
    except Exception:
        d = os.path.join(c.PROG_TEMP_PATH, "logs")
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except OSError:
        d = os.path.join(c.PROG_TEMP_PATH, "logs")
        os.makedirs(d, exist_ok=True)
        return d


def get_log_file():
    return _state["log_file"] or os.path.join(get_log_dir(), LOG_FILE_NAME)


def setup_logging(level=logging.INFO, console_level=logging.WARNING):
    """Root logger -> rotating file + console. Safe to call more than once."""
    if _state["configured"]:
        return _state["log_file"]
    log_file = get_log_file()
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

    fh = logging.handlers.RotatingFileHandler(log_file, maxBytes=MAX_BYTES,
                                              backupCount=BACKUP_COUNT, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(level)
    root.addHandler(fh)

    ch = logging.StreamHandler(sys.stderr)
    ch.setFormatter(fmt)
    ch.setLevel(console_level)
    root.addHandler(ch)

    _state.update(configured=True, log_file=log_file)
    logging.getLogger(__name__).info(f"logging to {log_file}")
    return log_file


def _handle(exc_type, exc_value, tb):
    text = "".join(traceback.format_exception(exc_type, exc_value, tb))
    logging.getLogger("uncaught").critical("Uncaught exception:\n" + text)
    if on_uncaught is not None:
        try:
            on_uncaught(exc_type, exc_value, tb, get_log_file())
        except Exception as e:  # the hook must never hide the original error
            logging.getLogger(__name__).error(f"on_uncaught hook failed: {e}")


def install_excepthook():
    """Log every uncaught exception (main thread and worker threads) with its
    full traceback, then hand off to on_uncaught (GUI dialog)."""
    def excepthook(exc_type, exc_value, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, tb)
            return
        _handle(exc_type, exc_value, tb)
    sys.excepthook = excepthook

    def thread_hook(args):
        _handle(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = thread_hook


def open_folder(path):
    """Open `path` in the OS file browser. Returns True if a launcher ran."""
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        path = os.path.dirname(path)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606 (Windows only)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception as e:
        logging.getLogger(__name__).error(f"could not open folder {path}: {e}")
        return False
