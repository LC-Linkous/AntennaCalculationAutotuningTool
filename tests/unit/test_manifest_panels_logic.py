##--------------------------------------------------------------------\
#   'tests/unit/test_manifest_panels_logic.py'
#   Exercises manifest_panels.py (value handling, prefixing, validation,
#   stack switching) against a minimal FAKE wx -- enough to catch attribute
#   errors and data bugs without a display. Layout/rendering is covered by
#   tests/gui_render/test_manifest_panels_render.py on Windows CI.
##--------------------------------------------------------------------\

import importlib
import sys
import types

import pytest

from optimizers import manifests as mf


# ---------------------------------------------------------------------------
# a tiny fake wx: widgets hold values; sizers/frames are inert
# ---------------------------------------------------------------------------

def _fake_wx():
    wx = types.ModuleType("wx")

    class Size:
        def __init__(self, w=-1, h=-1): self.w, self.h = w, h

    class Window:
        def __init__(self, parent=None, *a, **k):
            self.parent = parent; self._shown = True; self._bg = None; self._tip = None; self._min = None
            self._children = []
            if parent is not None and hasattr(parent, "_children"):
                parent._children.append(self)
        def SetBackgroundColour(self, c): self._bg = c
        def GetBackgroundColour(self): return self._bg
        def SetMinSize(self, s): self._min = s
        def SetToolTip(self, t): self._tip = t
        def Show(self, show=True): self._shown = bool(show)
        def Hide(self): self._shown = False
        def IsShown(self): return self._shown
        def Layout(self): pass
        def Refresh(self): pass
        def Freeze(self): pass
        def Thaw(self): pass
        def Destroy(self): pass
        def SetSizer(self, s): self._sizer = s
        def FromDIP(self, v): return v
        def GetTopLevelParent(self): return None
        def GetId(self): return id(self)
        def GetItems(self): return list(getattr(self, "_choices", []))

    class Panel(Window):
        pass

    class Notebook(Window):
        def AddPage(self, page, title): self._pages = getattr(self, "_pages", []) + [(page, title)]

    class StaticBox(Window):
        def __init__(self, parent=None, label="", **k):
            super().__init__(parent); self.label = label

    class StaticText(Window):
        def __init__(self, parent=None, label="", **k):
            super().__init__(parent); self.label = label

    class TextCtrl(Window):
        def __init__(self, parent=None, value="", **k):
            super().__init__(parent); self._v = str(value)
        def GetValue(self): return self._v
        def SetValue(self, v): self._v = str(v)

    class CheckBox(Window):
        def __init__(self, parent=None, **k):
            super().__init__(parent); self._v = False
        def GetValue(self): return self._v
        def SetValue(self, v): self._v = bool(v)

    class ComboBox(Window):
        def __init__(self, parent=None, choices=(), style=0, **k):
            super().__init__(parent); self._choices = list(choices); self._v = ""
        def GetValue(self): return self._v
        def SetValue(self, v): self._v = str(v)
        def Bind(self, *a, **k): pass

    class Sizer:
        def __init__(self, *a, **k): self.items = []
        def Add(self, *a, **k): self.items.append(a[0] if a else None)
        def AddSpacer(self, *a): pass
        def AddGrowableCol(self, *a): pass

    class Event:
        def __init__(self, *a, **k): self._obj = None
        def SetEventObject(self, o): self._obj = o
        def GetEventObject(self): return self._obj

    wx.Size, wx.Window, wx.Panel, wx.Notebook = Size, Window, Panel, Notebook
    wx.StaticBox, wx.StaticText, wx.TextCtrl, wx.CheckBox, wx.ComboBox = StaticBox, StaticText, TextCtrl, CheckBox, ComboBox
    wx.BoxSizer = wx.FlexGridSizer = Sizer
    wx.CommandEvent = Event
    wx.NullColour = None
    for name in ("VERTICAL", "HORIZONTAL", "ALL", "EXPAND", "ALIGN_CENTER_VERTICAL", "CB_READONLY",
                 "EVT_COMBOBOX", "wxEVT_COMBOBOX", "ALIGN_RIGHT", "OK", "ICON_ERROR"):
        setattr(wx, name, 1)
    wx.MessageBox = lambda *a, **k: None
    return wx


@pytest.fixture
def mp(monkeypatch):
    """manifest_panels imported against the fake wx (module reloaded)."""
    real = sys.modules.get("wx")
    monkeypatch.setitem(sys.modules, "wx", _fake_wx())
    name = "gui.page_optimizer.notebook_optimizer.optimizer_panels.manifest_panels"
    sys.modules.pop(name, None)
    mod = importlib.import_module(name)
    yield mod
    sys.modules.pop(name, None)
    if real is not None:
        sys.modules["wx"] = real


# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", mf.ordered_names("internal") + ["MULTIGLODS", "GRID_SWEEP", "RANDOM_SWEEP", "BAYESIAN"])
def test_panel_defaults_prefix_and_roundtrip(mp, name):
    panel = mp.OptimizerParamsPanel(None, name)
    df, ok = panel.getOptimizerInputs()
    assert ok
    exp = mf.to_frame(name)
    assert list(df.columns) == list(exp.columns)
    for col in exp.columns:
        a, b = df[col][0], exp[col][0]
        assert (list(a) if isinstance(b, list) else a) == b, (name, col)
    sm, ok = panel.getOptimizerInputs(is_surrogate=True)
    assert ok and all(c.startswith("sm_") for c in sm.columns) and sm["sm_optimizer_name"][0] == name
    # hidden params are not widgets but are emitted
    for p in mf.get(name)["parameters"]:
        assert (p["key"] in panel._fields) == (not p.get("hidden"))
    # setValues -> getValues round trip
    vals = {p["key"]: (p["default"] if p["type"] in ("enum", "bool") else
                       ([v * 2 for v in p["default"]] if p["type"] == "float_list" else (p["default"] * 2 or 1)))
            for p in mf.get(name)["parameters"] if not p.get("hidden")}
    panel.setValues(vals)
    typed, errors = panel.getValues()
    assert not errors and all(typed[k] == v for k, v in vals.items())


def test_invalid_input_is_rejected_and_reported(mp):
    msgs = []
    panel = mp.OptimizerParamsPanel(None, "PSO_PYTHON", status_cb=msgs.append)
    panel._fields["num_particles"].SetValue("ten")
    panel._fields["weights"][1].SetValue("")
    df, ok = panel.getOptimizerInputs()
    assert ok is False and df.empty
    assert msgs and "No. of Particles" in msgs[0] and "Weights" in msgs[0]
    assert panel._fields["num_particles"]._bg == mp.ERROR_BG
    assert panel._fields["velocity_limit"]._bg is None
    panel.setValues({"num_particles": 10, "weights": [0.7, 1.5, 0.5]})
    df, ok = panel.getOptimizerInputs()
    assert ok and panel._fields["num_particles"]._bg is None


def test_bounds_from_manifest_are_enforced(mp):
    panel = mp.OptimizerParamsPanel(None, "CAT_SWARM")
    panel._fields["mixture_ratio"].SetValue("1.5")     # max 1
    _, ok = panel.getOptimizerInputs()
    assert ok is False


def test_stack_switching_and_display_names(mp):
    names = mf.ordered_names("swarm")
    stack = mp.ManifestStack(None, names)
    assert stack.current == names[0] and stack.panels[names[0]].IsShown()
    assert stack.set_optimizer_tuning_panel("improved_chicken_2015") == "CHICKEN_2015"
    assert stack.panels["CHICKEN_2015"].IsShown() and not stack.panels[names[0]].IsShown()
    assert stack.set_optimizer_tuning_panel("nope") == "CHICKEN_2015"     # unknown: keeps current, logs
    df, ok = stack.getOptimizerInputs("CHICKEN_2015")
    assert ok and df["weight_min"][0] == 0.4 and df["c_factor"][0] == 0.4   # the fields the old panel dropped
    _, ok = stack.getOptimizerInputs("BAYESIAN")                            # not in this stack
    assert ok is False


def test_surrogate_model_panels_emit_legacy_columns(mp):
    stack = mp.surrogate_model_stack(None, mf.ordered_names("surrogate_model"))
    for n in stack.names:
        df, ok = stack.getOptimizerInputs(n)
        assert ok, n
        for col in ("surrogate_model", "init_samples", "sm_init_samples", "xi", "num_restarts",
                    "tolerance", "max_iterations", "sm_model_name"):
            assert col in df.columns, (n, col)
        assert df["sm_model_name"][0] == n and df["surrogate_model"][0] == mf.get(n)["legacy_id"]
    kr = stack.panels["KRIGING"]
    assert kr.getOptimizerInputs()[0]["init_samples"][0] == 2        # min_init_samples applied
    kr.setValues({"init_samples": 1})
    _, ok = kr.getOptimizerInputs()
    assert ok is False                                                # and enforced


def test_surrogate_subpages_construct_and_switch(mp, monkeypatch):
    """The three SURROGATE sub-pages against the fake wx: dropdown items come
    from the manifests, selection switches the stack, inputs come out typed."""
    import importlib
    import project.config.antennaCAT_config as c
    pages = {}
    for modname, cls in (("panel_base_optimizer", "BaseOptimizerPage"),
                         ("panel_internal_optimizer", "InternalOptimizerPage"),
                         ("panel_surrogate_approx", "SurrogateApproxPage")):
        full = "gui.page_optimizer.notebook_optimizer.optimizer_panels.surrogate_settings_panels." + modname
        sys.modules.pop(full, None)
        pages[cls] = getattr(importlib.import_module(full), cls)
    wx = sys.modules["wx"]

    parent = wx.Panel(None); parent.updateStatusText = lambda t: None
    base = pages["BaseOptimizerPage"](parent)
    assert base.optimizerDropDown.GetItems() == c.BASE_OPTIMIZERS_LIST
    assert base.getOptimizerName() == "PSO_BASIC" and base.getBoundarySelection() == 1
    for display in c.BASE_OPTIMIZERS_LIST:
        base.optimizerDropDown.SetValue(display)
        evt = wx.CommandEvent(); evt.SetEventObject(base.optimizerDropDown)
        base.optimizerDesignSelectionChange(evt)
        assert mf.display_name(base.getOptimizerName()) == display
        df, ok = base.getOptimizerInputs(base.getOptimizerName())
        assert ok and df["optimizer_name"][0] == base.getOptimizerName()

    internal = pages["InternalOptimizerPage"](parent)
    assert internal.optimizerDropDown.GetItems() == c.INTERNAL_OPTIMIZERS_LIST
    df, ok = internal.getOptimizerInputs(internal.getOptimizerName(), is_surrogate=True)
    assert ok and all(col.startswith("sm_") for col in df.columns)

    approx = pages["SurrogateApproxPage"](parent)
    assert approx.optimizerDropDown.GetItems() == c.SURROGATE_LIST
    assert approx.getOptimizerName() == "GAUSSIAN_PROCESS"       # SURROGATE_LIST[0]
    assert not hasattr(approx, "getBoundarySelection")
    df, ok = approx.getOptimizerInputs(approx.getOptimizerName())
    assert ok and df["sm_model_name"][0] == "GAUSSIAN_PROCESS"


def test_apply_loaded_params_restores_page_from_saved_frame(mp):
    """A saved project's optimizerParameters frame restores the dropdown,
    boundary and fields; keys the file lacks keep their defaults."""
    import project.config.antennaCAT_config as c
    from project.config.design_config import DesignConfiguration
    wx = sys.modules["wx"]

    class Page(wx.Panel):
        def __init__(self):
            super().__init__(None)
            self.optimizerName = "PSO_BASIC"; self.boundary = 1
            self.optimizerDropDown = wx.ComboBox(self, choices=[mf.display_name(n) for n in mf.ordered_names("swarm")])
            self.boundaryDropDown = wx.ComboBox(self, choices=c.BOUNDARY_LIST)
            self.notebook_settings = mp.ManifestSettingsNotebook(self, mf.ordered_names("swarm"))
    page = Page()
    DC = DesignConfiguration()
    saved = mf.to_frame("CHICKEN_2015", {"rooster_number": 4, "c_factor": 0.75})
    saved["boundary"] = [3]
    saved = saved.drop(columns=["hen_number"])        # older file without this key
    DC.setOptimizerParameters(saved)

    assert mp.apply_loaded_params(page, DC) == "CHICKEN_2015"
    assert page.optimizerName == "CHICKEN_2015"
    assert page.optimizerDropDown.GetValue() == "improved_chicken_2015"
    assert page.boundaryDropDown.GetValue() == "Absorption" and page.boundary == 3
    assert page.notebook_settings.page_tuning.current == "CHICKEN_2015"
    df, ok = page.notebook_settings.getOptimizerInputs("CHICKEN_2015")
    assert ok and df["rooster_number"][0] == 4 and df["c_factor"][0] == 0.75 and df["hen_number"][0] == 3

    # a frame from another family: leaves the page alone, returns None
    DC.setOptimizerParameters(mf.to_frame("MULTIGLODS"))
    assert mp.apply_loaded_params(page, DC) is None
    assert page.optimizerName == "CHICKEN_2015"
