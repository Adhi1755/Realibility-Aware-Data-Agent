"""How a multiverse job gets started.

`RunDispatcher` is the seam for a future task queue: a Celery/RQ/Arq implementation only needs to
enqueue `analysis_id` and have a worker call `MultiverseRunner.run(analysis_id)`. All job state
(run status, cancellation) lives in PostgreSQL, so nothing else changes.
"""

import asyncio
import uuid
from typing import Protocol

from app.core.exceptions import ConflictError
from app.core.logging import get_logger
from app.services.multiverse_runner import MultiverseRunner

logger = get_logger(__name__)


class RunDispatcher(Protocol):
    async def submit(self, analysis_id: uuid.UUID, *, wait: bool = False) -> None: ...

    async def shutdown(self) -> None: ...


class InProcessDispatcher:
    """Runs jobs as asyncio tasks inside the API process (no broker required)."""

    def __init__(self, runner: MultiverseRunner) -> None:
        self.runner = runner
        self._tasks: dict[uuid.UUID, asyncio.Task] = {}

    async def submit(self, analysis_id: uuid.UUID, *, wait: bool = False) -> None:
        active = self._tasks.get(analysis_id)
        if active is not None and not active.done():
            raise ConflictError("A multiverse job is already running for this analysis.")
        task = asyncio.create_task(self.runner.run(analysis_id), name=f"multiverse-{analysis_id}")
        self._tasks[analysis_id] = task
        task.add_done_callback(lambda t, aid=analysis_id: self._tasks.pop(aid, None) if self._tasks.get(aid) is t else None)
        if wait:
            await asyncio.shield(task)

    async def shutdown(self) -> None:
        tasks = [t for t in self._tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.runner.spec_runner.shutdown()
