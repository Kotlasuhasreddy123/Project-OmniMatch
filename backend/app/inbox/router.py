"""Asynchronous Clinical Trial Inbox router — REQ-07, REQ-10."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

import aiosqlite
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status

from app.auth.jwt_handler import get_current_user, require_role
from app.auth.ownership import claim_session
from app.models.database import get_db
from app.models.schemas import (
    ClinicalEntity,
    EntityStatus,
    EvidenceSpan,
    InboxItem,
    InboxListResponse,
    InboxStatus,
    MatchSearchRequest,
    SessionCompleteRequest,
    SessionCompleteResponse,
    TokenPayload,
    TrialMatch,
    UserRole,
)
from app.matching.router import search_trials

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Inbox"])

# Roles permitted to read the inbox
INBOX_ROLES = [UserRole.CLINICAL_STAFF, UserRole.ADMIN]


async def _run_matching_and_store(
    session_id: str,
    approved_entities: list[ClinicalEntity],
    evidence_spans: list[EvidenceSpan],
    db_path: str,
    patient_pseudo: str | None = None,
    owner_id: str | None = None,
) -> bool:
    """Background task: run trial matching and write results to the inbox.

    This runs after session completion so it never blocks the UI.
    The project targets inbox delivery within 60 seconds (REQ-07); actual
    delivery depends on service availability and recovery.

    Args:
        session_id: The completed visit session ID.
        approved_entities: Approved entities from human verification.
        db_path: Path to the SQLite database.
    """
    from app.evidence.ledger_service import approved_evidence_spans, link_criterion_evidence
    from app.eligibility.criterion_engine import evaluate_trial_eligibility
    from app.matching.router import _generate_missing_variables
    from app.trials.freshness_service import evaluate_trial_freshness
    from app.trials.qdrant_service import get_qdrant_service

    try:
        approved_terms = [
            e.term for e in approved_entities
            if e.status == EntityStatus.APPROVED
            and not e.negated
            and e.context == "patient"
        ]

        qdrant = get_qdrant_service()
        raw_matches = await qdrant.search(approved_terms) if approved_terms else []
        approved_lower = [t.lower() for t in approved_terms]
        approved_spans = approved_evidence_spans(approved_entities, evidence_spans)

        trial_matches = []
        for m in raw_matches:
            missing = _generate_missing_variables(
                m.get("eligibility_criteria", ""), approved_lower
            )
            breakdown = evaluate_trial_eligibility(
                nct_id=m["nct_id"],
                title=m["title"],
                eligibility_text=m.get("eligibility_criteria", ""),
                similarity_score=m["score"],
                approved_terms=approved_lower,
                negated_terms=[],
                all_terms=approved_lower,
            )
            criterion_breakdown = [
                {
                    "criterion_text": result.criterion_text,
                    "verdict": result.verdict.value,
                    "matched_entity": result.matched_entity,
                    "confidence": result.confidence,
                    "is_inclusion": result.is_inclusion,
                    "explanation": result.explanation,
                }
                for result in breakdown.criteria_results
            ]
            locations = m.get("locations", [])
            trial_matches.append(TrialMatch(
                retrieval_method=m.get("retrieval_method", "semantic"),
                nct_id=m["nct_id"],
                title=m["title"],
                score=m["score"],
                phase=m["phase"],
                status=m["status"],
                brief_summary=m["brief_summary"],
                conditions=m["conditions"],
                sponsor=m["sponsor"],
                missing_variables=missing,
                criterion_breakdown=criterion_breakdown,
                enrollment_readiness_score=breakdown.enrollment_readiness_score,
                score_explanation=breakdown.score_explanation,
                locations=locations,
                criterion_evidence=link_criterion_evidence(criterion_breakdown, approved_spans),
                freshness=evaluate_trial_freshness(
                    status=m["status"],
                    last_updated=m.get("last_updated", ""),
                    locations=locations,
                ),
            ))

        inbox_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        matches_json = json.dumps([m.model_dump() for m in trial_matches])
        entities_json = json.dumps(approved_terms)

        async with aiosqlite.connect(db_path) as db:
            # Serialize completion retries without changing historical records.
            await db.execute('BEGIN IMMEDIATE')
            existing = await db.execute('SELECT id FROM inbox_items WHERE session_id = ?', (session_id,))
            if await existing.fetchone():
                await db.rollback()
                return True
            await db.execute(
                """
                INSERT INTO inbox_items
                    (id, session_id, created_at, status, matches_json, approved_entities, patient_pseudo, owner_id, entity_details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (inbox_id, session_id, now, InboxStatus.UNREAD.value,
                 matches_json, entities_json, patient_pseudo, owner_id, json.dumps([e.model_dump() for e in approved_entities])),
            )
            await db.commit()

        if patient_pseudo:
            from app.timeline.timeline_service import ensure_timeline_table, upsert_patient_entities
            await ensure_timeline_table()
            await upsert_patient_entities(
                patient_pseudo, session_id,
                [e.model_dump() for e in approved_entities
                 if e.status == EntityStatus.APPROVED and not e.negated and e.context == "patient"],
            )

        logger.info(
            "Inbox item %s created for session %s with %d matches.",
            inbox_id, session_id, len(trial_matches),
        )
        return True

    except Exception as exc:
        # Model/transport errors can contain submitted text or connection data.
        # Retain only the error category, not its potentially private message.
        logger.error("Background matching failed (%s)", type(exc).__name__)
        return False


# ---------------------------------------------------------------------------
# Session completion endpoint (triggers background matching)
# ---------------------------------------------------------------------------

@router.post(
    "/sessions/{session_id}/complete",
    response_model=SessionCompleteResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def complete_session(
    session_id: str,
    body: SessionCompleteRequest,
    background_tasks: BackgroundTasks,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
) -> SessionCompleteResponse:
    """Mark a visit session as complete and trigger asynchronous trial matching.

    The matching pipeline runs in the background — the UI is not blocked.
    The project targets delivery within 60 seconds, without a timing guarantee.

    Args:
        session_id: URL path session ID.
        body: SessionCompleteRequest with approved entities.
        background_tasks: FastAPI background task queue.
        current_user: Authenticated user from JWT.

    Returns:
        SessionCompleteResponse confirming background task triggered.
    """
    from app.config import settings as app_settings

    if body.session_id != session_id:
        raise HTTPException(status_code=400, detail="The visit ID in the address and request must match.")

    from app.inbox.jobs import enqueue_job, process_job
    async with aiosqlite.connect(app_settings.sqlite_db_path) as ownership_db:
        await claim_session(ownership_db, session_id, current_user.sub)
    await enqueue_job(app_settings.sqlite_db_path, body, current_user.sub)
    background_tasks.add_task(process_job, app_settings.sqlite_db_path, session_id)

    return SessionCompleteResponse(
        session_id=session_id,
        matching_triggered=True,
        message="Visit saved for background matching. Check the inbox for progress.",
    )


@router.get('/sessions/{session_id}/matching-status')
async def matching_status(session_id: str, current_user: TokenPayload = Depends(require_role(INBOX_ROLES))):
    """Return only the signed-in account's processing state, without visit data."""
    from app.config import settings as app_settings
    async with aiosqlite.connect(app_settings.sqlite_db_path) as db:
        async with db.execute('SELECT state, attempts FROM matching_jobs WHERE session_id=? AND owner_id=?',
                              (session_id, current_user.sub)) as cur:
            row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail='Visit not found in your account.')
    return {'state': row[0], 'attempts': row[1]}


@router.get('/matching-jobs')
async def list_matching_jobs(current_user: TokenPayload = Depends(require_role(INBOX_ROLES))):
    """List the account's unfinished jobs without exposing the submitted findings."""
    from app.config import settings as app_settings
    async with aiosqlite.connect(app_settings.sqlite_db_path) as db:
        async with db.execute("SELECT session_id, state, attempts, updated_at FROM matching_jobs WHERE owner_id=? AND state!='completed' ORDER BY updated_at DESC LIMIT 100", (current_user.sub,)) as cur:
            rows = await cur.fetchall()
    return {'jobs': [{'session_id': row[0], 'state': row[1], 'attempts': row[2], 'updated_at': row[3]} for row in rows]}


@router.post('/sessions/{session_id}/matching-retry', status_code=status.HTTP_202_ACCEPTED)
async def retry_matching(session_id: str, background_tasks: BackgroundTasks,
                         current_user: TokenPayload = Depends(require_role(INBOX_ROLES))):
    """Retry only an owned, failed job using the stored approved payload."""
    import time
    from app.config import settings as app_settings
    from app.inbox.jobs import process_job
    async with aiosqlite.connect(app_settings.sqlite_db_path) as db:
        cursor = await db.execute("""UPDATE matching_jobs SET state='queued', attempts=0, next_attempt=0, updated_at=?
            WHERE session_id=? AND owner_id=? AND state='failed' AND payload_json IS NOT NULL""",
            (time.time(), session_id, current_user.sub))
        if cursor.rowcount != 1:
            async with db.execute('SELECT state FROM matching_jobs WHERE session_id=? AND owner_id=?',
                                  (session_id, current_user.sub)) as cur:
                row = await cur.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail='Visit not found in your account.')
            raise HTTPException(status_code=409, detail='This visit is not waiting for a manual retry.')
        await db.commit()
    background_tasks.add_task(process_job, app_settings.sqlite_db_path, session_id)
    return {'state': 'queued'}


# ---------------------------------------------------------------------------
# Inbox read endpoints — RBAC enforced (REQ-10)
# ---------------------------------------------------------------------------

@router.get(
    "/inbox",
    response_model=InboxListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_inbox(
    include_archived: bool = False,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
    db: aiosqlite.Connection = Depends(get_db),
) -> InboxListResponse:
    """Return all inbox items for authorized clinical staff.

    Requires CLINICAL_STAFF or ADMIN role — unauthenticated → 401, wrong role → 403.

    Args:
        current_user: Authenticated user with required role.
        db: Async SQLite connection.

    Returns:
        InboxListResponse with items sorted by created_at descending.
    """
    async with db.execute(
        "SELECT * FROM inbox_items WHERE owner_id = ? AND (? OR archived_at IS NULL) ORDER BY created_at DESC",
        (current_user.sub, include_archived),
    ) as cur:
        rows = await cur.fetchall()

    items: list[InboxItem] = []
    for row in rows:
        matches_data = json.loads(row["matches_json"])
        entities_data = json.loads(row["approved_entities"])
        items.append(InboxItem(
            id=row["id"],
            session_id=row["session_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            status=InboxStatus(row["status"]),
            archived_at=row["archived_at"],
            matches=[TrialMatch(**m) for m in matches_data],
            approved_entities=entities_data,
            patient_pseudo=row["patient_pseudo"],
        ))

    unread = sum(1 for i in items if i.status == InboxStatus.UNREAD and i.archived_at is None)
    return InboxListResponse(items=items, total=len(items), unread_count=unread)


@router.get(
    "/inbox/{item_id}",
    response_model=InboxItem,
    status_code=status.HTTP_200_OK,
)
async def get_inbox_item(
    item_id: str,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
    db: aiosqlite.Connection = Depends(get_db),
) -> InboxItem:
    """Return a single inbox item by ID.

    Args:
        item_id: UUID of the inbox item.
        current_user: Authenticated user with required role.
        db: Async SQLite connection.

    Returns:
        InboxItem with full match details and missing variables.
    """
    async with db.execute(
        "SELECT * FROM inbox_items WHERE id = ? AND owner_id = ?", (item_id, current_user.sub)
    ) as cur:
        row = await cur.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inbox item '{item_id}' not found.",
        )

    matches_data = json.loads(row["matches_json"])
    entities_data = json.loads(row["approved_entities"])
    return InboxItem(
        id=row["id"],
        session_id=row["session_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        status=InboxStatus(row["status"]),
        archived_at=row["archived_at"],
        matches=[TrialMatch(**m) for m in matches_data],
        approved_entities=entities_data,
        patient_pseudo=row["patient_pseudo"],
    )


@router.delete(
    "/inbox/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def mark_reviewed(
    item_id: str,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
    db: aiosqlite.Connection = Depends(get_db),
) -> Response:
    """Mark an inbox item as reviewed.

    Args:
        item_id: UUID of the inbox item to mark reviewed.
        current_user: Authenticated user with required role.
        db: Async SQLite connection.
    """
    async with db.execute(
        "SELECT id FROM inbox_items WHERE id = ? AND owner_id = ?", (item_id, current_user.sub)
    ) as cur:
        row = await cur.fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inbox item '{item_id}' not found.",
        )

    await db.execute(
        "UPDATE inbox_items SET status = ? WHERE id = ? AND owner_id = ?",
        (InboxStatus.REVIEWED.value, item_id, current_user.sub),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/inbox/{item_id}/archive", status_code=204)
async def archive_item(
    item_id: str,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
    db: aiosqlite.Connection = Depends(get_db),
) -> Response:
    """Hide a reviewed item without deleting its result or patient history."""
    async with db.execute("SELECT session_id, status, archived_at FROM inbox_items WHERE id = ? AND owner_id = ?", (item_id, current_user.sub)) as cur:
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(404, "This inbox item was not found.")
    if row["status"] != InboxStatus.REVIEWED.value:
        raise HTTPException(409, "Mark this visit as reviewed before archiving it.")
    if row["archived_at"] is None:
        now = datetime.now(timezone.utc).isoformat()
        await db.execute("UPDATE inbox_items SET archived_at = ? WHERE id = ?", (now, item_id))
        await db.execute("INSERT INTO audit_log (id,session_id,user_id,action,timestamp,ip_address) VALUES (?,?,?,?,?,?)",
                         (str(uuid.uuid4()), row["session_id"], current_user.sub, "INBOX_ARCHIVED", now, "internal"))
        await db.commit()
    return Response(status_code=204)


@router.post("/inbox/{item_id}/restore", status_code=204)
async def restore_item(
    item_id: str,
    current_user: TokenPayload = Depends(require_role(INBOX_ROLES)),
    db: aiosqlite.Connection = Depends(get_db),
) -> Response:
    async with db.execute("SELECT session_id, archived_at FROM inbox_items WHERE id = ? AND owner_id = ?", (item_id, current_user.sub)) as cur:
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(404, "This inbox item was not found.")
    if row["archived_at"] is not None:
        now = datetime.now(timezone.utc).isoformat()
        await db.execute("UPDATE inbox_items SET archived_at = NULL WHERE id = ? AND owner_id = ?", (item_id, current_user.sub))
        await db.execute("INSERT INTO audit_log (id,session_id,user_id,action,timestamp,ip_address) VALUES (?,?,?,?,?,?)",
                         (str(uuid.uuid4()), row["session_id"], current_user.sub, "INBOX_RESTORED", now, "internal"))
        await db.commit()
    return Response(status_code=204)
