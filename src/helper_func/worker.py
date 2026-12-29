##--------------------------------------------------------------------\
#   Antenna Calculation and Autotuning Tool
#   './src/helper_func/worker.py'
#
#   SerialWorker: one daemon thread that runs queued jobs ONE AT A TIME,
#   optionally after a delay. It is the off-UI-thread home for everything
#   that drives an EM simulator: the optimizer loop, batch runs, the
#   simulation page's one-shot run. Serial execution keeps the integrator's
#   state machine single-threaded (just not on the wx main thread), and one
#   shared worker guarantees the SimulatorProcess is never touched from two
#   threads at once.
#
#   UI updates from a job must go through ui_hooks.call_on_ui (wx.CallAfter
#   in the GUI). No wx in here.
#
#   Author: Lauren Linkous (LINKOUSLC@vcu.edu)
#   Last update: December 29, 2026
##--------------------------------------------------------------------\

import heapq
import itertools
import logging
import threading
import time

logger = logging.getLogger(__name__)


class SerialWorker:
    def __init__(self, name="worker"):
        self.name = name
        self._heap = []                       # (due_time, seq, fn, args)
        self._seq = itertools.count()
        self._cv = threading.Condition()
        self._thread = None
        self._stopping = False
        self.on_error = None                  # callable(exc) -> None; default logs
        self.jobs_run = 0

    # -- lifecycle -------------------------------------------------------------
    def start(self):
        with self._cv:
            if self._thread is not None and self._thread.is_alive():
                return self
            self._stopping = False
            self._thread = threading.Thread(target=self._run, name=f"antennacat-{self.name}", daemon=True)
            self._thread.start()
        return self

    def shutdown(self, wait=False, timeout=5.0):
        with self._cv:
            self._stopping = True
            self._heap.clear()
            self._cv.notify_all()
        if wait and self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout)

    def is_alive(self):
        return self._thread is not None and self._thread.is_alive()

    def is_current_thread(self):
        return threading.current_thread() is self._thread

    # -- posting ------------------------------------------------------------------
    def schedule(self, millis, fn, *args):
        """Run fn(*args) after millis ms (same signature as ui_hooks.schedule)."""
        self.start()
        with self._cv:
            heapq.heappush(self._heap, (time.monotonic() + max(0, millis) / 1000.0, next(self._seq), fn, args))
            self._cv.notify()

    def post(self, fn, *args):
        self.schedule(0, fn, *args)

    def pending(self):
        with self._cv:
            return len(self._heap)

    def drain(self, timeout=None):
        """Block until the queue is empty and no job is running (tests)."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            with self._cv:
                idle = not self._heap and not self._busy
            if idle:
                return True
            if deadline is not None and time.monotonic() > deadline:
                return False
            time.sleep(0.005)

    # -- thread body ------------------------------------------------------------
    _busy = False

    def _run(self):
        while True:
            with self._cv:
                while not self._stopping and (not self._heap or self._heap[0][0] > time.monotonic()):
                    if self._heap:
                        self._cv.wait(max(0.0, self._heap[0][0] - time.monotonic()))
                    else:
                        self._cv.wait()
                if self._stopping:
                    return
                _, _, fn, args = heapq.heappop(self._heap)
                self._busy = True
            try:
                fn(*args)
                self.jobs_run += 1
            except Exception as e:   # a failing job must not kill the worker
                logger.exception(f"{self.name}: job {getattr(fn, '__name__', fn)} raised")
                if self.on_error is not None:
                    try:
                        self.on_error(e)
                    except Exception:
                        pass
            finally:
                with self._cv:
                    self._busy = False


_shared = {}
_shared_lock = threading.Lock()


def get_shared_worker(name="simulation"):
    """Process-wide worker by name. 'simulation' is the one everything that
    launches or polls an EM simulator must use."""
    with _shared_lock:
        w = _shared.get(name)
        if w is None:
            w = SerialWorker(name)
            _shared[name] = w
        return w


def run_in_background(fn, *args, worker="simulation", on_done=None):
    """Post fn(*args) to a shared worker; on_done(result) is delivered on the
    UI thread via ui_hooks.call_on_ui."""
    from helper_func import ui_hooks

    def job():
        result = fn(*args)
        if on_done is not None:
            ui_hooks.call_on_ui(on_done, result)
    get_shared_worker(worker).post(job)
