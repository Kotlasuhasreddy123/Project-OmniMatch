"""Opt-in local rehearsal with real Qdrant, embeddings, RAG and Whisper.

Uses the test-only identity fixture and a temporary SQLite database. It does
not verify live WorkOS email delivery or clinical accuracy. Existing study
collections and inbox records are not modified.
"""
import os
import asyncio
import sys
import time
import uuid
import pytest

pytestmark = pytest.mark.skipif(os.environ.get('OMNIMATCH_LOCAL_STACK_TESTS') != '1',
                               reason='Requires running local Qdrant and cached real models')


@pytest.mark.asyncio
async def test_restored_backup_recovers_owned_work(client, auth_headers, admin_headers, tmp_db_path, tmp_path, monkeypatch):
    """Exercise a restored synthetic backup with an archived visit and a pending job."""
    from pathlib import Path
    from app.backup_synthetic import create_backup, restore_backup
    from app.config import settings
    from app.inbox.jobs import enqueue_job, process_due_jobs
    from app.models import database
    from app.models.schemas import SessionCompleteRequest
    from app.trials import qdrant_service as module

    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    monkeypatch.setattr(module, '_qdrant_service', service)
    try:
        assert await service.seed_demo_trials_if_empty() == 3
        entity = {'term': 'asthma', 'entity_type': 'DISEASE', 'confidence': .9, 'status': 'approved'}
        data = {'session_id': 'backup-archived', 'patient_pseudo': 'DEMO-BACKUP', 'approved_entities': [entity]}
        response = await client.post('/api/v1/sessions/backup-archived/complete', headers=auth_headers, json=data)
        assert response.status_code == 202, response.text
        item = (await client.get('/api/v1/inbox', headers=auth_headers)).json()['items'][0]
        assert (await client.delete(f"/api/v1/inbox/{item['id']}", headers=auth_headers)).status_code == 204
        assert (await client.post(f"/api/v1/inbox/{item['id']}/archive", headers=auth_headers)).status_code == 204
        data['session_id'] = 'backup-pending'
        await enqueue_job(tmp_db_path, SessionCompleteRequest.model_validate(data), 'test_staff')

        archive = tmp_path / 'backup.enc'
        restored = tmp_path / 'restored.db'
        create_backup(Path(tmp_db_path), archive, 'fictional-rehearsal-passphrase')
        restore_backup(archive, restored, 'fictional-rehearsal-passphrase')
        monkeypatch.setattr(settings, 'sqlite_db_path', str(restored))
        monkeypatch.setattr(database, 'DB_PATH', str(restored))
        await process_due_jobs(str(restored))

        current = (await client.get('/api/v1/inbox', headers=auth_headers)).json()['items']
        assert len(current) == 1 and current[0]['session_id'] == 'backup-pending'
        assert any(match['nct_id'] == 'DEMO-ASTHMA-003' for match in current[0]['matches'])
        all_items = (await client.get('/api/v1/inbox?include_archived=true', headers=auth_headers)).json()['items']
        assert len(all_items) == 2
        archived = next(row for row in all_items if row['session_id'] == 'backup-archived')
        assert archived['archived_at'] is not None and archived['status'] == 'reviewed'
        assert (await client.get('/api/v1/inbox?include_archived=true', headers=admin_headers)).json()['total'] == 0
        history = (await client.get('/api/v1/timeline/DEMO-BACKUP', headers=auth_headers)).json()
        assert len(history['visits']) == 2
        print('Restored archived visit and completed pending fictional job with real local search.')
    finally:
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()


@pytest.mark.asyncio
async def test_interrupted_worker_recovers_with_real_search(client, auth_headers, admin_headers, tmp_db_path, monkeypatch):
    """A killed test worker leaves a job that a real local search can recover."""
    import aiosqlite
    from app.config import settings
    from app.inbox.jobs import enqueue_job, process_due_jobs
    from app.models.schemas import SessionCompleteRequest
    from app.trials import qdrant_service as module

    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    monkeypatch.setattr(module, '_qdrant_service', service)
    process = None
    try:
        assert await service.seed_demo_trials_if_empty() == 3
        visit = SessionCompleteRequest.model_validate({'session_id': 'restart-real-search',
            'patient_pseudo': 'DEMO-RESTART', 'approved_entities': [
                {'term': 'asthma', 'entity_type': 'DISEASE', 'confidence': .9, 'status': 'approved'}]})
        await enqueue_job(tmp_db_path, visit, 'test_staff')
        child_code = '''
import asyncio, sys
from unittest.mock import AsyncMock
from app.inbox.jobs import process_job
from app.trials import qdrant_service
async def wait_forever(_terms):
    await asyncio.Event().wait()
qdrant_service.get_qdrant_service = lambda: type("Index", (), {"search": AsyncMock(side_effect=wait_forever)})()
asyncio.run(process_job(sys.argv[1], "restart-real-search"))
'''
        process = await asyncio.create_subprocess_exec(sys.executable, '-c', child_code, tmp_db_path,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        for _ in range(120):
            async with aiosqlite.connect(tmp_db_path) as db:
                row = await (await db.execute("SELECT state FROM matching_jobs WHERE session_id=?", (visit.session_id,))).fetchone()
            if row and row[0] == 'running':
                break
            if process.returncode is not None:
                pytest.fail('Test worker exited before claiming its job')
            await asyncio.sleep(.05)
        else:
            pytest.fail('Test worker did not claim its job')
        process.kill()
        await process.wait()
        process = None
        # Simulate lease expiry without waiting five minutes; this does not test elapsed-time behavior.
        async with aiosqlite.connect(tmp_db_path) as db:
            await db.execute('UPDATE matching_jobs SET lease_until=? WHERE session_id=?', (time.time() - 1, visit.session_id))
            await db.commit()
        await process_due_jobs(tmp_db_path)
        status = (await client.get(f'/api/v1/sessions/{visit.session_id}/matching-status', headers=auth_headers)).json()
        assert status == {'state': 'completed', 'attempts': 2}
        inbox = (await client.get('/api/v1/inbox', headers=auth_headers)).json()
        assert len(inbox['items']) == 1
        assert any(match['nct_id'] == 'DEMO-ASTHMA-003' for match in inbox['items'][0]['matches'])
        assert (await client.get('/api/v1/inbox', headers=admin_headers)).json()['total'] == 0
        async with aiosqlite.connect(tmp_db_path) as db:
            assert (await (await db.execute('SELECT payload_json FROM matching_jobs')).fetchone())[0] is None
        print('Interrupted test worker recovered with real Qdrant and cached embeddings; lease expiry was simulated.')
    finally:
        if process is not None:
            if process.returncode is None:
                process.kill()
            await process.wait()
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()


@pytest.mark.asyncio
async def test_real_demo_index_recovers_partial_seed(monkeypatch):
    import json
    from pathlib import Path
    from app.config import settings
    from app.trials import qdrant_service as module

    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    trials = json.loads((Path(module.__file__).resolve().parents[1] / 'data' / 'demo_trials.json').read_text())
    try:
        await service.ensure_collection()
        with pytest.raises(RuntimeError, match='Study catalog is empty'):
            await service.search(['asthma'])
        first = {**trials[0], 'title': 'Preserved fictional study title'}
        await service.upsert_trial(first)
        assert await service.seed_demo_trials_if_empty() == len(trials) - 1
        assert (await service.client.count(collection_name=name, exact=True)).count == len(trials)
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, first['nct_id']))
        stored = await service.client.retrieve(collection_name=name, ids=[point_id], with_payload=True)
        assert stored[0].payload['title'] == first['title']
        assert await service.seed_demo_trials_if_empty() == 0
        assert isinstance(await service.search(['asthma']), list)
    finally:
        # Only the unique collection created by this test is removed.
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()


@pytest.mark.asyncio
async def test_real_index_visit_and_cited_research(client, auth_headers, monkeypatch):
    from app.config import settings
    from app.trials import qdrant_service as module
    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'advanced_nlp_enabled', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    monkeypatch.setattr(module, '_qdrant_service', service)
    try:
        assert await service.seed_demo_trials_if_empty() == 3
        result = await service.search(['asthma', 'albuterol'])
        assert any(row['nct_id'] == 'DEMO-ASTHMA-003' for row in result)
        base = dict(entity_type='DISEASE', confidence=.9, status='approved')
        entities = [dict(base, term='asthma'), dict(base, term='albuterol', entity_type='MEDICATION'),
                    dict(base, term='diabetes', negated=True), dict(base, term='COPD', context='family')]
        started = time.perf_counter()
        completed = await client.post('/api/v1/sessions/local-stack/complete', headers=auth_headers,
            json=dict(session_id='local-stack', patient_pseudo='DEMO-LOCAL-STACK', approved_entities=entities))
        assert completed.status_code == 202, completed.text
        inbox = (await client.get('/api/v1/inbox', headers=auth_headers)).json()
        elapsed = time.perf_counter() - started
        assert len(inbox['items']) == 1 and elapsed < 60
        item = inbox['items'][0]
        assert item['approved_entities'] == ['asthma', 'albuterol']
        assert any(match['nct_id'] == 'DEMO-ASTHMA-003' for match in item['matches'])
        history = (await client.get('/api/v1/timeline/DEMO-LOCAL-STACK', headers=auth_headers)).json()
        assert len(history['visits']) == 1 and history['total_entities'] == 2
        response = await client.post('/api/v1/understanding/answer', headers=auth_headers, json={
            'question': 'Which condition is excluded in the asthma study?', 'synthetic_only': True,
            'approved_entities': entities})
        assert response.status_code == 200, response.text
        assert any(source['nct_id'] == 'DEMO-ASTHMA-003' and 'COPD' in source['quote']
                   for source in response.json()['sources'])
        print(f'Real index to inbox: {elapsed:.3f}s; cited fictional study returned.')
    finally:
        # Delete only the randomly named collection created by this test.
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()


@pytest.mark.asyncio
async def test_real_whisper_requires_consent_and_accepts_ram_audio(client, auth_headers, silent_wav_bytes):
    url = '/api/v1/audio/transcribe?session_id=local-speech'
    headers = {**auth_headers, 'Content-Type': 'audio/wav'}
    assert (await client.post(url, headers=headers, content=silent_wav_bytes)).status_code == 403
    consent = await client.post('/api/v1/consent', headers=auth_headers,
        json={'session_id': 'local-speech', 'action': 'CONSENT_GRANTED', 'patient_pseudonym': 'DEMO-SPEECH'})
    assert consent.status_code == 200, consent.text
    response = await client.post(url, headers=headers, content=silent_wav_bytes)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['session_id'] == 'local-speech' and isinstance(body['transcription'], str)
    assert isinstance(body['word_confidences'], list)
    print('Real Whisper decoded a one-second in-memory silent WAV. This is a pipeline check, not speech accuracy.')


@pytest.mark.asyncio
async def test_four_simultaneous_fictional_visits_use_real_index(client, auth_headers, monkeypatch):
    """Small local burst, not a production load test or live sign-in check."""
    from app.config import settings
    from app.trials import qdrant_service as module
    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'advanced_nlp_enabled', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    monkeypatch.setattr(module, '_qdrant_service', service)
    try:
        assert await service.seed_demo_trials_if_empty() == 3
        # Warm the embedding model before timing the burst, and identify the
        # timing as warm rather than representing first-use startup latency.
        await service.search(['asthma'])
        durations = []
        async def submit(index):
            session = f'burst-{index}'
            start = time.perf_counter()
            response = await client.post(f'/api/v1/sessions/{session}/complete', headers=auth_headers,
                json={'session_id': session, 'patient_pseudo': f'DEMO-BURST-{index}',
                      'approved_entities': [{'term': 'asthma', 'entity_type': 'DISEASE',
                                             'confidence': .9, 'status': 'approved'}]})
            durations.append(time.perf_counter() - start)
            assert response.status_code == 202, response.text
        started = time.perf_counter()
        await asyncio.wait_for(asyncio.gather(*(submit(i) for i in range(4))), timeout=120)
        inbox = (await client.get('/api/v1/inbox', headers=auth_headers)).json()
        burst_items = [item for item in inbox['items'] if item['session_id'].startswith('burst-')]
        assert len(burst_items) == 4
        assert len({item['session_id'] for item in burst_items}) == 4
        assert all(any(match['nct_id'] == 'DEMO-ASTHMA-003' for match in item['matches']) for item in burst_items)
        print(f'Four-visit warm local burst: total={time.perf_counter()-started:.3f}s; '
              f'max ASGI completion={max(durations):.3f}s; one account, synthetic data.')
    finally:
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()


@pytest.mark.asyncio
async def test_eight_visit_two_account_burst_uses_real_index(client, auth_headers, admin_headers, monkeypatch):
    """Bounded local exercise; not production capacity or a live authentication test."""
    from app.config import settings
    from app.trials import qdrant_service as module
    name = 'omnimatch_rehearsal_' + uuid.uuid4().hex
    monkeypatch.setattr(settings, 'demo_mode', True)
    monkeypatch.setattr(settings, 'qdrant_collection', name)
    monkeypatch.setattr(module, '_qdrant_client', None)
    service = module.QdrantService()
    monkeypatch.setattr(module, '_qdrant_service', service)
    try:
        assert await service.seed_demo_trials_if_empty() == 3
        await service.search(['asthma'])
        durations = []

        async def submit(index):
            headers = auth_headers if index % 2 == 0 else admin_headers
            session = f'two-account-burst-{index}'
            started = time.perf_counter()
            response = await client.post(f'/api/v1/sessions/{session}/complete', headers=headers,
                json={'session_id': session, 'patient_pseudo': 'DEMO-SAME-PATIENT',
                      'approved_entities': [{'term': 'asthma', 'entity_type': 'DISEASE',
                                             'confidence': .9, 'status': 'approved'}]})
            durations.append(time.perf_counter() - started)
            assert response.status_code == 202, response.text

        started = time.perf_counter()
        await asyncio.wait_for(asyncio.gather(*(submit(i) for i in range(8))), timeout=120)
        for headers, expected in [(auth_headers, {0, 2, 4, 6}), (admin_headers, {1, 3, 5, 7})]:
            inbox = (await client.get('/api/v1/inbox', headers=headers)).json()
            visits = [item for item in inbox['items'] if item['session_id'].startswith('two-account-burst-')]
            assert {int(item['session_id'].split('-')[-1]) for item in visits} == expected
            assert all(any(match['nct_id'] == 'DEMO-ASTHMA-003' for match in item['matches']) for item in visits)
            history = (await client.get('/api/v1/timeline/DEMO-SAME-PATIENT', headers=headers)).json()
            assert {int(item['session_id'].split('-')[-1]) for item in history['visits']} == expected
        print(f'Eight-visit warm local burst: total={time.perf_counter()-started:.3f}s; '
              f'max ASGI completion={max(durations):.3f}s; two simulated accounts, synthetic data.')
    finally:
        assert service.collection == name and name.startswith('omnimatch_rehearsal_')
        if await service.client.collection_exists(name):
            await service.client.delete_collection(name)
        await service.client.close()
