##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/gui/page_optimizer/notebook_optimizer/optimizer_panels/manifest_panels.py'
#
#   Schema-driven optimizer parameter panels (build plan 3.1). Replaces the
#   20 hand-built leaf panels (swarm_settings_panels/, quantum_settings_panels/,
#   glods_settings_panels/, sweep_settings_panels/, bayesian_settings_panels/)
#   and the if/elif show-hide chains in the family pages.
#
#     OptimizerParamsPanel(parent, name)
#         renders one manifest (src/optimizers/manifests/<name>.json) as a
#         two-pairs-per-row label/field grid, like the old panels.
#         getOptimizerInputs(is_surrogate=False) -> (df, noError) with the SAME
#         column names the old panels produced (prefixed 'sm_' when
#         is_surrogate). Values are typed and range-checked via
#         optimizers.manifests.coerce_value; bad fields are highlighted and
#         listed in the status text.
#         setValues({key: value}) fills the fields (project load).
#
#     ManifestStack(parent, names)
#         one OptimizerParamsPanel per name, show one at a time. Drop-in for
#         the old TuningPage: set_optimizer_tuning_panel(display_text) -> name,
#         getOptimizerInputs(name, is_surrogate=False).
#
#     ManifestSettingsNotebook(parent, names)
#         the one-page wx.Notebook the family pages embed.
#
#   DPI: widths go through FromDIP; sizers own the geometry.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import logging

import pandas as pd
import wx

import project.config.antennaCAT_config as c
from optimizers import manifests as mf

logger = logging.getLogger(__name__)

INPUT_BOX_WIDTH = 60          # dips
LABEL_BORDER = 5
FIELD_BORDER = 3
ERROR_BG = (255, 210, 210)


class OptimizerParamsPanel(wx.Panel):
    def __init__(self, parent, name, box_label=None, status_cb=None):
        wx.Panel.__init__(self, parent=parent)
        self.parent = parent
        self.name = name
        self.manifest = mf.get(name)
        self.status_cb = status_cb
        self._fields = {}          # key -> wx control | list of controls (float_list)
        self._params = {p["key"]: p for p in self.manifest["parameters"]}
        self.SetBackgroundColour(c.MAIN_BACKGROUND_COLOR)

        box = wx.StaticBox(self, label=box_label if box_label is not None else "")
        box.SetMinSize(self.FromDIP(wx.Size(300, -1)))
        visible = [p for p in self.manifest["parameters"] if not p.get("hidden")]

        # two (label, field) pairs per row -> 4 columns, like the old panels
        grid = wx.FlexGridSizer(cols=4, vgap=self.FromDIP(2), hgap=self.FromDIP(4))
        grid.AddGrowableCol(1)
        grid.AddGrowableCol(3)
        cells = []
        for p in visible:
            cells.extend(self._make_param(box, p))
        for label, field in cells:
            grid.Add(label, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, border=self.FromDIP(LABEL_BORDER))
            grid.Add(field, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(FIELD_BORDER))
        if len(cells) % 2:
            grid.AddSpacer(0)
            grid.AddSpacer(0)

        boxSizer = wx.BoxSizer(wx.VERTICAL)
        boxSizer.AddSpacer(self.FromDIP(10))
        boxSizer.Add(grid, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(3))
        box.SetSizer(boxSizer)
        pageSizer = wx.BoxSizer(wx.VERTICAL)
        pageSizer.Add(box, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(5))
        self.SetSizer(pageSizer)

    # -- widgets ------------------------------------------------------------
    def _text(self, parent, value, p):
        t = wx.TextCtrl(parent, value=str(value))
        t.SetMinSize(self.FromDIP(wx.Size(INPUT_BOX_WIDTH, -1)))
        if p.get("help"):
            t.SetToolTip(p["help"])
        return t

    def _make_param(self, parent, p):
        """-> [(label_widget, field_widget), ...]; float_list yields one pair per item."""
        t = p["type"]
        if t == "float_list":
            ctrls, pairs = [], []
            labels = p.get("item_labels") or [f"{p['label']} {i + 1}" for i in range(len(p["default"]))]
            for lbl, v in zip(labels, p["default"]):
                st = wx.StaticText(parent, label=lbl)
                tc = self._text(parent, v, p)
                ctrls.append(tc)
                pairs.append((st, tc))
            self._fields[p["key"]] = ctrls
            return pairs
        st = wx.StaticText(parent, label=p["label"])
        if t == "bool":
            w = wx.CheckBox(parent)
            w.SetValue(bool(p["default"]))
        elif t == "enum":
            w = wx.ComboBox(parent, choices=list(p["choices"]), style=wx.CB_READONLY)
            w.SetValue(str(p["default"]))
            w.SetMinSize(self.FromDIP(wx.Size(INPUT_BOX_WIDTH + 50, -1)))
        else:
            w = self._text(parent, p["default"], p)
        if p.get("help"):
            w.SetToolTip(p["help"])
            st.SetToolTip(p["help"])
        self._fields[p["key"]] = w
        return [(st, w)]

    # -- values -------------------------------------------------------------
    def _raw(self, key):
        w = self._fields[key]
        if isinstance(w, list):
            return [x.GetValue() for x in w]
        return w.GetValue()

    def _mark(self, key, bad):
        w = self._fields.get(key)
        if w is None:
            return
        for x in (w if isinstance(w, list) else [w]):
            x.SetBackgroundColour(ERROR_BG if bad else wx.NullColour)
            x.Refresh()

    def getValues(self):
        """-> (typed {key: value}, [errors]); hidden params take their defaults."""
        raw = {k: self._raw(k) for k in self._fields}
        typed, errors = mf.coerce_all(self.name, raw)
        bad_keys = set()
        for e in errors:
            for key, p in self._params.items():
                if e.startswith(p.get("label", key) + ":"):
                    bad_keys.add(key)
        for key in self._fields:
            self._mark(key, key in bad_keys)
        return typed, errors

    def setValues(self, values):
        """Fill fields from {key: value} (e.g. manifests.values_from_frame of a loaded project)."""
        for key, v in values.items():
            w = self._fields.get(key)
            if w is None:
                continue
            if isinstance(w, list):
                try:
                    for x, item in zip(w, list(v)):
                        x.SetValue(str(item))
                except TypeError:
                    pass
            elif isinstance(w, wx.CheckBox):
                w.SetValue(bool(v))
            else:
                w.SetValue(str(v))

    def getOptimizerInputs(self, is_surrogate=False):
        """(df, noError) in the columns the controllers read. is_surrogate
        -> 'sm_' prefix and sm_optimizer_name (internal optimizer)."""
        typed, errors = self.getValues()
        if errors:
            msg = "ERROR in " + self.manifest["display_name"] + " parameters:\n  " + "\n  ".join(errors)
            logger.error(msg)
            if self.status_cb:
                self.status_cb(msg)
            return pd.DataFrame({}), False
        prefix = "sm_" if is_surrogate else ""
        return mf.to_frame(self.name, typed, prefix=prefix), True


class ManifestStack(wx.Panel):
    """One OptimizerParamsPanel per manifest name; shows one at a time."""

    def __init__(self, parent, names, default=None, status_cb=None, make_panel=None):
        wx.Panel.__init__(self, parent=parent)
        self.parent = parent
        self.names = list(names)
        self.panels = {}
        make_panel = make_panel or (lambda par, n: OptimizerParamsPanel(par, n, status_cb=status_cb))
        sizer = wx.BoxSizer(wx.VERTICAL)
        for n in self.names:
            p = make_panel(self, n)
            self.panels[n] = p
            sizer.Add(p, 1, wx.ALL | wx.EXPAND, border=self.FromDIP(3))
            p.Hide()
        self.SetSizer(sizer)
        self.current = None
        self.show(default or self.names[0])

    def show(self, name):
        if name not in self.panels:
            raise KeyError(f"{name!r} is not in this stack: {self.names}")
        self.Freeze()
        try:
            for n, p in self.panels.items():
                p.Show(n == name)
            self.current = name
            self.Layout()
            top = self.GetTopLevelParent()
            if top:
                top.Layout()
        finally:
            self.Thaw()
        return name

    # old TuningPage surface -----------------------------------------------
    def set_optimizer_tuning_panel(self, display_text):
        for n in self.names:
            if mf.display_name(n) == display_text or n == display_text:
                return self.show(n)
        logger.error(f"optimizer not recognized: {display_text!r}. Select an option from the dropdown menu to continue!")
        return self.current

    def getOptimizerInputs(self, name, is_surrogate=False):
        if name not in self.panels:
            logger.error(f"ERROR: optimizer name {name!r} not in this panel set")
            return pd.DataFrame({}), False
        df, noError = self.panels[name].getOptimizerInputs(is_surrogate)
        if noError is False:
            logger.error("ERROR: error in optimizer input values. check inputs.")
        return df, noError

    def setValues(self, name, values):
        if name in self.panels:
            self.panels[name].setValues(values)

    def display_names(self):
        return [mf.display_name(n) for n in self.names]


class SurrogateModelPanel(wx.Panel):
    """A surrogate model = the shared search parameters (SURROGATE_SEARCH:
    init_samples, xi, num_restarts, tolerance, max_iterations) + the model's
    own parameters. getOptimizerInputs() emits exactly the columns the old
    bayesian_settings_panels did: surrogate_model (legacy id), init_samples,
    sm_init_samples, xi, num_restarts, tolerance, max_iterations, <model
    keys>, sm_model_name."""

    def __init__(self, parent, sm_name, status_cb=None):
        wx.Panel.__init__(self, parent=parent)
        self.name = sm_name
        self.manifest = mf.get(sm_name)
        self.SetBackgroundColour(c.MAIN_BACKGROUND_COLOR)
        self.search = OptimizerParamsPanel(self, mf.SURROGATE_SEARCH, box_label="Search", status_cb=status_cb)
        self.model = OptimizerParamsPanel(self, sm_name, box_label=self.manifest["display_name"], status_cb=status_cb)
        min_init = int(self.manifest.get("min_init_samples", 1))
        if min_init > 1:
            self.search.setValues({"init_samples": min_init})
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.search, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(2))
        sizer.Add(self.model, 0, wx.ALL | wx.EXPAND, border=self.FromDIP(2))
        self.SetSizer(sizer)

    def getValues(self):
        sv, se = self.search.getValues()
        mv, me = self.model.getValues()
        min_init = int(self.manifest.get("min_init_samples", 1))
        if not se and sv.get("init_samples", 1) < min_init:
            se = [f"Initial Num. Samples: {self.manifest['display_name']} needs at least {min_init}"]
            self.search._mark("init_samples", True)
        return {**sv, **mv}, se + me

    def setValues(self, values):
        self.search.setValues(values)
        self.model.setValues(values)

    def getOptimizerInputs(self, is_surrogate=False):
        typed, errors = self.getValues()
        if errors:
            msg = "ERROR in " + self.manifest["display_name"] + " parameters:\n  " + "\n  ".join(errors)
            logger.error(msg)
            return pd.DataFrame({}), False
        search = mf.to_frame(mf.SURROGATE_SEARCH, typed, include_name=False)
        model = mf.to_frame(self.name, typed)          # adds sm_model_name + surrogate_model
        df = pd.concat([search, model], axis=1)
        df["sm_init_samples"] = pd.Series([typed["init_samples"]])
        return df, True


def surrogate_model_stack(parent, names, default=None, status_cb=None):
    return ManifestStack(parent, names, default=default, status_cb=status_cb,
                         make_panel=lambda par, n: SurrogateModelPanel(par, n, status_cb=status_cb))


class ManifestSettingsNotebook(wx.Notebook):
    """The 'Optimizer Parameters' notebook the family pages embed."""

    def __init__(self, parent, names, default=None, status_cb=None, page_title="Optimizer Parameters",
                 surrogate_models=False):
        wx.Notebook.__init__(self, parent=parent)
        self.parent = parent
        if surrogate_models:
            self.page_tuning = surrogate_model_stack(self, names, default=default, status_cb=status_cb)
        else:
            self.page_tuning = ManifestStack(self, names, default=default, status_cb=status_cb)
        self.AddPage(self.page_tuning, page_title)

    def set_optimizer_tuning_panel(self, display_text):
        return self.page_tuning.set_optimizer_tuning_panel(display_text)

    def getOptimizerInputs(self, name, is_surrogate=False):
        return self.page_tuning.getOptimizerInputs(name, is_surrogate)

    def setValues(self, name, values):
        self.page_tuning.setValues(name, values)


# ---------------------------------------------------------------------------
# project load: restore an optimizer page from DC.optimizerParameters
# ---------------------------------------------------------------------------

BOUNDARY_NAMES = {1: "Random", 2: "Reflection", 3: "Absorption", 4: "Invisible"}


def apply_loaded_params(page, DC, name_attr="optimizerName", dropdown_attr="optimizerDropDown",
                        sm_mode=False):
    """Fill a family page from the loaded project:
    * pick the saved optimizer (or surrogate model, sm_mode) in the dropdown and
      switch the manifest stack to it,
    * set the boundary dropdown,
    * fill the parameter fields from the saved frame (keys missing from the
      frame keep their defaults).
    Returns the restored name or None. Never raises: a project saved by an older
    version simply restores what it can."""
    try:
        df = DC.getOptimizerParameters()
        if df is None or len(getattr(df, "columns", [])) == 0:
            return None
        col = "sm_model_name" if sm_mode else "optimizer_name"
        if col not in df.columns:
            return None
        name = str(df[col].iloc[0])
        if name not in page.notebook_settings.page_tuning.panels:
            return None                      # saved optimizer belongs to another family page
        display = mf.display_name(name)
        dd = getattr(page, dropdown_attr)
        dd.SetValue(display)
        page.notebook_settings.set_optimizer_tuning_panel(display)
        setattr(page, name_attr, name)
        values = mf.values_from_frame(name, df)
        if sm_mode:
            values.update(mf.values_from_frame(mf.SURROGATE_SEARCH, df))
        page.notebook_settings.setValues(name, values)
        if "boundary" in df.columns and hasattr(page, "boundaryDropDown"):
            try:
                b = int(df["boundary"].iloc[0])
                page.boundaryDropDown.SetValue(BOUNDARY_NAMES.get(b, "Random"))
                page.boundary = b
            except (TypeError, ValueError):
                pass
        page.Layout()
        return name
    except Exception as e:   # loading must never take the page down
        logger.error(f"could not restore optimizer settings from project: {e}")
        return None
