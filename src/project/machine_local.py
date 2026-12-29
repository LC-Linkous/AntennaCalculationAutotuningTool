##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/project/machine_local.py'
#
#   Machine-local settings that must NEVER travel inside a project file
#   (build plan Phase 2.2): EM simulation software install paths, license
#   counts and license type, keyed by software family. Stored in
#   config_local.json (PROG_CONFIG_FILE). Everything here is best-effort:
#   a missing or corrupt file simply yields no stored settings.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\

import json
import logging
import os

import project.config.antennaCAT_config as c

logger = logging.getLogger(__name__)

SOFTWARE_SECTION = "simulation_software"


def _config_path(path=None):
    return path or c.PROG_CONFIG_FILE


def load_local_config(path=None):
    p = _config_path(path)
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_local_config(data, path=None):
    p = _config_path(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp, p)


def get_software_settings(family, path=None):
    """-> dict(path, num_licenses, use_single_license, use_student_license) or None."""
    if not family:
        return None
    return (load_local_config(path).get(SOFTWARE_SECTION) or {}).get(str(family))


def set_software_settings(family, software_path, num_licenses, use_single_license,
                          use_student_license, path=None):
    if not family:
        return
    data = load_local_config(path)
    section = data.setdefault(SOFTWARE_SECTION, {})
    section[str(family)] = {
        "path": software_path,
        "num_licenses": int(num_licenses) if num_licenses is not None else None,
        "use_single_license": bool(use_single_license),
        "use_student_license": bool(use_student_license),
    }
    try:
        save_local_config(data, path)
    except OSError as e:
        logger.warning(f"could not write machine-local config: {e}")


def remember_from_PC(PC, path=None):
    """Store PC's current machine-local EM software settings."""
    set_software_settings(PC.getSimulationSoftware(), PC.getSimulationSoftwarePath(),
                          PC.getNumSimulationLicenses(), PC.getUseSingleLicense(),
                          PC.getUseStudentLicense(), path=path)


def apply_to_PC(PC, path=None):
    """Fill PC's machine-local EM software fields for its software family
    from config_local.json. Returns True if settings were found."""
    s = get_software_settings(PC.getSimulationSoftware(), path=path)
    if not s:
        return False
    PC.setSimulationSoftwarePath(s.get("path"))
    if s.get("num_licenses") is not None:
        PC.setNumSimulationLicenses(s["num_licenses"])
    PC.setUseSingleLicense(bool(s.get("use_single_license", False)))
    PC.setUseStudentLicense(bool(s.get("use_student_license", False)))
    return True
