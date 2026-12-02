"""Audio ingestion router — RAM-only audio processing (REQ-08).

SECURITY: Audio bytes are NEVER written to disk. All processing uses io.BytesIO.
"""

from __future__ import annotations

import io
import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.auth.jwt_handler import get_current_user
from app.config import settings
from app.models.database import get_db
from app.models.schemas import TokenPayload, TranscriptionResponse
from app.transcription.whisper_service import get_transcription_service
from app.security.boundaries import bounded_inference

router = APIRouter(prefix="/api/v1/audio", tags=["Audio"])

# Constraints — REQ-08
MAX_AUDIO_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
ALLOWED_MIME_TYPES = {"audio/wav", "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg"}


async def _has_active_consent(db: aiosqlite.Connection, session_id: str, user_id: str) -> bool:
    """Check the latest consent and reject ambiguous historical ownership."""
    async with db.execute(
        """SELECT a.action FROM audit_log a
           WHERE a.session_id = ? AND a.user_id = ?
           AND a.action IN ('CONSENT_GRANTED', 'CONSENT_REVOKED')
           AND EXISTS (SELECT 1 FROM session_owners s
                       WHERE s.session_id=a.session_id AND s.user_id=a.user_id)
           AND NOT EXISTS (SELECT 1 FROM inbox_items i WHERE i.session_id=a.session_id
                           AND (i.owner_id IS NULL OR i.owner_id != a.user_id))
           ORDER BY a.rowid DESC LIMIT 1""",
        (session_id, user_id),
    ) as cursor:
        latest = await cursor.fetchone()
    return latest is not None and latest['action'] == 'CONSENT_GRANTED'


@router.post("/transcribe", response_model=TranscriptionResponse, status_code=status.HTTP_200_OK)
async def transcribe_audio(
    request: Request,
    session_id: str = Query(..., min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$'),
    current_user: TokenPayload = Depends(get_current_user),
    db: aiosqlite.Connection = Depends(get_db),
) -> TranscriptionResponse:
    """Transcribe an in-memory audio buffer using Whisper ASR.

    Accept a raw audio request body. Multipart UploadFile may spool to disk,
    so it is deliberately not used for this privacy-sensitive endpoint.

    Args:
        session_id: The visit session this audio belongs to.
        request: Raw audio request (audio/wav or audio/webm).
        current_user: Authenticated user from JWT.

    Returns:
        TranscriptionResponse with transcription text, duration, and detected language.
    """
    # The latest event for this user and session must be an active grant.
    # Authentication alone is never evidence of consent.
    if not session_id.strip():
        raise HTTPException(status_code=422, detail="session_id is required")
    if not await _has_active_consent(db, session_id, current_user.sub):
        raise HTTPException(status_code=403, detail="Active session consent is required")

    content_type = (request.headers.get("content-type") or "").split(";", 1)[0].lower()
    if content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio format: '{content_type}'. Accepted: {sorted(ALLOWED_MIME_TYPES)}",
        )

    audio_buffer = io.BytesIO()
    async for chunk in request.stream():
        if audio_buffer.tell() + len(chunk) > MAX_AUDIO_SIZE_BYTES:
            audio_buffer.close()
            raise HTTPException(status_code=413, detail="Audio exceeds the 50MB limit")
        audio_buffer.write(chunk)
    if audio_buffer.tell() == 0:
        audio_buffer.close()
        raise HTTPException(status_code=422, detail="Audio body is empty")
    audio_buffer.seek(0)

    try:
        # Consent may have been revoked while the upload was in progress.
        if not await _has_active_consent(db, session_id, current_user.sub):
            raise HTTPException(status_code=403, detail="Active session consent is required")
        service = get_transcription_service(settings.whisper_model)
        result = await bounded_inference(lambda: service.transcribe_buffer(audio_buffer))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='Audio could not be processed. Use a valid recording of up to five minutes.',
        )
    finally:
        # Release buffer from memory whether transcription succeeded or failed
        audio_buffer.close()

    return TranscriptionResponse(
        transcription=result["transcription"],
        duration_seconds=result["duration_seconds"],
        language=result["language"],
        session_id=session_id,
        word_confidences=result.get("word_confidences", []),
    )
