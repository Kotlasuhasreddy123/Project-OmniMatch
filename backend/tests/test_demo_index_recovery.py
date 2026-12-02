"""Index recovery uses synthetic fixture IDs and mocked storage only."""
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.trials import qdrant_service


@pytest.mark.asyncio
async def test_interrupted_demo_index_is_completed_without_replacing_existing_points(monkeypatch):
    monkeypatch.setattr(qdrant_service.settings, 'demo_mode', True)
    trials = json.loads((Path(qdrant_service.__file__).resolve().parents[1] / 'data' / 'demo_trials.json').read_text())
    first_id = str(uuid.uuid5(uuid.NAMESPACE_URL, trials[0]['nct_id']))
    service = qdrant_service.QdrantService.__new__(qdrant_service.QdrantService)
    service.collection = 'fictional-test'
    service.client = SimpleNamespace(count=AsyncMock(return_value=SimpleNamespace(count=1)),
        retrieve=AsyncMock(return_value=[SimpleNamespace(id=first_id)]))
    service.ensure_collection = AsyncMock()
    service.upsert_trial = AsyncMock()
    assert await service.seed_demo_trials_if_empty() == len(trials) - 1
    assert [call.args[0]['nct_id'] for call in service.upsert_trial.await_args_list] == [t['nct_id'] for t in trials[1:]]


@pytest.mark.asyncio
async def test_unrelated_nonempty_index_is_not_modified(monkeypatch):
    monkeypatch.setattr(qdrant_service.settings, 'demo_mode', True)
    service = qdrant_service.QdrantService.__new__(qdrant_service.QdrantService)
    service.collection = 'fictional-test'
    service.client = SimpleNamespace(count=AsyncMock(return_value=SimpleNamespace(count=5)),
                                     retrieve=AsyncMock(return_value=[]))
    service.ensure_collection = AsyncMock()
    service.upsert_trial = AsyncMock()
    assert await service.seed_demo_trials_if_empty() == 0
    service.upsert_trial.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_catalog_keeps_approved_visit_pending(client, tmp_db_path, monkeypatch):
    import aiosqlite
    from app.inbox.jobs import enqueue_job, process_job
    from app.models.schemas import SessionCompleteRequest

    service = qdrant_service.QdrantService.__new__(qdrant_service.QdrantService)
    service.collection = 'fictional-test'
    service.client = SimpleNamespace(count=AsyncMock(return_value=SimpleNamespace(count=0)), search=AsyncMock())
    encode = AsyncMock()
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: service)
    monkeypatch.setattr(qdrant_service, '_encode_text', encode)
    visit = SessionCompleteRequest.model_validate({'session_id': 'empty-index-visit', 'approved_entities': [
        {'term': 'asthma', 'entity_type': 'DISEASE', 'confidence': .9, 'status': 'approved'}]})
    await enqueue_job(tmp_db_path, visit, 'test_staff')
    assert not await process_job(tmp_db_path, visit.session_id)
    async with aiosqlite.connect(tmp_db_path) as db:
        state, payload = await (await db.execute('SELECT state, payload_json FROM matching_jobs')).fetchone()
        assert state == 'queued' and payload is not None
        assert (await (await db.execute('SELECT COUNT(*) FROM inbox_items')).fetchone())[0] == 0
    encode.assert_not_called()
    service.client.search.assert_not_awaited()
