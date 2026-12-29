import threading
import time

from helper_func import ui_hooks
from helper_func.worker import SerialWorker, get_shared_worker, run_in_background


def test_jobs_run_serially_in_order_off_the_caller_thread():
    w = SerialWorker("t")
    seen, threads = [], set()
    def job(i):
        threads.add(threading.current_thread().name)
        seen.append(i)
        time.sleep(0.01)
    for i in range(5):
        w.post(job, i)
    assert w.drain(5)
    assert seen == [0, 1, 2, 3, 4]
    assert threads == {"antennacat-t"} and "antennacat-t" != threading.current_thread().name
    w.shutdown(wait=True)


def test_delayed_jobs_respect_order_by_due_time():
    w = SerialWorker("t2")
    seen = []
    w.schedule(60, seen.append, "late")
    w.schedule(0, seen.append, "now")
    w.schedule(20, seen.append, "soon")
    assert w.drain(5)
    assert seen == ["now", "soon", "late"]
    w.shutdown(wait=True)


def test_failing_job_does_not_kill_worker_and_reports():
    w = SerialWorker("t3")
    errors = []
    w.on_error = errors.append
    w.post(lambda: 1 / 0)
    w.post(lambda: None)
    assert w.drain(5)
    assert w.is_alive() and w.jobs_run == 1 and isinstance(errors[0], ZeroDivisionError)
    w.shutdown(wait=True)


def test_shared_worker_is_singleton_per_name():
    assert get_shared_worker("x-test") is get_shared_worker("x-test")
    assert get_shared_worker("x-test") is not get_shared_worker("y-test")


def test_run_in_background_delivers_result_through_call_on_ui():
    delivered, ui_calls = [], []
    ui_hooks.install(call_on_ui=lambda fn, *a, **k: (ui_calls.append(fn), fn(*a, **k))[1])
    try:
        run_in_background(lambda a, b: a + b, 2, 3, worker="bg-test", on_done=delivered.append)
        assert get_shared_worker("bg-test").drain(5)
    finally:
        ui_hooks.reset()
    assert delivered == [5] and ui_calls
