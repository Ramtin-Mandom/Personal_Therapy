"""One background worker for slow operations (model replies and summaries).

A single thread keeps the model runner from being asked for two things at once and keeps
shutdown simple. Results are posted to a thread-safe queue that the UI thread drains; the UI
only polls while a job is outstanding. Each job has a cancel token; a cancelled job's late
result is dropped and reported as cancelled.
"""
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

from app.ollama_client import CancelToken, Cancelled


class Jobs:
    def __init__(self):
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="model-worker")
        self.results = queue.Queue()
        self._pending = 0
        self._lock = threading.Lock()
        self._closed = False

    @property
    def pending(self):
        with self._lock:
            return self._pending

    def submit(self, fn, on_done, on_error, on_cancel=None):
        """Runs fn(token) in the background. Exactly one callback later runs on the UI thread
        (via drain): on_done(result), on_error(exc) or on_cancel()."""
        token = CancelToken()
        with self._lock:
            if self._closed:
                raise RuntimeError("shutting down")
            self._pending += 1

        def run():
            try:
                result = fn(token)
                if token.cancelled:
                    self.results.put((on_cancel, ()))
                else:
                    self.results.put((on_done, (result,)))
            except Cancelled:
                self.results.put((on_cancel, ()))
            except Exception as e:  # reported to the UI as a bounded error
                if token.cancelled:
                    self.results.put((on_cancel, ()))
                else:
                    self.results.put((on_error, (e,)))

        self._pool.submit(run)
        return token

    def post(self, callback, *args):
        """From a running job: runs callback(*args) on the UI thread at the next drain (used to save a
        provider conversation ID as soon as it is known). Does not count as a job."""
        self.results.put((callback, args, False))

    def drain(self):
        """Runs queued callbacks on the calling (UI) thread. Returns True while jobs remain."""
        while True:
            try:
                item = self.results.get_nowait()
            except queue.Empty:
                break
            cb, args = item[0], item[1]
            if len(item) == 2:
                with self._lock:
                    self._pending -= 1
            if cb is not None:
                cb(*args)
        return self.pending > 0

    def shutdown(self, tokens=()):
        with self._lock:
            self._closed = True
        for t in tokens:
            t.cancel()
        self._pool.shutdown(wait=False, cancel_futures=True)
