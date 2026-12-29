##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/gui/ui_hooks_wx.py'
#   wxPython implementations of helper_func.ui_hooks. gui_main installs them
#   once at startup; everything under optimizers/, simulation_integrator/,
#   project/ stays wx-free.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import threading

import wx

from helper_func import ui_hooks


def _on_ui_blocking(fn, *args):
    """Run fn on the wx main thread and wait for its result. Worker threads
    (helper_func.worker) use this for questions and file dialogs."""
    if wx.IsMainThread():
        return fn(*args)
    done = threading.Event()
    box = {}

    def runner():
        try:
            box["result"] = fn(*args)
        except Exception as e:   # surface in the worker, not the UI loop
            box["error"] = e
        finally:
            done.set()
    wx.CallAfter(runner)
    done.wait()
    if "error" in box:
        raise box["error"]
    return box.get("result")

_ICONS = {"info": wx.ICON_INFORMATION, "warning": wx.ICON_WARNING, "error": wx.ICON_ERROR}


def _schedule(millis, fn):
    if wx.IsMainThread():
        return wx.CallLater(max(1, int(millis)), fn)
    # wx.CallLater must be created on the main thread
    return wx.CallAfter(lambda: wx.CallLater(max(1, int(millis)), fn))


def _call_on_ui(fn, *args, **kwargs):
    if wx.IsMainThread():
        return fn(*args, **kwargs)
    wx.CallAfter(fn, *args, **kwargs)


def _message(text, title="AntennaCAT", kind="info"):
    def show():
        wx.MessageBox(str(text), title, wx.OK | _ICONS.get(kind, wx.ICON_INFORMATION))
    if wx.IsMainThread():
        show()
    else:
        wx.CallAfter(show)      # fire-and-forget from a worker


def _ask_yes_no(text, title="AntennaCAT"):
    return _on_ui_blocking(_ask_yes_no_main, text, title)


def _ask_yes_no_main(text, title):
    dlg = wx.MessageDialog(None, str(text), title, wx.YES_NO | wx.ICON_QUESTION)
    try:
        result = dlg.ShowModal()
    finally:
        dlg.Destroy()
    if result == wx.ID_YES:
        return True
    if result == wx.ID_NO:
        return False
    return None


def _ask_open_file(title="Open", wildcard="All files (*.*)|*.*"):
    return _on_ui_blocking(_ask_open_file_main, title, wildcard)


def _ask_open_file_main(title, wildcard):
    with wx.FileDialog(None, title, wildcard=wildcard, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
        if dlg.ShowModal() == wx.ID_CANCEL:
            return None
        return dlg.GetPath()


def _ask_save_file(title="Save", wildcard="All files (*.*)|*.*", default_name=""):
    return _on_ui_blocking(_ask_save_file_main, title, wildcard, default_name)


def _ask_save_file_main(title, wildcard, default_name):
    with wx.FileDialog(None, title, defaultFile=default_name, wildcard=wildcard,
                       style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
        if dlg.ShowModal() == wx.ID_CANCEL:
            return None
        return dlg.GetPath()


def install():
    ui_hooks.install(schedule=_schedule, call_on_ui=_call_on_ui, message=_message, ask_yes_no=_ask_yes_no,
                     ask_open_file=_ask_open_file, ask_save_file=_ask_save_file)
