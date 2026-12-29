##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   '.src/gui/page_optimizer/notebook_optimizer/optimizer_panels/surrogate_settings_panels/panel_surrogate_approx.py'
#   Surrogate model approximator + search parameters.
#   Parameter panels are generated from src/optimizers/manifests/ (see
#   manifest_panels.py); this page owns the dropdown and exposes the
#   same API panel_SURROGATE.py has always called:
#       getOptimizerName(), set_optimizer_tuning_panel(txt),
#       getOptimizerInputs(name, is_surrogate)
#
#   Author(s): Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import wx
import logging
logger = logging.getLogger(__name__)

import project.config.antennaCAT_config as c
from optimizers import manifests as mf
from gui.page_optimizer.notebook_optimizer.optimizer_panels.manifest_panels import ManifestStack, surrogate_model_stack

MAIN_BACKGROUND_COLOR = c.MAIN_BACKGROUND_COLOR
BOUNDARY_LIST = c.BOUNDARY_LIST

NAMES = [mf.name_for_display(t, 'surrogate_model') for t in c.SURROGATE_LIST]


class SurrogateApproxPage(wx.Panel):
    def __init__(self, parent):
        wx.Panel.__init__(self, parent=parent)
        self.parent = parent
        self.optimizerName = NAMES[0]   # matches the dropdown's initial value


        boxOptimizer = wx.StaticBox(self, label="Select a Surrogate Model:")
        optTypes = [mf.display_name(n) for n in NAMES]
        self.optimizerDropDown = wx.ComboBox(boxOptimizer, choices=optTypes, style=wx.CB_READONLY)
        self.optimizerDropDown.SetMinSize(self.FromDIP(wx.Size(280, -1)))
        self.optimizerDropDown.SetValue(optTypes[0])
        self.optimizerDropDown.Bind(wx.EVT_COMBOBOX, self.optimizerDesignSelectionChange)
        optimizerSizer = wx.BoxSizer(wx.VERTICAL)
        optimizerSizer.AddSpacer(self.FromDIP(10))
        optimizerSizer.Add(self.optimizerDropDown, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(4))
        boxOptimizer.SetSizer(optimizerSizer)

        pageSizer = wx.BoxSizer(wx.VERTICAL)
        pageSizer.Add(boxOptimizer, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(3))

        # the parameter panels (one per optimizer, generated from manifests)
        self.stack = surrogate_model_stack(self, NAMES, status_cb=getattr(self.parent, 'updateStatusText', None))
        pageSizer.Add(self.stack, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(3))
        self.SetSizer(pageSizer)

    def optimizerDesignSelectionChange(self, evt):
        boxText = evt.GetEventObject().GetValue()
        self.optimizerName = self.set_optimizer_tuning_panel(boxText)
        self.Layout()

    def getOptimizerName(self):
        return self.optimizerName

    def set_optimizer_tuning_panel(self, txt):
        return self.stack.set_optimizer_tuning_panel(str(txt))

    def getOptimizerInputs(self, optimizerName, is_surrogate=False):
        return self.stack.getOptimizerInputs(optimizerName, is_surrogate)

    def setValues(self, optimizerName, values):
        self.stack.setValues(optimizerName, values)
