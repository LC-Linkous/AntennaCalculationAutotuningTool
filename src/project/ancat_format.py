##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/project/ancat_format.py'
#
#   The .ancat project file format (build plan Phase 2).
#
#   An .ancat file is a plain zip archive (rename to .zip to browse) with a
#   versioned JSON manifest and one JSON payload file per section:
#
#       manifest.json
#       project/project_config.json       portable ProjectConfiguration fields
#       design/design_params.json         DC.designParams
#       design/design_features.json       DC.designFeatures
#       design/numerical_precision.json   DC.numericalPrecisionParameters
#       design/layers.json                conductor / substrate / superstrate
#       optimizer/optimizer_config.json   optimizer selection + DC.optimizerParameters
#       optimizer/state/checkpoint_latest.json   (optional) export_swarm() dict
#       simulation/settings.json          DC.simulationSettings
#       simulation/reports.json           DC.simulationReports
#       simulation/environment.json       EM software FAMILY only (never paths)
#       scripts/*.json                    last generated script arrays
#
#   Design rules (see docs/ancat_format.md):
#     * Portable state lives in the archive. Machine-local state (simulation
#       software install path, license count/type) is written to
#       config_local.json via project.machine_local and is NEVER in the
#       archive, so a project can be shared between machines.
#     * Path fields in project_config.json are stored RELATIVE to the .ancat
#       file and re-anchored on load, so a project folder can be moved.
#     * DataFrames are serialized as tagged JSON (not CSV) because several
#       DC frames hold list / ndarray cells (bounds, target vectors).
#     * All numpy coercion goes through tagged values + numeric_boundary so
#       numpy 2.x repr changes can't leak into the file.
#     * Saves are atomic (write .tmp, then os.replace).
#     * Legacy pickle projects are read-only importable (see load_legacy_pickle)
#       and should be re-saved to upgrade. Pickle executes code on load: only
#       open legacy projects from trusted sources.
#
#   The existing export_DC/import_DC and export_PC/import_PC dict schemas
#   (dict of single-element lists) are unchanged; this module is the only
#   place that knows how those dicts map to files.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: November 6, 2026
##--------------------------------------------------------------------\

import copy
import datetime as _dt
import hashlib
import io
import json
import logging
import math
import os
import zipfile
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from project.config.antennaCAT_config import ANTENNACAT_VERSION

logger = logging.getLogger(__name__)

FORMAT_VERSION = 1
APP_NAME = "AntennaCAT"
ZIP_MAGIC = b"PK\x03\x04"

RUN_STATUSES = ("not_started", "in_progress", "converged", "max_iter", "aborted")

# ---------------------------------------------------------------------------
# Section layout: DC export key  ->  archive path
# ---------------------------------------------------------------------------
DC_FILE_MAP = {
    "df_designParams": "design/design_params.json",
    "df_designFeatures": "design/design_features.json",
    "df_numericalPrecisionParameters": "design/numerical_precision.json",
    "df_optimizerParameters": "optimizer/optimizer_config.json",
    "df_simulationSettings": "simulation/settings.json",
    "df_simulationReports": "simulation/reports.json",
    "arr_importedScript": "scripts/imported_script.json",
    "arr_designScript": "scripts/design_script.json",
    "arr_simulationScript": "scripts/simulation_script.json",
    "arr_reportsScript": "scripts/reports_script.json",
    "arr_batchScript": "scripts/batch_script.json",
    "arr_lastParamEditScript": "scripts/last_param_edit_script.json",
    "arr_reportExportScript": "scripts/report_export_script.json",
}
LAYERS_FILE = "design/layers.json"
LAYER_KEYS = ("arr_conductorLayers", "arr_substrateLayers", "arr_superstrateLayers")
PROJECT_FILE = "project/project_config.json"
ENVIRONMENT_FILE = "simulation/environment.json"
CHECKPOINT_FILE = "optimizer/state/checkpoint_latest.json"
MANIFEST_FILE = "manifest.json"

# PC export keys that are MACHINE-LOCAL: never written into the archive.
PC_MACHINE_LOCAL_KEYS = (
    "str_simulationSoftwarePath",
    "int_numSimulationLicenses",
    "bool_useSingleLicense",
    "bool_useStudentLicense",
)
# PC export keys holding filesystem paths: stored relative to the .ancat file.
PC_PATH_KEYS = (
    "str_projectDir",
    "str_projectResultsDir",
    "str_fullPath",
    "str_designScriptPath",
    "str_simulationScriptPath",
    "str_parameterEditScriptPath",
    "str_reportExportPath",
    "str_ImportedProjectPath",
    "str_importedDXFPath",
)
# PC export keys that are derived at open time from the .ancat location and
# must win over whatever was stored (so a moved project opens cleanly).
PC_LOCATION_KEYS = ("str_projectDir", "str_projectResultsDir", "str_projectName", "str_fullPath")


class AncatFormatError(Exception):
    """A project file could not be read/written. Message is user-readable."""


@dataclass
class Issue:
    severity: str   # "error" | "warning"
    where: str      # archive member or field
    message: str

    def __str__(self):
        return f"[{self.severity}] {self.where}: {self.message}"


@dataclass
class LoadedProject:
    manifest: dict
    DC_import: dict                 # same schema as DesignConfiguration.export_DC()
    PC_import: dict                 # same schema as ProjectConfiguration.export_PC(), minus machine-local
    checkpoint: dict = None         # export_swarm()-style dict, or None
    issues: list = field(default_factory=list)
    legacy: bool = False            # True when read from a pickle project

    @property
    def ok(self):
        return not any(i.severity == "error" for i in self.issues)


# ===========================================================================
# JSON codec: python / numpy / pandas  <->  JSON-safe tagged structures
# ===========================================================================

def to_jsonable(obj):
    """Recursively convert to something json.dumps can take, preserving
    enough type information to invert with from_jsonable()."""
    # pandas
    if isinstance(obj, pd.DataFrame):
        return {
            "__dataframe__": True,
            "columns": [to_jsonable(c) for c in obj.columns],
            "index": [to_jsonable(i) for i in obj.index],
            "data": {str(c): [to_jsonable(v) for v in obj[c].tolist()] for c in obj.columns},
        }
    if isinstance(obj, pd.Series):
        return {"__series__": True, "name": to_jsonable(obj.name),
                "data": [to_jsonable(v) for v in obj.tolist()]}
    # numpy
    if isinstance(obj, np.ndarray):
        return {"__ndarray__": True, "dtype": str(obj.dtype),
                "data": to_jsonable(obj.tolist())}
    if isinstance(obj, np.generic):
        return to_jsonable(obj.item())
    # python scalars
    if isinstance(obj, bool) or obj is None or isinstance(obj, (int, str)):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj):
            return {"__float__": "nan"}
        if math.isinf(obj):
            return {"__float__": "inf" if obj > 0 else "-inf"}
        return obj
    # containers
    if isinstance(obj, (list,)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, tuple):
        return {"__tuple__": [to_jsonable(v) for v in obj]}
    if isinstance(obj, set):
        return {"__set__": [to_jsonable(v) for v in sorted(obj, key=repr)]}
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (bytes, bytearray)):
        return {"__bytes__": obj.hex()}
    # anything else (live objects, classes, functions) is NOT project state
    raise TypeError(f"Object of type {type(obj).__name__} is not .ancat-serializable: {obj!r}")


def from_jsonable(obj):
    """Inverse of to_jsonable()."""
    if isinstance(obj, list):
        return [from_jsonable(v) for v in obj]
    if not isinstance(obj, dict):
        return obj
    if obj.get("__dataframe__"):
        cols = [from_jsonable(c) for c in obj["columns"]]
        data = {c: [from_jsonable(v) for v in obj["data"][str(c)]] for c in cols}
        # build column-by-column with object dtype first so list/array cells
        # survive, then let pandas infer scalar columns
        df = pd.DataFrame({c: pd.Series(v, dtype=object) for c, v in data.items()}, columns=cols)
        if "index" in obj and len(obj["index"]) == len(df):
            df.index = [from_jsonable(i) for i in obj["index"]]
        for c in df.columns:
            df[c] = _infer_column(df[c])
        return df
    if obj.get("__series__"):
        return pd.Series([from_jsonable(v) for v in obj["data"]], name=from_jsonable(obj.get("name")))
    if obj.get("__ndarray__"):
        data = from_jsonable(obj["data"])
        try:
            return np.array(data, dtype=np.dtype(obj["dtype"]))
        except (TypeError, ValueError):
            return np.array(data)
    if "__float__" in obj:
        return {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}[obj["__float__"]]
    if "__tuple__" in obj:
        return tuple(from_jsonable(v) for v in obj["__tuple__"])
    if "__set__" in obj:
        return set(from_jsonable(v) for v in obj["__set__"])
    if "__bytes__" in obj:
        return bytes.fromhex(obj["__bytes__"])
    return {k: from_jsonable(v) for k, v in obj.items()}


def _infer_column(series):
    """Scalar-only columns get a proper dtype (the GUI does `df[col][0]`
    comparisons); columns with any list/array cell stay object."""
    vals = series.tolist()
    if any(isinstance(v, (list, tuple, dict, np.ndarray, pd.DataFrame, pd.Series)) for v in vals):
        return series
    try:
        return pd.Series(vals, index=series.index).infer_objects()
    except Exception:
        return series


def dumps(obj):
    """Stable JSON text for payload files."""
    return json.dumps(to_jsonable(obj), indent=2, sort_keys=True, ensure_ascii=False)


def loads(text):
    return from_jsonable(json.loads(text))


# ===========================================================================
# Path helpers
# ===========================================================================

def split_project_path(filepath):
    """'/x/y/proj.ancat' -> (results_dir '/x/y/proj', project_dir '/x/y', file 'proj.ancat').
    Same convention as antennaCAT_new/open/save."""
    projDir, catFile = os.path.split(filepath)
    resultsDir = os.path.join(projDir, os.path.splitext(catFile)[0])
    return resultsDir, projDir, catFile


def _to_relative(path, anchor_dir):
    if path is None or not isinstance(path, str) or path == "":
        return path
    try:
        rel = os.path.relpath(path, anchor_dir)
    except ValueError:  # different drive on Windows
        return path
    return rel.replace(os.sep, "/")


def _from_relative(path, anchor_dir):
    if path is None or not isinstance(path, str) or path == "":
        return path
    p = path.replace("/", os.sep)
    if os.path.isabs(p):
        return p
    return os.path.normpath(os.path.join(anchor_dir, p))


def is_zip_project(filepath):
    try:
        with open(filepath, "rb") as f:
            return f.read(4) == ZIP_MAGIC
    except OSError:
        return False


def is_empty_file(filepath):
    try:
        return os.path.getsize(filepath) == 0
    except OSError:
        return False


# ===========================================================================
# Save
# ===========================================================================

def _sha256(data: bytes):
    return hashlib.sha256(data).hexdigest()


def _now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_payload(filepath, DC_export, PC_export, checkpoint=None, run_status="not_started",
                  checkpoint_iteration=None, previous_manifest=None, run_id=None):
    """Return {archive_path: text} for every member including manifest.json.
    Pure function (no I/O) so it is easy to test."""
    DC_export = copy.deepcopy(DC_export)
    PC_export = copy.deepcopy(PC_export)
    anchor_dir = os.path.dirname(os.path.abspath(filepath))

    members = {}

    # --- design / optimizer / simulation / scripts (one file per DC key)
    for key, member in DC_FILE_MAP.items():
        if key not in DC_export:
            continue
        members[member] = dumps({key: DC_export[key][0]})

    members[LAYERS_FILE] = dumps({k: DC_export.get(k, [[]])[0] for k in LAYER_KEYS})

    # --- project config: strip machine-local, relativize paths
    pc = {}
    for key, wrapped in PC_export.items():
        if key in PC_MACHINE_LOCAL_KEYS:
            continue
        val = wrapped[0] if isinstance(wrapped, (list, tuple)) and len(wrapped) == 1 else wrapped
        if key in PC_PATH_KEYS:
            val = _to_relative(val, anchor_dir)
        pc[key] = val
    members[PROJECT_FILE] = dumps(pc)

    # --- environment: software family only
    members[ENVIRONMENT_FILE] = dumps({
        "family": _unwrap(PC_export.get("str_simulationSoftware")),
        "default_em_software": _unwrap(PC_export.get("str_defaultEMSoftware")),
    })

    # --- optimizer checkpoint (optional)
    if checkpoint is not None:
        members[CHECKPOINT_FILE] = dumps(checkpoint)

    # --- manifest
    created = (previous_manifest or {}).get("created") or _now()
    optimizer_name = _unwrap(PC_export.get("obj_optimizer"))
    if run_status not in RUN_STATUSES:
        run_status = "not_started"
    manifest = {
        "format_version": FORMAT_VERSION,
        "app_name": APP_NAME,
        "app_version": str(ANTENNACAT_VERSION),
        "created": created,
        "modified": _now(),
        "project_name": _unwrap(PC_export.get("str_projectName")),
        "results_dir": _to_relative(_unwrap(PC_export.get("str_projectResultsDir")), anchor_dir),
        "simulation_target": {"family": _unwrap(PC_export.get("str_simulationSoftware"))},
        "optimizer": {
            "name": optimizer_name if isinstance(optimizer_name, str) else None,
            "active_checkpoint": CHECKPOINT_FILE if checkpoint is not None else None,
            "checkpoint_iteration": checkpoint_iteration,
            "run_id": run_id,          # output/optimizer/<name>/<run_id>/ holds this run's logs + sim exports
            "run_status": run_status,
            "surrogate_state_present": False,
        },
        "contents": {m: {"sha256": _sha256(t.encode("utf-8"))} for m, t in sorted(members.items())},
    }
    members[MANIFEST_FILE] = json.dumps(manifest, indent=2, sort_keys=True)
    return members


def _unwrap(v):
    if isinstance(v, (list, tuple)) and len(v) == 1:
        return v[0]
    return v


def backup_legacy_file(filepath):
    """Copy a legacy project to <name>.ancat.bak (or .bak.1, .bak.2, ... if
    that exists) before it is overwritten with the zip format. Returns the
    backup path."""
    import shutil
    bak = filepath + ".bak"
    n = 1
    while os.path.exists(bak):
        bak = f"{filepath}.bak.{n}"
        n += 1
    shutil.copy2(filepath, bak)
    return bak


def write_archive(filepath, members):
    """Atomically write {archive_path: text} as a zip to filepath."""
    tmp = filepath + ".tmp"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # manifest first so a human browsing the zip sees it on top
        order = [MANIFEST_FILE] + sorted(m for m in members if m != MANIFEST_FILE)
        for m in order:
            zf.writestr(m, members[m].encode("utf-8"))
    with open(tmp, "wb") as f:
        f.write(buf.getvalue())
    os.replace(tmp, filepath)


def save_project(filepath, DC, PC, *, checkpoint=None, run_status="not_started",
                 checkpoint_iteration=None, run_id=None):
    """Save DC/PC (and optionally an optimizer checkpoint dict) to filepath.
    Preserves the 'created' stamp of an existing .ancat at that path."""
    previous = None
    if os.path.exists(filepath):
        if is_zip_project(filepath):
            try:
                previous = read_manifest(filepath)
            except AncatFormatError:
                previous = None
        elif not is_empty_file(filepath):
            # upgrading a legacy (pickle) project in place: keep the original
            bak = backup_legacy_file(filepath)
            logger.info(f"legacy project backed up to {bak}")
    members = build_payload(filepath, DC.export_DC(), PC.export_PC(), checkpoint=checkpoint,
                            run_status=run_status, checkpoint_iteration=checkpoint_iteration,
                            previous_manifest=previous, run_id=run_id)
    write_archive(filepath, members)
    logger.info(f"project saved: {filepath}")


# ===========================================================================
# Load / validate
# ===========================================================================

def read_manifest(filepath):
    try:
        with zipfile.ZipFile(filepath) as zf:
            return json.loads(zf.read(MANIFEST_FILE).decode("utf-8"))
    except zipfile.BadZipFile:
        raise AncatFormatError(f"{os.path.basename(filepath)} is not a valid .ancat archive (bad zip).")
    except KeyError:
        raise AncatFormatError(f"{os.path.basename(filepath)} has no manifest.json.")
    except json.JSONDecodeError as e:
        raise AncatFormatError(f"manifest.json is not valid JSON: {e}")


def validate_project(filepath):
    """Return a list of Issue for a .ancat file WITHOUT mutating anything.
    Used by the loader and exposable as a 'Check project file' action."""
    issues = []
    if not os.path.exists(filepath):
        return [Issue("error", filepath, "file does not exist")]
    if not is_zip_project(filepath):
        if is_empty_file(filepath):
            return [Issue("error", filepath, "file is empty (created but never saved)")]
        return [Issue("error", filepath, "not a zip-based .ancat file (legacy pickle project?)")]

    try:
        manifest = read_manifest(filepath)
    except AncatFormatError as e:
        return [Issue("error", MANIFEST_FILE, str(e))]

    fv = manifest.get("format_version")
    if not isinstance(fv, int):
        issues.append(Issue("error", "manifest.format_version", f"missing or not an integer: {fv!r}"))
    elif fv > FORMAT_VERSION:
        issues.append(Issue("error", "manifest.format_version",
                            f"file is format v{fv}; this AntennaCAT reads up to v{FORMAT_VERSION}. "
                            "Update AntennaCAT to open it."))

    with zipfile.ZipFile(filepath) as zf:
        names = set(zf.namelist())
        for member, meta in (manifest.get("contents") or {}).items():
            if member not in names:
                issues.append(Issue("error", member, "listed in manifest but missing from archive"))
                continue
            data = zf.read(member)
            if meta.get("sha256") and _sha256(data) != meta["sha256"]:
                issues.append(Issue("error", member, "checksum mismatch (file is corrupted or was edited)"))
                continue
            try:
                json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                issues.append(Issue("error", member, f"not valid JSON: {e}"))
        for required in (PROJECT_FILE, "design/design_params.json"):
            if required not in names:
                issues.append(Issue("error", required, "required section missing"))
        # forward-compat: unknown members are fine, but mention them
        known = set(DC_FILE_MAP.values()) | {LAYERS_FILE, PROJECT_FILE, ENVIRONMENT_FILE,
                                             CHECKPOINT_FILE, MANIFEST_FILE}
        for n in sorted(names - known):
            if not n.endswith("/"):
                issues.append(Issue("warning", n, "unknown section ignored (newer format?)"))
    return issues


def load_project(filepath):
    """Read a zip .ancat into a LoadedProject. Does NOT touch DC/PC: the
    caller applies DC_import/PC_import (see antennaCAT_open.py) so a bad
    file can never half-overwrite a live project."""
    issues = validate_project(filepath)
    if any(i.severity == "error" for i in issues):
        raise AncatFormatError("Project file failed validation:\n" + "\n".join(str(i) for i in issues))

    manifest = read_manifest(filepath)
    resultsDir, projDir, catFile = split_project_path(os.path.abspath(filepath))
    anchor_dir = projDir

    DC_import = {}
    PC_import = {}
    checkpoint = None

    with zipfile.ZipFile(filepath) as zf:
        names = set(zf.namelist())

        def read_json(member):
            try:
                return loads(zf.read(member).decode("utf-8"))
            except Exception as e:  # validated already; defensive
                issues.append(Issue("error", member, f"could not decode: {e}"))
                return None

        # design / optimizer / simulation / scripts
        for key, member in DC_FILE_MAP.items():
            if member in names:
                payload = read_json(member)
                if isinstance(payload, dict) and key in payload:
                    DC_import[key] = [payload[key]]
                else:
                    issues.append(Issue("warning", member, f"expected key {key!r}; using default"))
            else:
                issues.append(Issue("warning", member, "section missing; using default"))
        if LAYERS_FILE in names:
            layers = read_json(LAYERS_FILE) or {}
            for k in LAYER_KEYS:
                DC_import[k] = [layers.get(k, [])]

        # defaults for any DC key still missing: fall back to a fresh DC
        from project.config.design_config import DesignConfiguration
        defaults = DesignConfiguration().export_DC()
        for k, v in defaults.items():
            DC_import.setdefault(k, v)

        # project config
        pc = read_json(PROJECT_FILE) or {}
        for key, val in pc.items():
            if key in PC_PATH_KEYS:
                val = _from_relative(val, anchor_dir)
            PC_import[key] = [val]
        # location keys always come from where the file actually is now ...
        PC_import["str_projectDir"] = [projDir]
        PC_import["str_projectName"] = [catFile]
        PC_import["str_fullPath"] = [os.path.abspath(filepath)]
        # ... except the results dir: if the file was RENAMED (patch.ancat ->
        # patch_v2.ancat) the stored relative results dir ("patch") still holds
        # the data, so prefer it when it exists; otherwise derive from the name.
        stored_results = PC_import.get("str_projectResultsDir", [None])[0]
        if stored_results and os.path.isdir(stored_results) and os.path.abspath(stored_results) != os.path.abspath(resultsDir):
            issues.append(Issue("warning", "project/project_config.json",
                                f"project file appears renamed; using existing results dir {stored_results}"))
            PC_import["str_projectResultsDir"] = [stored_results]
        else:
            PC_import["str_projectResultsDir"] = [resultsDir]

        # environment -> software family (machine-local parts filled by caller)
        if ENVIRONMENT_FILE in names:
            env = read_json(ENVIRONMENT_FILE) or {}
            PC_import.setdefault("str_simulationSoftware", [env.get("family")])
            PC_import.setdefault("str_defaultEMSoftware", [env.get("default_em_software")])

        # checkpoint
        active = (manifest.get("optimizer") or {}).get("active_checkpoint")
        if active and active in names:
            checkpoint = read_json(active)

    return LoadedProject(manifest=manifest, DC_import=DC_import, PC_import=PC_import,
                         checkpoint=checkpoint, issues=issues, legacy=False)


# ===========================================================================
# Legacy pickle import (read-only)
# ===========================================================================

def load_legacy_pickle(filepath):
    """Read a pre-2026 pandas-pickle .ancat and return a LoadedProject with
    the same dict schemas as the zip loader. SECURITY: unpickling executes
    code; only open legacy projects you trust."""
    try:
        PC_import_df = pd.read_pickle(filepath)
    except Exception as e:
        raise AncatFormatError(f"Could not read legacy project file: {e}")

    issues = [Issue("warning", filepath,
                    "legacy pickle project (pre-2026). Save to upgrade it to the new format.")]
    try:
        DC_import = copy.deepcopy(PC_import_df["df_DC"][0])
        PC_import = copy.deepcopy(PC_import_df["df_PC"][0])
    except Exception as e:
        raise AncatFormatError(f"Legacy project is missing df_DC/df_PC: {e}")

    # Never carry machine-local or stale location state out of a legacy file.
    for k in PC_MACHINE_LOCAL_KEYS:
        PC_import.pop(k, None)
    resultsDir, projDir, catFile = split_project_path(os.path.abspath(filepath))
    PC_import["str_projectDir"] = [projDir]
    PC_import["str_projectResultsDir"] = [resultsDir]
    PC_import["str_projectName"] = [catFile]
    PC_import["str_fullPath"] = [os.path.abspath(filepath)]

    manifest = {
        "format_version": 0,
        "app_name": APP_NAME,
        "app_version": "legacy",
        "optimizer": {"name": _unwrap(PC_import.get("obj_optimizer")), "run_status": "not_started",
                      "active_checkpoint": None},
    }
    return LoadedProject(manifest=manifest, DC_import=DC_import, PC_import=PC_import,
                         checkpoint=None, issues=issues, legacy=True)


def load_any(filepath):
    """Sniff the format and dispatch. Empty files (a project that was
    created but never saved) load as a blank project."""
    if not os.path.exists(filepath):
        raise AncatFormatError(f"{filepath} does not exist")
    if is_zip_project(filepath):
        return load_project(filepath)
    if is_empty_file(filepath):
        from project.config.design_config import DesignConfiguration
        from project.config.project_config import ProjectConfiguration
        resultsDir, projDir, catFile = split_project_path(os.path.abspath(filepath))
        PC = ProjectConfiguration()
        PC_import = PC.export_PC()
        for k in PC_MACHINE_LOCAL_KEYS:
            PC_import.pop(k, None)
        PC_import["str_projectDir"] = [projDir]
        PC_import["str_projectResultsDir"] = [resultsDir]
        PC_import["str_projectName"] = [catFile]
        PC_import["str_fullPath"] = [os.path.abspath(filepath)]
        return LoadedProject(manifest={"format_version": FORMAT_VERSION, "optimizer": {}},
                             DC_import=DesignConfiguration().export_DC(), PC_import=PC_import,
                             issues=[Issue("warning", filepath, "empty project file; loaded defaults")])
    return load_legacy_pickle(filepath)
