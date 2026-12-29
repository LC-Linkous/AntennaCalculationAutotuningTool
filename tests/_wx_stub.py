##--------------------------------------------------------------------\
#   'tests/_wx_stub.py'
#   TEMPORARY test-only stub for wxPython, installed by conftest.py ONLY
#   when wxPython is not importable (headless CI without a wx wheel).
#
#   WHY THIS EXISTS (Phase 0 finding): NINE non-GUI modules import wx —
#       project/config/antennaCAT_config.py    (wx.Colour constants)
#       optimizers/optimizer_integrator.py     (wx.MessageBox / FileDialog)
#       batch/batch.py                         (wx.MessageDialog)
#       helper_func/fileIO_helperFuncs.py      (wx.MessageBox)
#       simulation_integrator/{ANSYS,CST,EMPIRE,COMSOL,FEKO}/simIntegrator_*.py
#                                              (MessageDialog; ANSYS also CallLater)
#   which makes ALL core modules un-importable headless. Phase 5 removes
#   wx from core (error callbacks instead of dialogs; colors as plain RGB),
#   at which point this stub MUST be deleted and the Phase 5 CI guard
#   ("no `import wx` outside src/gui") takes over.
#
#   Design: data types behave (Colour is a tuple); interactive dialogs are
#   recorded on `calls` and return safe defaults, so a core code path that
#   would have popped a dialog is visible in test output instead of hanging.
##--------------------------------------------------------------------\

import sys
import types

calls = []  # (api_name, args) tuples, inspectable by tests


class Colour(tuple):
    def __new__(cls, r=0, g=0, b=0, a=255):
        return super().__new__(cls, (r, g, b, a))


def _record(name, ret=None):
    def _fn(*args, **kwargs):
        calls.append((name, args))
        return ret
    return _fn


class _Dialog:
    def __init__(self, *args, **kwargs):
        calls.append((type(self).__name__, args))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ShowModal(self):
        return ID_CANCEL  # never proceed through an interactive path headless

    def GetPath(self):
        return ""

    def Destroy(self):
        pass


class MessageDialog(_Dialog):
    pass


class FileDialog(_Dialog):
    pass


# constants used by the four core modules
OK = 4
ICON_ERROR = 512
YES_NO = 10
ICON_QUESTION = 1024
ID_YES = 5103
ID_NO = 5104
ID_CANCEL = 5101
FD_SAVE = 2
FD_OVERWRITE_PROMPT = 4
FD_OPEN = 1
FD_FILE_MUST_EXIST = 16

MessageBox = _record("MessageBox", ret=OK)


class CallLater:
    """Records the scheduling request; never fires headless (no event loop)."""
    def __init__(self, millis, callableObj, *args, **kwargs):
        calls.append(("CallLater", (millis, getattr(callableObj, "__name__", str(callableObj)))))

    def Stop(self):
        pass


def install():
    """Install this stub as the 'wx' module. Call ONLY if real wx is absent."""
    mod = types.ModuleType("wx")
    for name, val in globals().items():
        if not name.startswith("_") and name not in ("sys", "types", "install"):
            setattr(mod, name, val)
    sys.modules["wx"] = mod
    return mod
