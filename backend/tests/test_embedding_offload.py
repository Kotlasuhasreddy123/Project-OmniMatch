"""Model inference must not monopolize the asynchronous request loop."""
import asyncio
import threading
import time
from unittest.mock import AsyncMock

import pytest
from app.trials import qdrant_service as module


def make_service():
    service = object.__new__(module.QdrantService)
    service.collection = 'synthetic-test'
    service.client = type('Client', (), {'search': AsyncMock(return_value=[]),
                                        'count': AsyncMock(return_value=type('Count', (), {'count': 1})())})()
    return service


@pytest.mark.asyncio
async def test_search_keeps_event_loop_responsive_while_model_is_busy(monkeypatch):
    started, release = threading.Event(), threading.Event()
    class Model:
        def encode(self, *_args, **_kwargs):
            started.set()
            release.wait(timeout=3)
            return type('Vector', (), {'tolist': lambda self: [0.0]})()
    monkeypatch.setattr(module, 'get_embedding_model', lambda: Model())
    task = asyncio.create_task(make_service().search(['asthma']))
    try:
        assert await asyncio.wait_for(asyncio.to_thread(started.wait, 2), timeout=2.5)
        assert not task.done()
        # This callback can only execute promptly if inference is off the loop.
        await asyncio.wait_for(asyncio.sleep(.02), timeout=.5)
    finally:
        release.set()
        await asyncio.wait_for(task, timeout=5)


@pytest.mark.asyncio
async def test_shared_embedding_model_is_not_called_concurrently(monkeypatch):
    active = 0
    peak = 0
    guard = threading.Lock()
    class Model:
        def encode(self, *_args, **_kwargs):
            nonlocal active, peak
            with guard:
                active += 1
                peak = max(peak, active)
            try:
                time.sleep(.03)
                return type('Vector', (), {'tolist': lambda self: [0.0]})()
            finally:
                with guard:
                    active -= 1
    monkeypatch.setattr(module, 'get_embedding_model', lambda: Model())
    service = make_service()
    await asyncio.gather(*(service.search(['asthma']) for _ in range(4)))
    assert peak == 1
