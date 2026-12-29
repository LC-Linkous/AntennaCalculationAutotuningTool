##--------------------------------------------------------------------\
#   'tests/unit/test_config_roundtrip.py'
#   Phase 0.4 baseline characterization: pin current export/import behavior
#   of the configuration classes BEFORE the Phase 2 (.ancat) format change,
#   so any regression introduced there is attributable.
#
#   These tests intentionally exercise the CURRENT dict-of-single-element-
#   lists convention. When Phase 2 lands, they remain valid (the convention
#   is unchanged; only the container/transport changes).
##--------------------------------------------------------------------\

import numpy as np
import pandas as pd
import pytest

from project.config.design_config import DesignConfiguration
from project.config.project_config import ProjectConfiguration


def _populated_DC():
    DC = DesignConfiguration()
    DC.designParams = pd.DataFrame(
        {"param": ["patch_L", "patch_W", "feed_x"], "value": [28.5, 37.0, 6.5], "unit": ["mm"] * 3}
    )
    DC.designFeatures = pd.DataFrame({"feature": ["num_layers"], "value": [3]})
    DC.numericalPrecisionParameters = pd.DataFrame({"setting": ["decimals"], "value": [4]})
    DC.optimizerParameters = pd.DataFrame({"NO_OF_PARTICLES": [15], "T_MOD": [0.65]})
    DC.simulationSettings = pd.DataFrame({"freq_GHz": [2.4], "passes": [12]})
    DC.simulationReports = pd.DataFrame({"report": ["S11"]})
    DC.importedScript = ["# imported"]
    DC.designScript = ["# design line 1", "# design line 2"]
    DC.simulationScript = []
    DC.reportsScript = []
    DC.batchScript = []
    DC.lastParamEditScript = []
    DC.reportExportScript = []
    DC.conductorLayers = [["copper", 0.035]]
    DC.substrateLayers = [["FR4", 1.6]]
    DC.superstrateLayers = []
    return DC


class TestDesignConfigurationRoundTrip:
    def test_export_import_export_is_stable(self, repo_root_cwd):
        DC1 = _populated_DC()
        export1 = DC1.export_DC()

        DC2 = DesignConfiguration()
        DC2.import_DC(export1)
        export2 = DC2.export_DC()

        assert set(export1.keys()) == set(export2.keys())
        for key in export1:
            v1, v2 = export1[key][0], export2[key][0]
            if isinstance(v1, pd.DataFrame):
                pd.testing.assert_frame_equal(v1, v2)
            elif isinstance(v1, np.ndarray):
                np.testing.assert_array_equal(v1, v2)
            else:
                assert v1 == v2, f"round-trip mismatch for {key!r}"

    def test_export_keys_are_the_documented_schema(self, repo_root_cwd):
        """The .ancat design/ section (Phase 2) maps these keys to files.
        If a key is added/removed/renamed, this test forces the format,
        the migration table, and this fixture to be updated together."""
        expected = {
            "df_designParams", "df_designFeatures", "df_numericalPrecisionParameters",
            "df_optimizerParameters", "df_simulationSettings", "df_simulationReports",
            "arr_importedScript", "arr_designScript", "arr_simulationScript",
            "arr_reportsScript", "arr_batchScript", "arr_lastParamEditScript",
            "arr_reportExportScript", "arr_conductorLayers", "arr_substrateLayers",
            "arr_superstrateLayers",
        }
        assert set(_populated_DC().export_DC().keys()) == expected


class TestProjectConfigurationRoundTrip:
    def test_export_import_stable_for_scalar_fields(self, repo_root_cwd):
        PC1 = ProjectConfiguration()
        PC1.setProjectName("unit_test_project.ancat")
        export1 = PC1.export_PC()

        PC2 = ProjectConfiguration()
        PC2.import_PC(export1)
        export2 = PC2.export_PC()

        assert set(export1.keys()) == set(export2.keys())
        for key in export1:
            v1, v2 = export1[key][0], export2[key][0]
            if isinstance(v1, pd.DataFrame):
                pd.testing.assert_frame_equal(v1, v2)
            elif isinstance(v1, np.ndarray):
                np.testing.assert_array_equal(v1, v2)
            else:
                assert v1 == v2, f"round-trip mismatch for {key!r}"

    @pytest.mark.baseline
    def test_machine_local_fields_currently_in_export(self, repo_root_cwd):
        """Characterization, not aspiration: documents that machine-local
        state (simulation software path, licenses) IS currently exported
        with the project. Phase 2.2 removes these from the portable export;
        when it does, flip this test to assert their ABSENCE."""
        PC = ProjectConfiguration()
        keys = set(PC.export_PC().keys())
        present = {k for k in keys if "software" in k.lower() or "license" in k.lower()}
        assert present, (
            "Expected machine-local fields in the current export. If this "
            "fails, Phase 2.2 may already be done — update this test to "
            "assert absence instead."
        )
