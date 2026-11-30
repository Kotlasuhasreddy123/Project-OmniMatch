"""OmniMatch FastAPI application entry point."""

from __future__ import annotations

import logging
import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.auth.consent_router import router as consent_router
from app.auth.router import router as auth_router
from app.auth.registry import router as registry_router
from app.audio.router import router as audio_router
from app.config import settings
from app.digest.router import router as digest_router
from app.evidence.router import router as evidence_router
from app.inbox.router import router as inbox_router
from app.matching.router import router as matching_router
from app.models.database import init_db
from app.models.schemas import HealthResponse
from app.nlp.router import router as nlp_router
from app.security.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.security.boundaries import RequestBoundaryMiddleware
from app.timeline.router import router as timeline_router
from app.trials.router import router as trials_router
from app.trials.qdrant_service import get_qdrant_service
from app.transcription.whisper_service import get_whisper_model, is_whisper_loaded
from app.understanding.router import router as understanding_router
from app.timeline.timeline_service import ensure_timeline_table
from app.digest.digest_service import ensure_referrals_table

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
logging.getLogger('httpx').setLevel(logging.WARNING)

# ---------------------------------------------------------------------------
# APScheduler for daily ClinicalTrials.gov sync
# ---------------------------------------------------------------------------
scheduler = AsyncIOScheduler()


def _schedule_daily_sync() -> None:
    """Register the daily sync job and end-of-day digest with APScheduler."""
    from app.trials.router import _run_sync
    from app.digest.digest_service import send_daily_digest

    if not settings.demo_mode:
        scheduler.add_job(
            _run_sync,
            trigger="cron",
            hour=settings.sync_cron_hour,
            minute=settings.sync_cron_minute,
            id="daily_clinicaltrials_sync",
            replace_existing=True,
        )
        logger.info(
            "Daily sync scheduled at %02d:%02d UTC",
            settings.sync_cron_hour,
            settings.sync_cron_minute,
        )
    else:
        logger.info("Demo mode: live ClinicalTrials.gov sync is disabled.")

    # NEW FEATURE 7: End-of-day digest at 17:00 UTC
    async def _send_digest() -> None:
        """Collect inbox summary and fire digest webhook if configured."""
        import aiosqlite
        async with aiosqlite.connect(settings.sqlite_db_path) as db:
            async with db.execute(
                "SELECT COUNT(*) FROM inbox_items WHERE status='unread'"
            ) as cur:
                row = await cur.fetchone()
                unread = row[0] if row else 0
            async with db.execute("SELECT COUNT(*) FROM inbox_items") as cur:
                row = await cur.fetchone()
                total = row[0] if row else 0

        digest_webhook = getattr(settings, "digest_webhook_url", "")
        if digest_webhook:
            await send_daily_digest(
                digest_webhook,
                {
                    "unread_count": unread,
                    "total": total,
                    "inbox_url": f"{settings.app_allowed_origins.split(',')[0].strip()}/inbox",
                    "sessions_today": 0,
                },
            )
        else:
            logger.info("Daily digest: %d unread items (no webhook configured)", unread)

    scheduler.add_job(
        _send_digest,
        trigger="cron",
        hour=17,
        minute=0,
        id="daily_digest",
        replace_existing=True,
    )
    logger.info("End-of-day digest scheduled at 17:00 UTC")


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------
app = FastAPI(
    title="OmniMatch API",
    description=(
        "Ambient AI Clinical Intelligence and Automated Trial-Routing Engine. "
        "CPSC-69100 Master's Project — HealthTech Innovation Labs."
    ),
    version="1.0.0",
    docs_url=None if settings.app_env == 'production' else '/api/docs',
    redoc_url=None if settings.app_env == 'production' else '/api/redoc',
    openapi_url=None if settings.app_env == 'production' else '/api/openapi.json',
)

from app.security.middleware import RateLimitMiddleware, SecurityHeadersMiddleware

# CORS — allow the Next.js frontend origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=False,
    allow_methods=['GET', 'POST', 'DELETE', 'OPTIONS'],
    allow_headers=['Authorization', 'Content-Type'],
)

# Rate limiting (in-process; use Redis-backed in multi-worker prod)
app.add_middleware(RequestBoundaryMiddleware)
app.add_middleware(RateLimitMiddleware)
# Outermost headers also cover rejected origins, rate limits and oversized bodies.
app.add_middleware(SecurityHeadersMiddleware)


@app.exception_handler(RequestValidationError)
async def private_validation_error(request: Request, exc: RequestValidationError):
    errors = [{'loc': error['loc'], 'type': error['type'], 'msg': 'Invalid value.'} for error in exc.errors()]
    return JSONResponse(status_code=422, content={'detail': errors})


@app.exception_handler(Exception)
async def private_server_error(request: Request, exc: Exception):
    logger.error('Unhandled API failure: %s', type(exc).__name__)
    return JSONResponse(status_code=500, content={'detail': 'The request could not be completed. Please retry.'})

# Register all routers
app.include_router(auth_router)
app.include_router(registry_router)
app.include_router(consent_router)
app.include_router(audio_router)
app.include_router(nlp_router)
app.include_router(understanding_router)
app.include_router(trials_router)
app.include_router(matching_router)
app.include_router(inbox_router)
app.include_router(digest_router)    # NEW: referral routing (Feature 5)
app.include_router(evidence_router)  # Renewed: PHI-minimized evidence ledger
app.include_router(timeline_router)  # NEW: longitudinal timeline (Feature 3)


# ---------------------------------------------------------------------------
# Lifecycle events
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def on_startup() -> None:
    """Initialize database tables, Qdrant collection, and APScheduler on startup."""
    logger.info("OmniMatch API starting up...")
    from app.security.deployment import validate_production
    validate_production(settings)
    await init_db()
    logger.info("SQLite tables initialized.")

    # NEW: Initialize tables for new features
    await ensure_timeline_table()
    await ensure_referrals_table()
    logger.info("Extended tables initialized (timeline, referrals).")

    # Compile the clinical terminology before declaring the service ready, so
    # the first user's note does not pay the cold compilation cost.
    from app.nlp.negex_pipeline import _get_compiled_patterns
    await asyncio.to_thread(_get_compiled_patterns)
    logger.info("Clinical terminology patterns are ready.")

    try:
        qdrant = get_qdrant_service()
        await qdrant.ensure_collection()
        logger.info("Qdrant collection ensured.")
        if settings.demo_mode:
            await qdrant.seed_demo_trials_if_empty()
    except Exception as exc:
        logger.warning("Qdrant not available at startup (will retry on first request): %s", exc)

    if settings.demo_mode:
        try:
            await asyncio.to_thread(get_whisper_model, settings.whisper_model)
            logger.info("Whisper is warmed for the local demonstration.")
        except Exception as exc:
            logger.error("Whisper warm-up failed: %s", exc)

    _schedule_daily_sync()
    scheduler.start()
    from app.inbox.jobs import run_job_worker
    app.state.matching_worker = asyncio.create_task(run_job_worker(settings.sqlite_db_path))
    logger.info("APScheduler started.")


@app.on_event("shutdown")
async def on_shutdown() -> None:
    """Gracefully shut down the APScheduler."""
    app.state.matching_worker.cancel()
    try:
        await app.state.matching_worker
    except asyncio.CancelledError:
        pass
    scheduler.shutdown(wait=False)
    logger.info("APScheduler stopped.")


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/api/v1/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """Return system health status including Qdrant connectivity.

    Returns:
        HealthResponse with status, qdrant_connected, and whisper_loaded.
    """
    try:
        qdrant = get_qdrant_service()
        qdrant_ok = await qdrant.is_connected()
    except Exception as exc:
        logger.warning("Qdrant health check failed: %s", exc)
        qdrant_ok = False
    whisper_ok = is_whisper_loaded()

    overall = "ok" if qdrant_ok else "degraded"
    return HealthResponse(
        status=overall,
        qdrant_connected=qdrant_ok,
        whisper_loaded=whisper_ok,
    )
