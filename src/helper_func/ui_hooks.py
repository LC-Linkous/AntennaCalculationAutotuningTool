##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/helper_func/ui_hooks.py'
#
#   The ONLY way non-GUI code talks to a user interface (build plan Phase 5).
#   Core modules call these functions; the GUI installs wx implementations at
#   startup (gui/ui_hooks_wx.py); headless drivers (tests, batch, scripts)
#   install their own or rely on the defaults below, which never block and
#   never need a display.
#
#   Contract:
#     schedule(millis, fn)              run fn later on the UI/event loop
#     message(text, title, kind)        kind in {"info", "warning", "error"}
#     ask_yes_no(text, title) -> True | False | None   (None = no UI / cancelled)
#     ask_open_file(title, wildcard) -> path | None
#     ask_save_file(title, wildcard, default_name) -> path | None
#     call_on_ui(fn, *args, **kw)       run fn on the UI thread (wx.CallAfter);
#                                       default: call immediately
#
#   Defaults: message -> logging; questions -> None; schedule -> a
#   threading.Timer (so a loop still advances headless; GUI replaces it).
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import logging
import threading

logger = logging.getLogger(__name__)

_LEVELS = {"info": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR}


def _default_schedule(millis, fn):
    t = threading.Timer(max(0, millis) / 1000.0, fn)
    t.daemon = True
    t.start()
    return t


def _default_message(text, title="AntennaCAT", kind="info"):
    logger.log(_LEVELS.get(kind, logging.INFO), f"[{title}] {text}")


def _default_ask_yes_no(text, title="AntennaCAT"):
    logger.info(f"[{title}] {text} (no UI: unanswered)")
    return None


def _default_ask_open_file(title="Open", wildcard="*.*"):
    logger.info(f"[{title}] file dialog requested with no UI installed")
    return None


def _default_ask_save_file(title="Save", wildcard="*.*", default_name=""):
    logger.info(f"[{title}] save dialog requested with no UI installed")
    return None


def _default_call_on_ui(fn, *args, **kwargs):
    return fn(*args, **kwargs)


schedule = _default_schedule
call_on_ui = _default_call_on_ui
message = _default_message
ask_yes_no = _default_ask_yes_no
ask_open_file = _default_ask_open_file
ask_save_file = _default_ask_save_file


def install(**impls):
    """Replace any of the hooks: install(schedule=..., message=..., ...)."""
    g = globals()
    for name, fn in impls.items():
        if name not in ("schedule", "call_on_ui", "message", "ask_yes_no", "ask_open_file", "ask_save_file"):
            raise KeyError(f"unknown ui hook {name!r}")
        g[name] = fn if fn is not None else g["_default_" + name]


def reset():
    install(schedule=None, call_on_ui=None, message=None, ask_yes_no=None, ask_open_file=None, ask_save_file=None)
