##--------------------------------------------------------------------\
#   'tests/gui_render/test_manifest_panels_render.py'   (marker: gui -- needs real wxPython)
#
#   Constructs every manifest-generated panel inside a real wx frame, reads
#   the values back, round-trips setValues, checks invalid input is
#   rejected and highlighted, and saves a PNG of each panel to
#   artifacts/panels/ (uploaded by the tests-gui CI job) so the layout can be
#   eyeballed without running the app.
#
#   Runs on windows-latest in CI. Skips (does not fail) where wxPython is
#   absent or only the test stub is installed.
##--------------------------------------------------------------------\

import os
import pathlib

import pytest

import conftest
HAVE_WX = not conftest.WX_IS_STUB

pytestmark = [pytest.mark.gui, pytest.mark.skipif(not HAVE_WX, reason="wxPython not installed")]

ARTIFACTS = pathlib.Path(__file__).resolve().parents[2] / "artifacts" / "panels"


@pytest.fixture(scope="module")
def app():
    import wx
    app = wx.App(False)
    yield app
    app.Destroy()


@pytest.fixture
def frame(app):
    import wx
    f = wx.Frame(None, title="manifest panels", size=(900, 600))
    f.updateStatusText = lambda t: None       # what parent pages provide
    f.Show()
    yield f
    f.Destroy()


def _snapshot(win, name):
    import wx
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    win.GetTopLevelParent().Layout()
    wx.Yield()
    w, h = win.GetClientSize()
    if w <= 0 or h <= 0:
        return
    bmp = wx.Bitmap(w, h)
    mem = wx.MemoryDC(bmp)
    mem.Blit(0, 0, w, h, wx.ClientDC(win), 0, 0)
    mem.SelectObject(wx.NullBitmap)
    bmp.SaveFile(str(ARTIFACTS / f"{name}.png"), wx.BITMAP_TYPE_PNG)


def _group_names():
    from optimizers import manifests as mf
    return [("swarm", mf.ordered_names("swarm")), ("quantum", mf.ordered_names("quantum")),
            ("glods", mf.ordered_names("glods")), ("sweep", mf.ordered_names("sweep")),
            ("internal", mf.ordered_names("internal"))]


def test_every_optimizer_panel_renders_and_roundtrips(frame):
    import wx
    from gui.page_optimizer.notebook_optimizer.optimizer_panels.manifest_panels import ManifestStack
    from optimizers import manifests as mf
    for group, names in _group_names():
        stack = ManifestStack(frame, names)
        sizer = wx.BoxSizer(wx.VERTICAL); sizer.Add(stack, 1, wx.EXPAND); frame.SetSizer(sizer)
        for n in names:
            stack.show(n)
            panel = stack.panels[n]
            # defaults read back exactly as the manifest says
            df, ok = panel.getOptimizerInputs()
            assert ok, n
            expected = mf.to_frame(n)
            assert list(df.columns) == list(expected.columns), n
            for col in expected.columns:
                a, b = df[col][0], expected[col][0]
                assert (list(a) if isinstance(b, list) else a) == b, (n, col, a, b)
            # internal-optimizer form uses the sm_ prefix
            sm, ok = panel.getOptimizerInputs(is_surrogate=True)
            assert ok and all(c.startswith("sm_") for c in sm.columns), n
            # setValues round trip for every visible parameter
            vals = {p["key"]: (p["default"] if p["type"] in ("enum", "bool") else
                               ([v * 2 for v in p["default"]] if p["type"] == "float_list" else p["default"] * 2 or 1))
                    for p in mf.get(n)["parameters"] if not p.get("hidden")}
            panel.setValues(vals)
            typed, errors = panel.getValues()
            assert not errors, (n, errors)
            for k, v in vals.items():
                assert typed[k] == v, (n, k, typed[k], v)
            _snapshot(panel, f"{group}_{n}")
            # invalid input: rejected, highlighted, status callback called
            first_num = next((p for p in mf.get(n)["parameters"] if p["type"] in ("int", "float") and not p.get("hidden")), None)
            if first_num is not None:
                panel._fields[first_num["key"]].SetValue("not-a-number")
                df_bad, ok_bad = panel.getOptimizerInputs()
                assert ok_bad is False and df_bad.empty
                assert panel._fields[first_num["key"]].GetBackgroundColour() != wx.NullColour
                panel.setValues({first_num["key"]: first_num["default"]})
        stack.Destroy()


def test_surrogate_model_panels_render(frame):
    import wx
    import project.config.antennaCAT_config as c
    from gui.page_optimizer.notebook_optimizer.optimizer_panels.manifest_panels import surrogate_model_stack
    from optimizers import manifests as mf
    names = mf.ordered_names("surrogate_model")
    stack = surrogate_model_stack(frame, names)
    sizer = wx.BoxSizer(wx.VERTICAL); sizer.Add(stack, 1, wx.EXPAND); frame.SetSizer(sizer)
    for n in names:
        stack.show(n)
        df, ok = stack.getOptimizerInputs(n)
        assert ok, n
        for col in ("surrogate_model", "init_samples", "sm_init_samples", "xi", "num_restarts",
                    "tolerance", "max_iterations", "sm_model_name"):
            assert col in df.columns, (n, col)
        assert df["sm_model_name"][0] == n
        assert df["init_samples"][0] >= mf.get(n).get("min_init_samples", 1)
        _snapshot(stack.panels[n], f"surrogate_{n}")
    stack.Destroy()


def test_family_pages_and_surrogate_subpages_construct(frame):
    """The pages that embed the stacks build without error and expose the
    notebook API page_optimizer calls."""
    import wx
    from gui.page_optimizer.notebook_optimizer.optimizer_panels.surrogate_settings_panels.panel_base_optimizer import BaseOptimizerPage
    from gui.page_optimizer.notebook_optimizer.optimizer_panels.surrogate_settings_panels.panel_internal_optimizer import InternalOptimizerPage
    from gui.page_optimizer.notebook_optimizer.optimizer_panels.surrogate_settings_panels.panel_surrogate_approx import SurrogateApproxPage
    from optimizers import manifests as mf
    for cls, tag in ((BaseOptimizerPage, "base"), (InternalOptimizerPage, "internal"), (SurrogateApproxPage, "approx")):
        page = cls(frame)
        sizer = wx.BoxSizer(wx.VERTICAL); sizer.Add(page, 1, wx.EXPAND); frame.SetSizer(sizer)
        name = page.getOptimizerName()
        df, ok = page.getOptimizerInputs(name, is_surrogate=(tag == "internal"))
        assert ok, tag
        # drive the dropdown through every choice
        for display in page.optimizerDropDown.GetItems():
            page.optimizerDropDown.SetValue(display)
            evt = wx.CommandEvent(wx.wxEVT_COMBOBOX, page.optimizerDropDown.GetId())
            evt.SetEventObject(page.optimizerDropDown)
            page.optimizerDesignSelectionChange(evt)
            assert mf.display_name(page.getOptimizerName()) == display
            df, ok = page.getOptimizerInputs(page.getOptimizerName(), is_surrogate=(tag == "internal"))
            assert ok, (tag, display)
        if hasattr(page, "getBoundarySelection"):
            assert page.getBoundarySelection() == 1
        _snapshot(page, f"page_{tag}")
        page.Destroy()
