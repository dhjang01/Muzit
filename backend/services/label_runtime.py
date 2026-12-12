"""Bounded, session-local analysis on the application's event loop."""
import asyncio
import logging
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from time import monotonic

import requests
from fastapi import HTTPException

log = logging.getLogger("uvicorn.error")
_current = ContextVar("label_run", default=None)
TIMEOUT_MESSAGE = "문장 분석 시간이 초과됐어요. 아래에서 태그를 직접 선택하거나 다시 시도해 주세요."


class Run:
    def __init__(self, budget):
        self.start = monotonic()
        self.deadline = self.start + budget
        self.durations = {}
        self.cacheable = True
        self.active = "queue"

    def execute(self, analyze, text):
        self.active = None
        self.durations["queue"] = (monotonic() - self.start) * 1000
        token = _current.set(self)
        try:
            check_deadline()
            return analyze(text)
        finally:
            _current.reset(token)


def check_deadline():
    run = _current.get()
    if run is not None:
        left = run.deadline - monotonic()
        if left <= 0:
            raise requests.Timeout()
        return min(5, left), min(25, left)
    return 5, 25


def skip_cache():
    run = _current.get()
    if run is not None:
        run.cacheable = False


@contextmanager
def stage(name):
    run = _current.get()
    if run is None:
        yield
        return
    check_deadline()
    start = monotonic()
    run.active = name
    try:
        yield
    finally:
        run.durations[name] = run.durations.get(name, 0) + (monotonic() - start) * 1000
        run.active = None


class LabelRuntime:
    """One instance per API process. Only the event loop touches jobs/cache."""
    def __init__(self, budget=20, ttl=600, capacity=256, workers=4):
        self.budget, self.ttl, self.capacity = budget, ttl, capacity
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="labels")
        self.limit = workers * 4  # bounded queue, waiting counts against the same deadline
        self.jobs = {}
        self.cache = OrderedDict()

    def _completed(self, key, run, future):
        self.jobs.pop(key, None)
        if future.cancelled() or future.exception() is not None:
            return
        now = monotonic()
        if run.cacheable and now < run.deadline:
            self.cache[key] = (now + self.ttl, future.result())
            if len(self.cache) > self.capacity:
                self.cache.popitem(last=False)

    async def analyze(self, session, text, response, analyze):
        start = monotonic()
        key = sha256(f"{session}\0{text}".encode()).digest()
        failure = None
        source, status, run = "miss", "error", None
        try:
            cached = self.cache.get(key)
            if cached and cached[0] > start:
                self.cache.move_to_end(key)
                source, status = "hit", "ok"
                return cached[1]
            self.cache.pop(key, None)
            if key in self.jobs:
                source = "shared"
                run, future = self.jobs[key]
            else:
                if len(self.jobs) >= self.limit:
                    status = "busy"
                    raise HTTPException(503, "분석 요청이 많아요. 잠시 후 다시 시도해 주세요.")
                run = Run(self.budget)
                future = asyncio.get_running_loop().run_in_executor(self.pool, run.execute, analyze, text)
                self.jobs[key] = (run, future)
                future.add_done_callback(lambda done: self._completed(key, run, done))
            # Requests cannot interrupt a running CPU operation. Keep its slot
            # until it finishes and never start another stage past the deadline.
            result = await asyncio.wait_for(asyncio.shield(future), run.deadline - monotonic())
            if monotonic() >= run.deadline:
                raise asyncio.TimeoutError
            status = "ok" if run.cacheable else "partial"
            return result
        except (asyncio.TimeoutError, requests.Timeout):
            status = "timeout"
            failure = HTTPException(504, TIMEOUT_MESSAGE)
            raise failure from None
        except HTTPException as exc:
            failure = exc
            raise
        finally:
            timings = run.durations.copy() if run else {}
            timings["total"] = (monotonic() - start) * 1000
            header = ", ".join(f"{k};dur={v:.1f}" for k, v in timings.items())
            headers = {"Server-Timing": header, "X-Label-Cache": source, "Cache-Control": "no-store"}
            if failure is not None:
                # FastAPI uses a separate response for HTTPException.
                if run and run.active:
                    headers["X-Label-Stage"] = run.active
                failure.headers = {**(failure.headers or {}), **headers}
            else:
                response.headers.update(headers)
            log.info("label_analysis status=%s cache=%s active=%s %s", status, source,
                     run.active if run else None, header)


runtime = LabelRuntime()
