##--------------------------------------------------------------------\
#   'tests/golden/test_template_generation.py'
#   Phase 0.4: golden-file tests for generated simulator scripts.
#
#   A golden file is a stored known-good output compared byte-for-byte.
#   These tests are the safety net for the Phase 1 numpy `to_str` sweep:
#   if a numpy 2.x scalar ever leaks 'np.float64(...)' (or a stray
#   bracket from a 1-element array) into generated script text, the diff
#   fails immediately.
#
#   Regenerate intentionally-changed fixtures with:  pytest --update-golden
##--------------------------------------------------------------------\

import numpy as np
import pytest

from conftest import assert_matches_golden


@pytest.fixture
def design_template(repo_root_cwd):
    # Import inside the fixture: module inserts sys.path entries at import
    # time and resolves templates relative to the repo root CWD.
    from simulation_integrator.ANSYS.templateGen_Design import DesignTemplate
    return DesignTemplate(fullPath="C:/fake/project/dir/unit_test.aedt")


class TestModalPortGolden:
    def test_python_floats(self, design_template, golden_dir, update_golden):
        text = design_template.getModalPortText(
            startX=-1.5, startY=0.0, startZ=0.0,
            stopX=1.5, stopY=0.0, stopZ=1.6,
            units="mm",
        )
        assert text, "template generation returned empty output (template file missing?)"
        assert_matches_golden(text, golden_dir / "ansys_modal_port_pyfloat.txt", update_golden)

    def test_numpy_scalars_match_python_floats(self, design_template, golden_dir, update_golden):
        """The critical numpy-2.x case: numpy scalar inputs must generate
        byte-identical script text to plain Python floats. This is the test
        that pins current behavior before Phase 1 and guards it forever after."""
        text = design_template.getModalPortText(
            startX=np.float64(-1.5), startY=np.float64(0.0), startZ=np.float64(0.0),
            stopX=np.float64(1.5), stopY=np.float64(0.0), stopZ=np.float64(1.6),
            units="mm",
        )
        assert text
        # Same golden file as the python-float test: the whole point is that
        # the numeric source type must be invisible in the generated script.
        assert_matches_golden(text, golden_dir / "ansys_modal_port_pyfloat.txt", update_golden)
        assert "np.float64" not in text  # numpy 2.x repr leak, belt-and-suspenders


class TestCommentsBlockGolden:
    def test_comment_block_shape(self, design_template):
        """addCommentsToFile embeds a timestamp, so a byte-for-byte golden is
        wrong here; assert the structural invariants instead."""
        design_template.clearTemplateScript()
        design_template.addCommentsToFile("unit-test comment")
        out = "".join(design_template.getTemplateScript())
        assert "INSERT_DATE_AND_TIME" not in out
