"""Durable matching jobs for synthetic visits on a single SQLite installation.

Only reviewed entity structures and evidence hashes are persisted. Workers use
database leases so an interrupted process can be retried without duplicating an
inbox item. This is not a distributed production queue or an encrypted database.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

import aiosqlite
from fastapi import HTTPException
from app.models.schemas import EntityStatus, SessionCompleteRequest

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300
MAX_ATTEMPTS = 5
JOB_TIMEOUT_SECONDS = 120
WORKER_CONCURRENCY = 2


async def enqueue_job(db_path: str, body: SessionCompleteRequest, owner_id: str) -> None:
    # Persist only findings the user already approved for this patient.
    approved = [e for e in body.approved_entities if e.status == EntityStatus.APPROVED
                and not e.negated and e.context == 'patient']
    terms = {e.term.lower().strip() for e in approved}
    spans = [s for s in body.evidence_spans if s.human_verified and s.entity_term.lower().strip() in terms]
    payload = SessionCompleteRequest(session_id=body.session_id, approved_entities=approved,
                                     evidence_spans=spans, patient_pseudo=body.patient_pseudo)
    now = time.time()
    async with aiosqlite.connect(db_path) as db:
        await db.execute('BEGIN IMMEDIATE')
        # Historical inbox records may predate matching jobs. Never accept a
        # session ID already associated with another account (or no owner).
        cursor = await db.execute('SELECT owner_id FROM inbox_items WHERE session_id = ?', (body.session_id,))
        saved_owners = await cursor.fetchall()
        if any(row[0] != owner_id for row in saved_owners):
            await db.rollback()
            raise HTTPException(404, 'Visit not found in your account.')
        cursor = await db.execute('SELECT owner_id, state FROM matching_jobs WHERE session_id = ?', (body.session_id,))
        existing = await cursor.fetchone()
        if existing and existing[0] != owner_id:
            await db.rollback()
            raise HTTPException(404, 'Visit not found in your account.')
        if not existing:
            await db.execute('INSERT INTO matching_jobs (session_id, owner_id, payload_json, updated_at) VALUES (?, ?, ?, ?)',
                             (body.session_id, owner_id, payload.model_dump_json(), now))
        elif existing[1] == 'failed':
            # A deliberate retry keeps the original approved payload.
            await db.execute("UPDATE matching_jobs SET state='queued', attempts=0, next_attempt=0, updated_at=? WHERE session_id=?",
                             (now, body.session_id))
        elif existing[1] == 'queued':
            await db.execute('UPDATE matching_jobs SET next_attempt=0, updated_at=? WHERE session_id=?',
                             (now, body.session_id))
        await db.commit()


async def process_job(db_path: str, session_id: str) -> bool:
    # Share the limit across immediate submissions, manual retries and the
    # recovery worker in this event loop. Jobs remain queued in SQLite while
    # waiting for a slot, so restarting does not lose them.
    loop = asyncio.get_running_loop()
    limiter = getattr(loop, '_omnimatch_matching_limiter', None)
    if limiter is None:
        limiter = asyncio.Semaphore(WORKER_CONCURRENCY)
        setattr(loop, '_omnimatch_matching_limiter', limiter)
    async with limiter:
        return await _process_job(db_path, session_id)


async def _process_job(db_path: str, session_id: str) -> bool:
    from app.inbox.router import _run_matching_and_store
    token = uuid.uuid4().hex
    now = time.time()
    async with aiosqlite.connect(db_path) as db:
        await db.execute('BEGIN IMMEDIATE')
        # A worker may stop after committing the inbox item but before marking
        # its job complete. Reconcile only expired or queued work belonging to
        # the same owner, and discard the now-unneeded approved payload.
        await db.execute("""UPDATE matching_jobs SET state='completed', payload_json=NULL,
            lease_token=NULL, lease_until=NULL, updated_at=? WHERE session_id=?
            AND payload_json IS NOT NULL AND (state='queued' OR (state='running' AND lease_until<?))
            AND EXISTS (SELECT 1 FROM inbox_items i WHERE i.session_id=matching_jobs.session_id
                        AND i.owner_id=matching_jobs.owner_id)""", (now, session_id, now))
        # An interrupted worker cannot record a failed attempt itself. Once its
        # last lease expires, surface the job for an explicit user retry.
        await db.execute("""UPDATE matching_jobs SET state='failed', lease_token=NULL,
            lease_until=NULL, updated_at=? WHERE session_id=? AND payload_json IS NOT NULL
            AND attempts>=? AND ((state='running' AND lease_until<?) OR state='queued')""",
            (now, session_id, MAX_ATTEMPTS, now))
        cursor = await db.execute("""UPDATE matching_jobs SET state='running', lease_token=?, lease_until=?,
            attempts=attempts+1, updated_at=? WHERE session_id=? AND payload_json IS NOT NULL AND
            attempts<? AND ((state='queued' AND next_attempt<=?) OR (state='running' AND lease_until<?))""",
            (token, now + LEASE_SECONDS, now, session_id, MAX_ATTEMPTS, now, now))
        if cursor.rowcount != 1:
            await db.commit()
            return False
        cursor = await db.execute('SELECT payload_json, owner_id, attempts FROM matching_jobs WHERE session_id=?', (session_id,))
        payload_json, owner_id, attempts = await cursor.fetchone()
        await db.commit()

    try:
        payload = SessionCompleteRequest.model_validate_json(payload_json)
        succeeded = await asyncio.wait_for(
            _run_matching_and_store(session_id, payload.approved_entities, payload.evidence_spans,
                                    db_path, payload.patient_pseudo, owner_id),
            timeout=JOB_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        logger.error('Matching job failed (%s)', type(exc).__name__)
        succeeded = False
    now = time.time()
    async with aiosqlite.connect(db_path) as db:
        await db.execute('BEGIN IMMEDIATE')
        if not succeeded:
            cursor = await db.execute('SELECT 1 FROM inbox_items WHERE session_id=? AND owner_id=?',
                                      (session_id, owner_id))
            succeeded = await cursor.fetchone() is not None
        if succeeded:
            await db.execute("""UPDATE matching_jobs SET state='completed', payload_json=NULL,
                lease_token=NULL, lease_until=NULL, updated_at=? WHERE session_id=? AND lease_token=?""",
                (now, session_id, token))
        else:
            state = 'failed' if attempts >= MAX_ATTEMPTS else 'queued'
            delay = min(300, 5 * (2 ** (attempts - 1)))
            await db.execute("""UPDATE matching_jobs SET state=?, next_attempt=?, lease_token=NULL,
                lease_until=NULL, updated_at=? WHERE session_id=? AND lease_token=?""",
                (state, now + delay, now, session_id, token))
        await db.commit()
    return succeeded


async def process_due_jobs(db_path: str, limit: int = 10) -> None:
    now = time.time()
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute("""SELECT session_id FROM matching_jobs WHERE payload_json IS NOT NULL AND
            ((state='queued' AND next_attempt<=?) OR (state='running' AND lease_until<?))
            ORDER BY updated_at LIMIT ?""", (now, now, limit))
        ids = [row[0] for row in await cursor.fetchall()]
    semaphore = asyncio.Semaphore(WORKER_CONCURRENCY)

    async def run_one(session_id: str) -> None:
        async with semaphore:
            try:
                await process_job(db_path, session_id)
            except Exception as exc:
                # Do not let a database or other unexpected error prevent the
                # remaining visits in this batch from being attempted.
                logger.error('Matching worker job failed (%s)', type(exc).__name__)

    await asyncio.gather(*(run_one(session_id) for session_id in ids))


async def run_job_worker(db_path: str) -> None:
    while True:
        try:
            await process_due_jobs(db_path)
        except Exception as exc:
            logger.error('Matching worker failed (%s)', type(exc).__name__)
        await asyncio.sleep(5)
