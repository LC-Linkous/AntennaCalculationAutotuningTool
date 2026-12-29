import json
import os

import project.config.antennaCAT_config as c
from helper_func import app_dirs


def test_program_dirs_are_not_cwd_relative():
    assert os.path.isabs(c.PROG_CONFIG_PATH) and os.path.isabs(c.PROG_TEMP_PATH)
    assert os.path.abspath(c.PROG_CONFIG_PATH) != os.path.abspath(os.path.join(os.getcwd(), "config"))


def test_migration_copies_legacy_json_once(tmp_path, monkeypatch):
    legacy_cfg, legacy_tmp = tmp_path / "cwd" / "config", tmp_path / "cwd" / "tmp"
    new_cfg, new_tmp = tmp_path / "user" / "config", tmp_path / "user" / "cache"
    legacy_cfg.mkdir(parents=True); legacy_tmp.mkdir(parents=True)
    (legacy_cfg / "config_local.json").write_text(json.dumps({"simulation_software": {"ANSYS": {"path": "C:/old"}}}))
    (legacy_tmp / "recent_local.json").write_text("[]")
    (legacy_tmp / "junk.log").write_text("x")
    monkeypatch.setattr(c, "LEGACY_PROG_CONFIG_PATH", str(legacy_cfg))
    monkeypatch.setattr(c, "LEGACY_PROG_TEMP_PATH", str(legacy_tmp))
    monkeypatch.setattr(c, "PROG_CONFIG_PATH", str(new_cfg))
    monkeypatch.setattr(c, "PROG_TEMP_PATH", str(new_tmp))

    copied = app_dirs.startup()
    assert sorted(os.path.basename(p) for p in copied) == ["config_local.json", "recent_local.json"]
    assert json.loads((new_cfg / "config_local.json").read_text())["simulation_software"]["ANSYS"]["path"] == "C:/old"
    assert not (new_tmp / "junk.log").exists()
    # second start: nothing copied, nothing overwritten
    (new_cfg / "config_local.json").write_text("{}")
    assert app_dirs.startup() == []
    assert (new_cfg / "config_local.json").read_text() == "{}"
    # legacy folders untouched
    assert (legacy_cfg / "config_local.json").exists()


def test_reset_recreates_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "PROG_CONFIG_PATH", str(tmp_path / "cfg"))
    monkeypatch.setattr(c, "PROG_TEMP_PATH", str(tmp_path / "tmp"))
    app_dirs.ensure_program_dirs()
    (tmp_path / "cfg" / "config_local.json").write_text("{}")
    (tmp_path / "tmp" / "recent_local.json").write_text("[]")
    app_dirs.reset_cache()
    assert (tmp_path / "cfg" / "config_local.json").exists() and not (tmp_path / "tmp" / "recent_local.json").exists()
    app_dirs.reset_all()
    assert os.path.isdir(tmp_path / "cfg") and not (tmp_path / "cfg" / "config_local.json").exists()
