##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/helper_func/app_dirs.py'
#
#   Per-user program directories (config, cache/tmp) -- creation, one-time
#   migration from the pre-2026 CWD-relative ./config and ./tmp, and reset.
#   No wx. Called from main.py at startup and from the Settings page.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import logging
import os
import shutil

import project.config.antennaCAT_config as c

logger = logging.getLogger(__name__)

MIGRATION_MARKER = ".migrated_from_cwd"


def ensure_program_dirs():
    for d in (c.PROG_TEMP_PATH, c.PROG_CONFIG_PATH):
        os.makedirs(d, exist_ok=True)


def migrate_legacy_cwd_dirs():
    """Copy ./config/*.json and ./tmp/*.json forward into the per-user dirs,
    once, never overwriting anything already there. Returns list of copied
    files. The legacy folders are left in place (delete them by hand)."""
    copied = []
    ensure_program_dirs()
    marker = os.path.join(c.PROG_CONFIG_PATH, MIGRATION_MARKER)
    if os.path.exists(marker):
        return copied
    for legacy, new in ((c.LEGACY_PROG_CONFIG_PATH, c.PROG_CONFIG_PATH),
                        (c.LEGACY_PROG_TEMP_PATH, c.PROG_TEMP_PATH)):
        if os.path.abspath(legacy) == os.path.abspath(new) or not os.path.isdir(legacy):
            continue
        for name in os.listdir(legacy):
            if not name.endswith(".json"):
                continue
            src, dst = os.path.join(legacy, name), os.path.join(new, name)
            if os.path.exists(dst):
                continue
            try:
                shutil.copy2(src, dst)
                copied.append(dst)
            except OSError as e:
                logger.warning(f"could not migrate {src}: {e}")
    try:
        with open(marker, "w", encoding="utf-8") as f:
            f.write("\n".join(copied))
    except OSError:
        pass
    if copied:
        logger.info("migrated machine-local files from the old ./config,./tmp: " + ", ".join(copied))
    return copied


def startup():
    """What main.py calls: dirs exist, legacy files migrated."""
    ensure_program_dirs()
    return migrate_legacy_cwd_dirs()


def reset_cache():
    """Settings -> 'Delete project cache': recents and temp only."""
    shutil.rmtree(c.PROG_TEMP_PATH, ignore_errors=True)
    ensure_program_dirs()


def reset_all():
    """Settings -> 'Reset AntennaCAT settings': config + cache."""
    for d in (c.PROG_TEMP_PATH, c.PROG_CONFIG_PATH):
        shutil.rmtree(d, ignore_errors=True)
    ensure_program_dirs()
