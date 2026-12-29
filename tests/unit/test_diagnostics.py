import logging
import threading

import pytest

from helper_func import diagnostics


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(diagnostics, "_state", {"configured": False, "log_file": None})
    monkeypatch.setattr(diagnostics, "get_log_dir", lambda: str(tmp_path))
    monkeypatch.setattr(diagnostics, "on_uncaught", None)
    root = logging.getLogger()
    before = list(root.handlers)
    yield tmp_path
    for h in root.handlers[:]:
        if h not in before:
            root.removeHandler(h)


def test_setup_logging_is_idempotent_and_writes(isolated):
    f1 = diagnostics.setup_logging()
    f2 = diagnostics.setup_logging()
    assert f1 == f2 and f1.startswith(str(isolated))
    logging.getLogger("t").warning("marker-123")
    for h in logging.getLogger().handlers:
        h.flush()
    assert "marker-123" in open(f1, encoding="utf-8").read()


def test_excepthook_logs_and_calls_hook(isolated, monkeypatch):
    diagnostics.setup_logging()
    seen = []
    diagnostics.on_uncaught = lambda t, v, tb, log: seen.append((t, str(v), log))
    saved_sys, saved_thr = __import__("sys").excepthook, threading.excepthook
    try:
        diagnostics.install_excepthook()
        # worker-thread path (threading.excepthook)
        def boom():
            raise RuntimeError("thread boom")
        t = threading.Thread(target=boom)
        t.start(); t.join()
    finally:
        __import__("sys").excepthook, threading.excepthook = saved_sys, saved_thr
    assert seen and seen[0][0] is RuntimeError and "thread boom" in seen[0][1]
    for h in logging.getLogger().handlers:
        h.flush()
    assert "thread boom" in open(diagnostics.get_log_file(), encoding="utf-8").read()
