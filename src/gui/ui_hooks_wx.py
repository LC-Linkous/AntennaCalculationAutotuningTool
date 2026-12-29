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

import wx

from helper_func import ui_hooks

_ICONS = {"info": wx.ICON_INFORMATION, "warning": wx.ICON_WARNING, "error": wx.ICON_ERROR}


def _schedule(millis, fn):
    return wx.CallLater(max(1, int(millis)), fn)


def _message(text, title="AntennaCAT", kind="info"):
    wx.MessageBox(str(text), title, wx.OK | _ICONS.get(kind, wx.ICON_INFORMATION))


def _ask_yes_no(text, title="AntennaCAT"):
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
    with wx.FileDialog(None, title, wildcard=wildcard, style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
        if dlg.ShowModal() == wx.ID_CANCEL:
            return None
        return dlg.GetPath()


def _ask_save_file(title="Save", wildcard="All files (*.*)|*.*", default_name=""):
    with wx.FileDialog(None, title, defaultFile=default_name, wildcard=wildcard,
                       style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
        if dlg.ShowModal() == wx.ID_CANCEL:
            return None
        return dlg.GetPath()


def install():
    ui_hooks.install(schedule=_schedule, message=_message, ask_yes_no=_ask_yes_no,
                     ask_open_file=_ask_open_file, ask_save_file=_ask_save_file)
