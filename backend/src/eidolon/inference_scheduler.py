"""Cooperative admission for detached inference on a shared server."""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Any, TypeVar


T = TypeVar("T")
TITLE_MAX_WAIT = 30.0


@dataclass(eq=False)
class _Job:
    memory_user: str | None
    aged: bool = False


class BackgroundScheduler:
    """Run one detached job at a time without interrupting work already running."""

    def __init__(self, *, title_max_wait: float = TITLE_MAX_WAIT) -> None:
        self._foreground = 0
        self._dependencies: Counter[str] = Counter()
        self._waiting: list[_Job] = []
        self._title_max_wait = title_max_wait
        self._active = False
        self._changed = asyncio.Event()
        self._handoffs: set[asyncio.Task[Any]] = set()

    def start_handoff(self, work: Coroutine[Any, Any, T]) -> asyncio.Task[T]:
        """Keep accepted turns alive even if their callers disconnect."""
        task = asyncio.create_task(work)
        self._handoffs.add(task)
        task.add_done_callback(self._handoffs.discard)
        return task

    async def drain_handoffs(self) -> None:
        await asyncio.gather(*tuple(self._handoffs), return_exceptions=True)

    def _notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    @contextmanager
    def foreground(self):
        self._foreground += 1
        try:
            yield
        finally:
            self._foreground -= 1
            self._notify()

    @contextmanager
    def needs_memory(self, user_id: str):
        """Allow a predecessor to save while this user's turn is waiting for it."""
        self._dependencies[user_id] += 1
        self._notify()
        try:
            yield
        finally:
            self._dependencies[user_id] -= 1
            if not self._dependencies[user_id]:
                del self._dependencies[user_id]
            self._notify()

    def _next(self) -> _Job | None:
        if self._active:
            return None
        # A turn that is waiting for a prior write must be able to finish its wait.
        for job in self._waiting:
            if job.memory_user is not None and job.memory_user in self._dependencies:
                return job
        for job in self._waiting:
            if job.aged:
                return job
        if self._foreground or not self._waiting:
            return None
        return next((job for job in self._waiting if job.memory_user is not None), self._waiting[0])

    def _age_title(self, job: _Job) -> None:
        job.aged = True
        self._notify()

    @asynccontextmanager
    async def background(self, *, memory_user: str | None = None):
        job = _Job(memory_user)
        self._waiting.append(job)
        timer = None
        if memory_user is None:
            timer = asyncio.get_running_loop().call_later(self._title_max_wait, self._age_title, job)
        try:
            while self._next() != job:
                await self._changed.wait()
        finally:
            if timer is not None:
                timer.cancel()
            self._waiting.remove(job)
            self._notify()
        self._active = True
        try:
            yield
        finally:
            self._active = False
            self._notify()

    async def run(
        self, work: Callable[[], Awaitable[None]], *, memory_user: str | None = None
    ) -> None:
        async with self.background(memory_user=memory_user):
            await work()
