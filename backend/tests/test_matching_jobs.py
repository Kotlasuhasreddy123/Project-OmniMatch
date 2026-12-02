"""Recovery checks with disposable databases and synthetic records."""
import asyncio
import json
import sys
import time
from unittest.mock import AsyncMock

import aiosqlite
import pytest
from app.inbox.jobs import enqueue_job, process_due_jobs, process_job, MAX_ATTEMPTS
from app.models.schemas import SessionCompleteRequest
from app.trials import qdrant_service
from fastapi import HTTPException


def visit():
    return SessionCompleteRequest.model_validate({'session_id': 'job-visit', 'patient_pseudo': 'DEMO-JOB',
        'approved_entities': [
            {'term': 'asthma', 'entity_type': 'DISEASE', 'confidence': .9, 'status': 'approved'},
            {'term': 'diabetes', 'entity_type': 'DISEASE', 'confidence': .9, 'status': 'rejected'}]})


@pytest.mark.asyncio
async def test_historical_session_collision_never_completes_for_other_owner(tmp_db_path, client, monkeypatch):
    from app.inbox.router import _run_matching_and_store
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("""INSERT INTO inbox_items
            (id, session_id, created_at, status, matches_json, approved_entities, owner_id)
            VALUES ('old-item', 'job-visit', '2026-01-01', 'unread', '[]', '[]', 'other-owner')""")
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert error.value.status_code == 404
    assert not await _run_matching_and_store('job-visit', visit().approved_entities, [], tmp_db_path,
                                             'DEMO-JOB', 'test_staff')
    async with aiosqlite.connect(tmp_db_path) as db:
        assert (await (await db.execute('SELECT COUNT(*) FROM matching_jobs')).fetchone())[0] == 0
        assert (await (await db.execute('SELECT owner_id FROM inbox_items')).fetchone())[0] == 'other-owner'


@pytest.mark.asyncio
async def test_late_collision_preserves_queued_findings(tmp_db_path, client, monkeypatch):
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("""INSERT INTO inbox_items
            (id, session_id, created_at, status, matches_json, approved_entities, owner_id)
            VALUES ('old-item', 'job-visit', '2026-01-01', 'unread', '[]', '[]', 'other-owner')""")
        await db.commit()
    assert not await process_job(tmp_db_path, 'job-visit')
    async with aiosqlite.connect(tmp_db_path) as db:
        state, payload = await (await db.execute('SELECT state, payload_json FROM matching_jobs')).fetchone()
        assert state == 'queued'
        assert json.loads(payload)['approved_entities'][0]['term'] == 'asthma'


@pytest.mark.asyncio
async def test_expired_lease_recovers_once_and_deletes_payload(client, auth_headers, admin_headers, tmp_db_path, monkeypatch):
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    async with aiosqlite.connect(tmp_db_path) as db:
        cursor = await db.execute('SELECT payload_json FROM matching_jobs')
        payload = json.loads((await cursor.fetchone())[0])
        assert [e['term'] for e in payload['approved_entities']] == ['asthma']
        await db.execute("UPDATE matching_jobs SET state='running', lease_token='dead-worker', lease_until=?", (time.time()-1,))
        await db.commit()
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=admin_headers)).status_code == 404
    await asyncio.gather(process_due_jobs(tmp_db_path), process_due_jobs(tmp_db_path))
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1
    status = (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()
    assert status == {'state': 'completed', 'attempts': 1}
    async with aiosqlite.connect(tmp_db_path) as db:
        cursor = await db.execute('SELECT payload_json FROM matching_jobs')
        assert (await cursor.fetchone())[0] is None


@pytest.mark.asyncio
async def test_failure_is_retried_and_immutable_payload_is_preserved(client, auth_headers, tmp_db_path, monkeypatch):
    search = AsyncMock(side_effect=[RuntimeError('private message'), []])
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': search})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert not await process_job(tmp_db_path, 'job-visit')
    status = (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()
    assert status == {'state': 'queued', 'attempts': 1}
    changed = visit().model_copy(update={'approved_entities': []})
    await enqueue_job(tmp_db_path, changed, 'test_staff')
    assert await process_job(tmp_db_path, 'job-visit')
    assert search.call_args.args == (['asthma'],)
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1


@pytest.mark.asyncio
async def test_retry_limit_requires_explicit_retry(client, auth_headers, tmp_db_path, monkeypatch):
    search = AsyncMock(side_effect=RuntimeError('unavailable'))
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': search})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    for _ in range(MAX_ATTEMPTS):
        async with aiosqlite.connect(tmp_db_path) as db:
            await db.execute('UPDATE matching_jobs SET next_attempt=0')
            await db.commit()
        await process_job(tmp_db_path, 'job-visit')
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'failed'
    await process_due_jobs(tmp_db_path)
    assert search.await_count == MAX_ATTEMPTS
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json() == {'state': 'queued', 'attempts': 0}


@pytest.mark.asyncio
async def test_job_listing_and_manual_retry_are_account_scoped(client, auth_headers, admin_headers, tmp_db_path, monkeypatch):
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert (await client.get('/api/v1/matching-jobs')).status_code == 401
    assert (await client.post('/api/v1/sessions/job-visit/matching-retry')).status_code == 401
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("UPDATE matching_jobs SET state='failed', attempts=?", (MAX_ATTEMPTS,))
        await db.commit()
    assert (await client.get('/api/v1/matching-jobs', headers=admin_headers)).json()['jobs'] == []
    assert (await client.post('/api/v1/sessions/job-visit/matching-retry', headers=admin_headers)).status_code == 404
    job = (await client.get('/api/v1/matching-jobs', headers=auth_headers)).json()['jobs'][0]
    assert job['state'] == 'failed' and 'payload_json' not in job
    assert (await client.post('/api/v1/sessions/job-visit/matching-retry', headers=auth_headers)).status_code == 202
    assert (await client.get('/api/v1/matching-jobs', headers=auth_headers)).json()['jobs'] == []
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1


@pytest.mark.asyncio
async def test_cancelled_worker_can_be_recovered_after_lease_expires(client, auth_headers, tmp_db_path, monkeypatch):
    started = asyncio.Event()
    async def interrupted(_terms):
        started.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(side_effect=interrupted)})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    task = asyncio.create_task(process_job(tmp_db_path, 'job-visit'))
    await asyncio.wait_for(started.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'running'
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute('UPDATE matching_jobs SET lease_until=?', (time.time()-1,))
        await db.commit()
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await process_due_jobs(tmp_db_path)
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json() == {'state': 'completed', 'attempts': 2}


@pytest.mark.asyncio
async def test_process_exit_leaves_job_recoverable(client, auth_headers, tmp_db_path, monkeypatch):
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    child_code = '''
import asyncio, sys
from app.inbox.jobs import process_job
from app.trials import qdrant_service
from unittest.mock import AsyncMock
async def wait_forever(_terms):
    await asyncio.Event().wait()
qdrant_service.get_qdrant_service = lambda: type("Index", (), {"search": AsyncMock(side_effect=wait_forever)})()
asyncio.run(process_job(sys.argv[1], "job-visit"))
'''
    proc = await asyncio.create_subprocess_exec(sys.executable, '-c', child_code, tmp_db_path,
                                                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        for _ in range(100):
            async with aiosqlite.connect(tmp_db_path) as db:
                cursor = await db.execute("SELECT state FROM matching_jobs WHERE session_id='job-visit'")
                state = (await cursor.fetchone())[0]
            if state == 'running':
                break
            if proc.returncode is not None:
                pytest.fail('Worker exited before claiming the job')
            await asyncio.sleep(.05)
        else:
            pytest.fail('Worker did not claim the job')
    finally:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute('UPDATE matching_jobs SET lease_until=?', (time.time()-1,))
        await db.commit()
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await process_due_jobs(tmp_db_path)
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'completed'


@pytest.mark.asyncio
async def test_stalled_search_times_out_and_is_queued_for_retry(client, auth_headers, tmp_db_path, monkeypatch):
    from app.inbox import jobs
    async def stall(_terms):
        await asyncio.Event().wait()
    monkeypatch.setattr(jobs, 'JOB_TIMEOUT_SECONDS', .05)
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(side_effect=stall)})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert not await process_job(tmp_db_path, 'job-visit')
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json() == {'state':'queued', 'attempts':1}


@pytest.mark.asyncio
async def test_repeated_worker_interruptions_eventually_allow_manual_retry(client, auth_headers, tmp_db_path, monkeypatch):
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("UPDATE matching_jobs SET state='running', attempts=?, lease_until=?",
                         (MAX_ATTEMPTS, time.time() + 60))
        await db.commit()
    assert not await process_job(tmp_db_path, 'job-visit')
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'running'
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute('UPDATE matching_jobs SET lease_until=?', (time.time() - 1,))
        await db.commit()
    await process_due_jobs(tmp_db_path)
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json() == {'state': 'failed', 'attempts': MAX_ATTEMPTS}
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    assert (await client.post('/api/v1/sessions/job-visit/matching-retry', headers=auth_headers)).status_code == 202
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1


@pytest.mark.asyncio
async def test_saved_result_is_reconciled_after_final_worker_interruption(client, auth_headers, tmp_db_path, monkeypatch):
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert await process_job(tmp_db_path, 'job-visit')
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("UPDATE matching_jobs SET state='running', payload_json=?, attempts=?, lease_until=?",
                         (visit().model_dump_json(), MAX_ATTEMPTS, time.time() - 1))
        await db.commit()
    await process_due_jobs(tmp_db_path)
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json() == {'state': 'completed', 'attempts': MAX_ATTEMPTS}
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1
    async with aiosqlite.connect(tmp_db_path) as db:
        cursor = await db.execute('SELECT payload_json FROM matching_jobs WHERE session_id=?', ('job-visit',))
        assert (await cursor.fetchone())[0] is None


@pytest.mark.asyncio
async def test_reconciliation_never_accepts_another_accounts_result(client, auth_headers, tmp_db_path, monkeypatch):
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert await process_job(tmp_db_path, 'job-visit')
    async with aiosqlite.connect(tmp_db_path) as db:
        await db.execute("UPDATE inbox_items SET owner_id='other-account' WHERE session_id='job-visit'")
        await db.execute("UPDATE matching_jobs SET state='running', payload_json=?, attempts=?, lease_until=?",
                         (visit().model_dump_json(), MAX_ATTEMPTS, time.time() - 1))
        await db.commit()
    await process_due_jobs(tmp_db_path)
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'failed'
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 0


@pytest.mark.asyncio
async def test_saved_result_wins_over_late_processing_failure(client, auth_headers, tmp_db_path, monkeypatch):
    from app.inbox import router
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(return_value=[])})())
    original = router._run_matching_and_store
    async def save_then_fail(*args):
        assert await original(*args)
        raise RuntimeError('failure after inbox commit')
    monkeypatch.setattr(router, '_run_matching_and_store', save_then_fail)
    await enqueue_job(tmp_db_path, visit(), 'test_staff')
    assert await process_job(tmp_db_path, 'job-visit')
    assert (await client.get('/api/v1/sessions/job-visit/matching-status', headers=auth_headers)).json()['state'] == 'completed'
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 1


@pytest.mark.asyncio
async def test_stalled_visit_does_not_block_other_queued_visit(client, auth_headers, tmp_db_path, monkeypatch):
    started, release, other_finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    async def search(terms):
        if terms == ['asthma']:
            started.set()
            await release.wait()
        else:
            other_finished.set()
        return []
    monkeypatch.setattr(qdrant_service, 'get_qdrant_service', lambda: type('Index', (), {'search': AsyncMock(side_effect=search)})())
    first = visit()
    second = visit().model_copy(update={'session_id': 'job-other', 'approved_entities': [
        first.approved_entities[0].model_copy(update={'term': 'diabetes'})]})
    await enqueue_job(tmp_db_path, first, 'test_staff')
    await enqueue_job(tmp_db_path, second, 'test_staff')
    task = asyncio.create_task(process_due_jobs(tmp_db_path))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        await asyncio.wait_for(other_finished.wait(), timeout=5)
    finally:
        release.set()
        await asyncio.wait_for(task, timeout=10)
    assert (await client.get('/api/v1/inbox', headers=auth_headers)).json()['total'] == 2


@pytest.mark.asyncio
async def test_recovery_worker_limits_concurrency_and_continues_after_job_error(client, tmp_db_path, monkeypatch):
    from app.inbox import jobs
    for number in range(4):
        await enqueue_job(tmp_db_path, visit().model_copy(update={'session_id': f'job-{number}'}), 'test_staff')
    active = 0
    peak = 0
    attempted = []
    async def fake_process(_db_path, session_id):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        attempted.append(session_id)
        try:
            await asyncio.sleep(.05)
            if session_id == 'job-0':
                raise RuntimeError('private test detail')
        finally:
            active -= 1
    monkeypatch.setattr(jobs, 'process_job', fake_process)
    await process_due_jobs(tmp_db_path)
    assert peak == jobs.WORKER_CONCURRENCY == 2
    assert set(attempted) == {f'job-{number}' for number in range(4)}


@pytest.mark.asyncio
async def test_direct_submissions_and_recovery_share_process_limit(client, tmp_db_path, monkeypatch):
    from app.inbox import jobs, router
    active = 0
    peak = 0
    running_two = asyncio.Event()
    release = asyncio.Event()
    async def matching(*_args):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if active == jobs.WORKER_CONCURRENCY:
            running_two.set()
        try:
            await release.wait()
            return True
        finally:
            active -= 1
    monkeypatch.setattr(router, '_run_matching_and_store', matching)
    for number in range(4):
        await enqueue_job(tmp_db_path, visit().model_copy(update={'session_id': f'mixed-{number}'}), 'test_staff')
    tasks = [asyncio.create_task(process_job(tmp_db_path, f'mixed-{number}')) for number in range(2)]
    tasks.append(asyncio.create_task(process_due_jobs(tmp_db_path)))
    try:
        await asyncio.wait_for(running_two.wait(), timeout=5)
        await asyncio.sleep(.1)
        assert peak == 2
    finally:
        release.set()
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=10)
    assert peak == 2
    async with aiosqlite.connect(tmp_db_path) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM matching_jobs WHERE state='completed'")
        assert (await cursor.fetchone())[0] == 4
