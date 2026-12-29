##--------------------------------------------------------------------\
#   'tests/unit/test_ancat_format.py'
#   Phase 2 (.ancat container) tests, per build plan §2.7:
#     round-trip, machine-local exclusion, portability (moved project),
#     corruption cases with specific errors, forward-compat, legacy pickle,
#     optimizer checkpoint, and the Save/Open driver classes end to end.
##--------------------------------------------------------------------\

import json
import os
import shutil
import zipfile

import numpy as np
import pandas as pd
import pytest

from project import ancat_format as af
from project import machine_local
from project.antennaCAT_open import OpenAntennaCATProject
from project.antennaCAT_project import AntennaCATProject
from project.antennaCAT_save import SaveAntennaCATProject
from project.config.design_config import DesignConfiguration
from project.config.project_config import ProjectConfiguration


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------

def _populated_DC():
    DC = DesignConfiguration()
    DC.designParams = pd.DataFrame(
        {"param": ["patch_L", "patch_W", "feed_x"], "value": [28.5, 37.0, 6.5], "unit": ["mm"] * 3}
    )
    DC.designFeatures = pd.DataFrame({"feature": ["num_layers"], "value": [3]})
    # the GUI's real shape: 1-row frame whose cells are lists / arrays / numpy scalars
    DC.optimizerParameters = pd.DataFrame({
        "num_particles": [np.int64(15)],
        "time_modulus": [np.float64(0.65)],
        "lower_bounds": [[-5.0, -5.0]],
        "upper_bounds": [np.array([5.0, 5.0])],
        "target_values": [[0.0]],
        "target_threshold": [["="]],
        "use_surrogate_bool": [False],
        "weights": [[0.7, 1.5, 0.5]],
    })
    DC.simulationSettings.loc[0, "simulation_frequency"] = 2.45e9
    DC.importedScript = ["# imported"]
    DC.designScript = ["oDesign.CreateBox(1.0, 2.0)", "# line 2 with unicode ≤"]
    DC.conductorLayers = [["copper", 0.035]]
    DC.substrateLayers = [["FR4", 1.6]]
    return DC


def _populated_PC(tmp_path, name="proj.ancat"):
    PC = ProjectConfiguration()
    projDir = str(tmp_path)
    PC.setProjectDirectory(projDir)
    PC.setResultsDirectory(os.path.join(projDir, "proj"))
    PC.setProjectName(name)
    PC.setFullPath(os.path.join(projDir, name))
    PC.setSimulationSoftware("ANSYS")
    PC.setSimulationSoftwarePath(r"C:\Program Files\AnsysEM\v232\Win64\ansysedt.exe")
    PC.setNumSimulationLicenses(2)
    PC.setUseSingleLicense(True)
    PC.setOptimizerSelection("PSO_PYTHON")
    PC.userInformationAuthor = "unit test"
    PC.designScriptPath = os.path.join(projDir, "proj", "output", "scripts", "design.py")
    return PC


@pytest.fixture
def local_cfg(tmp_path, monkeypatch):
    """Redirect config_local.json into tmp so tests never touch the real one."""
    p = str(tmp_path / "config" / "config_local.json")
    import project.config.antennaCAT_config as c
    monkeypatch.setattr(c, "PROG_CONFIG_FILE", p)
    return p


def _frames_equal(a, b):
    assert list(a.columns) == list(b.columns)
    assert len(a) == len(b)
    for col in a.columns:
        for va, vb in zip(a[col].tolist(), b[col].tolist()):
            if isinstance(va, (list, np.ndarray)) or isinstance(vb, (list, np.ndarray)):
                np.testing.assert_array_equal(np.asarray(va), np.asarray(vb))
            else:
                assert va == vb, f"{col}: {va!r} != {vb!r}"


# ---------------------------------------------------------------------------
# JSON codec
# ---------------------------------------------------------------------------

class TestCodec:
    def test_numpy_and_pandas_roundtrip(self):
        obj = {
            "arr": np.array([[1.5, 2.5], [3.5, 4.5]]),
            "ints": np.array([1, 2, 3], dtype=np.int32),
            "scalar": np.float64(3.5),
            "bool": np.bool_(True),
            "nan": float("nan"), "inf": -float("inf"),
            "tup": (1, "a"),
            "df": pd.DataFrame({"x": [1, 2], "y": [[1.0, 2.0], [3.0]]}),
        }
        back = af.loads(af.dumps(obj))
        np.testing.assert_array_equal(back["arr"], obj["arr"])
        assert back["ints"].dtype == np.int32
        assert back["scalar"] == 3.5 and type(back["scalar"]) is float
        assert back["bool"] is True
        assert np.isnan(back["nan"]) and back["inf"] == -np.inf
        assert back["tup"] == (1, "a")
        _frames_equal(back["df"], obj["df"])

    def test_no_numpy_repr_leak(self):
        text = af.dumps({"v": np.float64(3.5), "l": [np.float64(1.0), np.int64(2)]})
        assert "np." not in text and "float64" not in text

    def test_live_objects_rejected(self):
        with pytest.raises(TypeError):
            af.dumps({"obj": object()})


# ---------------------------------------------------------------------------
# save / load
# ---------------------------------------------------------------------------

class TestSaveLoad:
    def test_roundtrip_and_layout(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        af.save_project(path, DC, PC)

        assert af.is_zip_project(path)
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
        assert af.MANIFEST_FILE in names
        assert {"design/design_params.json", "optimizer/optimizer_config.json",
                "simulation/settings.json", "project/project_config.json",
                "simulation/environment.json", "design/layers.json"} <= names
        assert af.CHECKPOINT_FILE not in names  # no optimizer ran

        loaded = af.load_project(path)
        assert loaded.ok and not loaded.legacy
        assert loaded.manifest["format_version"] == af.FORMAT_VERSION
        assert loaded.manifest["optimizer"]["name"] == "PSO_PYTHON"
        assert loaded.manifest["optimizer"]["run_status"] == "not_started"

        DC2 = DesignConfiguration()
        assert DC2.import_DC(loaded.DC_import)
        _frames_equal(DC2.designParams, DC.designParams)
        _frames_equal(DC2.optimizerParameters, DC.optimizerParameters)
        _frames_equal(DC2.simulationSettings, DC.simulationSettings)
        assert DC2.designScript == DC.designScript
        assert DC2.conductorLayers == DC.conductorLayers
        assert DC2.substrateLayers == DC.substrateLayers

        # the controllers' extraction convention keeps working on loaded frames
        from helper_func.numeric_boundary import to_scalar, to_int
        assert to_int(DC2.optimizerParameters["num_particles"]) == 15
        assert to_scalar(DC2.optimizerParameters["time_modulus"]) == 0.65
        assert list(DC2.optimizerParameters["lower_bounds"][0]) == [-5.0, -5.0]

    def test_machine_local_not_in_archive(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        af.save_project(path, DC, PC)
        with zipfile.ZipFile(path) as zf:
            blob = b"".join(zf.read(n) for n in zf.namelist()).decode("utf-8")
        assert "ansysedt.exe" not in blob
        assert "AnsysEM" not in blob
        pc = json.loads(zipfile.ZipFile(path).read(af.PROJECT_FILE))
        for k in af.PC_MACHINE_LOCAL_KEYS:
            assert k not in pc
        env = json.loads(zipfile.ZipFile(path).read(af.ENVIRONMENT_FILE))
        assert env["family"] == "ANSYS"

    def test_paths_relative_and_project_movable(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path / "a")
        os.makedirs(tmp_path / "a")
        path = str(tmp_path / "a" / "proj.ancat")
        af.save_project(path, DC, PC)
        pc = json.loads(zipfile.ZipFile(path).read(af.PROJECT_FILE))
        assert pc["str_designScriptPath"] == "proj/output/scripts/design.py"
        assert pc["str_projectResultsDir"] == "proj"

        # move the whole project folder, open from new location
        shutil.move(str(tmp_path / "a"), str(tmp_path / "b"))
        moved = str(tmp_path / "b" / "proj.ancat")
        loaded = af.load_project(moved)
        PC2 = ProjectConfiguration()
        PC2.import_PC(_top_up(PC2, loaded.PC_import))
        assert PC2.getProjectDirectory() == str(tmp_path / "b")
        assert PC2.getResultsDirectory() == str(tmp_path / "b" / "proj")
        assert PC2.getFullPath() == moved
        assert PC2.designScriptPath == str(tmp_path / "b" / "proj" / "output" / "scripts" / "design.py")

    def test_save_is_atomic_and_preserves_created(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        af.save_project(path, DC, PC)
        created = af.read_manifest(path)["created"]
        af.save_project(path, DC, PC)
        assert af.read_manifest(path)["created"] == created
        assert not os.path.exists(path + ".tmp")

    def test_resave_is_byte_stable_modulo_timestamp(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        af.save_project(path, DC, PC)
        loaded = af.load_project(path)
        DC2, PC2 = DesignConfiguration(), ProjectConfiguration()
        DC2.import_DC(loaded.DC_import)
        PC2.import_PC(_top_up(PC2, loaded.PC_import))
        PC2.setSimulationSoftwarePath(PC.getSimulationSoftwarePath())
        m1 = af.build_payload(path, DC.export_DC(), PC.export_PC())
        m2 = af.build_payload(path, DC2.export_DC(), PC2.export_PC())
        for k in m1:
            if k != af.MANIFEST_FILE:
                assert m1[k] == m2[k], f"payload drift in {k}"

    def test_checkpoint_roundtrip(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        state = {"M": [np.array([[1.0, 2.0], [3.0, 4.0]])], "iter": [12], "Gb": [np.array([1.0, 2.0])],
                 "allow_update": [True], "rng_state": [{"bit_generator": "MT19937", "state": {"key": [1, 2, 3]}}]}
        af.save_project(path, DC, PC, checkpoint=state, run_status="in_progress", checkpoint_iteration=12)
        loaded = af.load_project(path)
        assert loaded.manifest["optimizer"]["run_status"] == "in_progress"
        assert loaded.manifest["optimizer"]["checkpoint_iteration"] == 12
        np.testing.assert_array_equal(loaded.checkpoint["M"][0], state["M"][0])
        assert loaded.checkpoint["iter"][0] == 12
        assert loaded.checkpoint["allow_update"][0] is True


def _top_up(PC, PC_import):
    merged = dict(PC_import)
    for k, v in PC.export_PC().items():
        merged.setdefault(k, v)
    return merged


# ---------------------------------------------------------------------------
# corruption / compatibility
# ---------------------------------------------------------------------------

class TestValidation:
    def _good(self, tmp_path):
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        path = str(tmp_path / "proj.ancat")
        af.save_project(path, DC, PC)
        return path

    def test_truncated_zip(self, tmp_path, local_cfg):
        path = self._good(tmp_path)
        data = open(path, "rb").read()
        open(path, "wb").write(data[: len(data) // 2])
        issues = af.validate_project(path)
        assert any(i.severity == "error" for i in issues)
        with pytest.raises(af.AncatFormatError):
            af.load_project(path)

    def test_missing_manifest(self, tmp_path, local_cfg):
        path = self._good(tmp_path)
        _rewrite_zip(path, drop={af.MANIFEST_FILE})
        issues = af.validate_project(path)
        assert any("manifest" in i.message.lower() or i.where == af.MANIFEST_FILE for i in issues)

    def test_checksum_mismatch_names_the_file(self, tmp_path, local_cfg):
        path = self._good(tmp_path)
        _rewrite_zip(path, replace={"design/design_params.json": '{"df_designParams": {"hacked": 1}}'})
        issues = af.validate_project(path)
        bad = [i for i in issues if i.severity == "error"]
        assert bad and bad[0].where == "design/design_params.json"
        assert "checksum" in bad[0].message

    def test_format_too_new(self, tmp_path, local_cfg):
        path = self._good(tmp_path)
        m = af.read_manifest(path)
        m["format_version"] = af.FORMAT_VERSION + 5
        _rewrite_zip(path, replace={af.MANIFEST_FILE: json.dumps(m)})
        with pytest.raises(af.AncatFormatError) as e:
            af.load_project(path)
        assert "Update AntennaCAT" in str(e.value)

    def test_forward_compat_unknown_members_and_keys_ignored(self, tmp_path, local_cfg):
        path = self._good(tmp_path)
        m = af.read_manifest(path)
        m["some_future_key"] = {"x": 1}
        _rewrite_zip(path, replace={af.MANIFEST_FILE: json.dumps(m)},
                     add={"notes.md": "# user notes", "future/thing.json": "{}"})
        loaded = af.load_project(path)
        assert loaded.ok
        assert any("unknown section" in i.message for i in loaded.issues)

    def test_not_a_project(self, tmp_path):
        path = str(tmp_path / "x.ancat")
        open(path, "w").write("hello")
        issues = af.validate_project(path)
        assert issues and issues[0].severity == "error"
        with pytest.raises(af.AncatFormatError):
            af.load_any(path)

    def test_empty_placeholder_loads_defaults(self, tmp_path):
        path = str(tmp_path / "new.ancat")
        open(path, "w").close()
        loaded = af.load_any(path)
        assert loaded.ok
        assert loaded.PC_import["str_projectName"][0] == "new.ancat"


def _rewrite_zip(path, drop=(), replace=None, add=None):
    replace = replace or {}
    add = add or {}
    with zipfile.ZipFile(path) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    for d in drop:
        members.pop(d, None)
    for k, v in replace.items():
        members[k] = v.encode("utf-8")
    for k, v in add.items():
        members[k] = v.encode("utf-8")
    with zipfile.ZipFile(path, "w") as zf:
        for k, v in members.items():
            zf.writestr(k, v)


# ---------------------------------------------------------------------------
# legacy pickle migration
# ---------------------------------------------------------------------------

class TestLegacyPickle:
    def _legacy_file(self, tmp_path):
        """Reproduce the pre-2026 antennaCAT_save.py format exactly."""
        import copy
        DC, PC = _populated_DC(), _populated_PC(tmp_path / "old", name="old.ancat")
        path = str(tmp_path / "old" / "old.ancat")
        os.makedirs(tmp_path / "old")
        PC_export = {"df_DC": [copy.deepcopy(DC.export_DC())],
                     "df_PC": [copy.deepcopy(PC.export_PC())],
                     "df_SO": [{"str_SO": [None], "arr_DT": [None], "arr_PT": [None],
                                "arr_ST": [None], "arr_RT": [None]}]}
        pd.DataFrame(PC_export).to_pickle(path)
        return path, DC, PC

    def test_sniff_and_convert(self, tmp_path, local_cfg):
        path, DC, PC = self._legacy_file(tmp_path)
        assert not af.is_zip_project(path)
        loaded = af.load_any(path)
        assert loaded.legacy and loaded.ok
        assert "str_simulationSoftwarePath" not in loaded.PC_import
        DC2 = DesignConfiguration()
        DC2.import_DC(loaded.DC_import)
        _frames_equal(DC2.designParams, DC.designParams)

        # re-save upgrades to the zip format in place, keeping a .bak of the pickle
        PC2 = ProjectConfiguration()
        PC2.import_PC(_top_up(PC2, loaded.PC_import))
        original = open(path, "rb").read()
        af.save_project(path, DC2, PC2)
        assert af.is_zip_project(path)
        assert af.load_project(path).ok
        assert open(path + ".bak", "rb").read() == original
        af.save_project(path, DC2, PC2)          # zip over zip: no new backup
        assert not os.path.exists(path + ".bak.1")


# ---------------------------------------------------------------------------
# driver classes (what the GUI calls)
# ---------------------------------------------------------------------------

class _FakeSO:
    def __init__(self):
        self.setup_calls = 0
    def openFileSetupSI(self):
        self.setup_calls += 1


class TestDriverClasses:
    def test_save_as_then_open_on_another_machine(self, tmp_path, local_cfg):
        DC, PC = _populated_DC(), ProjectConfiguration()
        PC.setSimulationSoftware("ANSYS")
        PC.setSimulationSoftwarePath("C:/ansys/ansysedt.exe")
        PC.setNumSimulationLicenses(3)
        PC.setOptimizerSelection("PSO_PYTHON")
        path = str(tmp_path / "work" / "demo.ancat")
        os.makedirs(tmp_path / "work")

        SaveAntennaCATProject(DC, PC, _FakeSO()).saveProjectFileAs(path)
        assert os.path.isdir(tmp_path / "work" / "demo" / "output" / "scripts")
        assert PC.getProjectName() == "demo.ancat"
        # machine-local settings went to config_local.json
        assert machine_local.get_software_settings("ANSYS")["path"] == "C:/ansys/ansysedt.exe"
        assert machine_local.get_software_settings("ANSYS")["num_licenses"] == 3

        # "another machine": fresh objects, no local config
        os.remove(local_cfg)
        DC2, PC2, SO2 = DesignConfiguration(), ProjectConfiguration(), _FakeSO()
        opener = OpenAntennaCATProject(DC2, PC2, SO2)
        assert opener.openProjectFile(path)
        assert PC2.getSimulationSoftware() == "ANSYS"
        assert PC2.getSimulationSoftwarePath() is None  # must be set locally
        assert PC2.getOptimizerSelection() == "PSO_PYTHON"
        assert SO2.setup_calls == 1
        _frames_equal(DC2.optimizerParameters, DC.optimizerParameters)

        # same machine: local config present -> path restored
        machine_local.set_software_settings("ANSYS", "/opt/ansys/ansysedt", 1, False, False)
        PC3 = ProjectConfiguration()
        assert OpenAntennaCATProject(DesignConfiguration(), PC3, _FakeSO()).openProjectFile(path)
        assert PC3.getSimulationSoftwarePath() == "/opt/ansys/ansysedt"

    def test_open_failure_leaves_live_project_untouched(self, tmp_path, local_cfg):
        path = str(tmp_path / "bad.ancat")
        open(path, "w").write("definitely not a project")
        DC, PC = _populated_DC(), _populated_PC(tmp_path)
        before = af.dumps(DC.export_DC())
        opener = OpenAntennaCATProject(DC, PC, _FakeSO())
        assert opener.openProjectFile(path) is False
        assert opener.lastError
        assert af.dumps(DC.export_DC()) == before
        assert PC.getProjectName() == "proj.ancat"

    def test_project_driver_new_save_open(self, tmp_path, local_cfg):
        DC, PC, SO = _populated_DC(), ProjectConfiguration(), _FakeSO()
        path = str(tmp_path / "n" / "newproj.ancat")
        os.makedirs(tmp_path / "n")
        acp = AntennaCATProject(DC, PC, SO)
        acp.createNewProject(path)
        assert af.is_zip_project(path)   # not a 0-byte placeholder any more
        PC.setOptimizerSelection("CAT_SWARM")
        acp.saveProject()
        acp2 = AntennaCATProject(DesignConfiguration(), ProjectConfiguration(), _FakeSO())
        assert acp2.openExistingProject(path)
        assert acp2.PC.getOptimizerSelection() == "CAT_SWARM"
        assert acp2.getRunStatus() == "not_started"
        assert acp2.getOptimizerCheckpoint() is None
        assert AntennaCATProject.validateProjectFile(path) == []

    def test_save_includes_running_optimizer_checkpoint(self, tmp_path, local_cfg):
        class _Ctl:
            def get_export_configuration(self):
                return {"M": [np.zeros((3, 2))], "iter": [7]}
            def checkOptimizerComplete(self):
                return False
        class _Integrator:
            iteration = 7
            OO = _Ctl()
        DC, PC = _populated_DC(), ProjectConfiguration()
        path = str(tmp_path / "r" / "run.ancat")
        os.makedirs(tmp_path / "r")
        SaveAntennaCATProject(DC, PC, _FakeSO(), OO=_Integrator()).saveProjectFileAs(path)
        loaded = af.load_project(path)
        assert loaded.manifest["optimizer"]["run_status"] == "in_progress"
        assert loaded.manifest["optimizer"]["checkpoint_iteration"] == 7
        assert loaded.checkpoint["iter"][0] == 7
