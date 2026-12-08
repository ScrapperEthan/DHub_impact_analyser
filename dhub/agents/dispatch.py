"""Bound admission and queue waiting while keeping a single execution worker."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic


TASK_ID = ContextVar("dhub_task_id", default="-")
log = logging.getLogger(__name__)


class QueueRejected(Exception):
    def __init__(self, code: str):
        self.code = code


@dataclass
class Job:
    id: str
    waiting: bool = True
    task: asyncio.Task | None = None

    def cancel_queued(self) -> bool:
        return bool(self.waiting and self.task and not self.task.cancelling() and self.task.cancel())


class SerialTaskQueue:
    def __init__(self, max_pending: int, wait_seconds: float):
        self.capacity = 1 + max_pending
        self.wait_seconds = wait_seconds
        self._accepted = 0
        self._closed = False
        self._jobs: dict[asyncio.Task, Job] = {}
        self._preparing: set[str] = set()
        self._worker = asyncio.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dhub")

    async def submit(self, task_id: str, work, expire, *, prepare=None) -> Job:
        if self._closed or self._accepted >= self.capacity:
            raise QueueRejected("SERVICE_STOPPING" if self._closed else "QUEUE_FULL")
        self._accepted += 1
        try:
            if prepare is not None:
                self._preparing.add(task_id)
                await prepare()
        except BaseException:
            self._accepted -= 1
            raise
        finally:
            self._preparing.discard(task_id)
        job = Job(task_id)
        job.task = asyncio.create_task(self._run(job, task_id, monotonic(), work, expire))
        self._jobs[job.task] = job
        job.task.add_done_callback(self._retire)
        return job

    def _retire(self, task: asyncio.Task) -> None:
        job = self._jobs.pop(task)
        self._accepted -= 1
        if not task.cancelled() and (error := task.exception()):
            log.error("Scheduled work %s failed (%s)", job.id, type(error).__name__)

    def is_active(self, task_id: str) -> bool:
        return task_id in self._preparing or any(job.id == task_id for job in self._jobs.values())

    async def _run(self, job: Job, task_id: str, queued_at: float, work, expire):
        deadline = queued_at + self.wait_seconds
        remaining = deadline - monotonic()
        try:
            async with asyncio.timeout(max(0, remaining)):
                # Lock waiters are FIFO. Expired work never enters the executor queue.
                if remaining <= 0:
                    raise TimeoutError
                await self._worker.acquire()
                if monotonic() >= deadline:
                    self._worker.release()
                    raise TimeoutError
        except TimeoutError:
            job.waiting = False
            return await expire(round((monotonic() - queued_at) * 1000))
        job.waiting = False

        def execute():
            token = TASK_ID.set(task_id)
            try:
                return work(round((monotonic() - queued_at) * 1000))
            finally:
                TASK_ID.reset(token)

        try:
            return await asyncio.get_running_loop().run_in_executor(self._executor, execute)
        finally:
            self._worker.release()

    async def close(self) -> None:
        self._closed = True
        for job in self._jobs.values():
            job.cancel_queued()
        await asyncio.gather(*self._jobs, return_exceptions=True)
        self._executor.shutdown(wait=True)
