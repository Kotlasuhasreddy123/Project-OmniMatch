"""Qdrant vector database service for clinical trial embeddings."""

from __future__ import annotations

import logging
import asyncio
import threading
import uuid
import json
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from qdrant_client import AsyncQdrantClient
    from sentence_transformers import SentenceTransformer

from app.config import settings
from app.understanding.model_registry import MODELS

logger = logging.getLogger(__name__)

VECTOR_SIZE = 384          # all-MiniLM-L6-v2 output dimension
EMBEDDING_MODEL, EMBEDDING_REVISION = MODELS["embedding"]
MATCH_SCORE_THRESHOLD = 0.65
DEMO_MATCH_SCORE_THRESHOLD = 0.40
TOP_K = 10

_qdrant_client: Any | None = None
_embedding_model: Any | None = None
_embedding_lock = threading.Lock()


def _encode_text(text: str) -> list[float]:
    """Serialize access to the shared model; callers offload this from the event loop."""
    with _embedding_lock:
        return get_embedding_model().encode(text, normalize_embeddings=True).tolist()


def get_embedding_model() -> Any:
    """Load and return the singleton SentenceTransformer model.

    Returns:
        Loaded SentenceTransformer for generating 384-dim embeddings.
    """
    global _embedding_model
    if _embedding_model is None:
        from sentence_transformers import SentenceTransformer
        logger.info("Loading embedding model: %s", EMBEDDING_MODEL)
        _embedding_model = SentenceTransformer(
            EMBEDDING_MODEL, revision=EMBEDDING_REVISION, trust_remote_code=False,
            model_kwargs={'use_safetensors': True},
        )
        logger.info("Embedding model loaded.")
    return _embedding_model


def get_qdrant_client() -> Any:
    """Return the singleton AsyncQdrantClient.

    Returns:
        AsyncQdrantClient connected to the configured Qdrant instance.
    """
    global _qdrant_client
    if _qdrant_client is None:
        from qdrant_client import AsyncQdrantClient
        _qdrant_client = AsyncQdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
            timeout=60,
        )
    return _qdrant_client


class QdrantService:
    """Manages the clinical_trials Qdrant collection and vector operations."""

    def __init__(self) -> None:
        self.collection = settings.qdrant_collection
        self.client = get_qdrant_client()

    async def ensure_collection(self) -> None:
        """Create the clinical_trials collection if it does not already exist."""
        existing = await self.client.get_collections()
        names = [c.name for c in existing.collections]
        if self.collection not in names:
            from qdrant_client.http.models import Distance, VectorParams
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
            logger.info("Created Qdrant collection: %s", self.collection)

    async def seed_demo_trials_if_empty(self) -> int:
        """Complete an empty or interrupted synthetic sample index without overwriting points."""
        if not settings.demo_mode:
            return 0
        await self.ensure_collection()
        count = await self.client.count(collection_name=self.collection, exact=True)
        data_path = Path(__file__).resolve().parents[1] / "data" / "demo_trials.json"
        trials = json.loads(data_path.read_text(encoding="utf-8"))
        ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, trial['nct_id'])) for trial in trials]
        found = await self.client.retrieve(collection_name=self.collection, ids=ids,
                                           with_payload=False, with_vectors=False)
        present = {str(point.id) for point in found}
        # Do not mix sample studies into an unrelated, nonempty collection.
        if count.count and not present:
            logger.warning('Sample index is nonempty but has no known sample records; leaving it unchanged.')
            return 0
        added = 0
        for trial, point_id in zip(trials, ids):
            if point_id in present:
                continue
            await self.upsert_trial(trial)
            added += 1
        logger.info("Indexed %d missing synthetic demonstration trials", added)
        return added

    def _embed_trial(self, trial: dict) -> list[float]:
        """Generate an embedding vector for a trial's eligibility criteria + summary.

        Args:
            trial: Trial dict with eligibility_criteria, brief_summary, conditions.

        Returns:
            384-dimensional float list embedding.
        """
        text_parts = [
            trial.get("title", ""),
            trial.get("brief_summary", "")[:500],
            trial.get("eligibility_criteria", "")[:1000],
            " ".join(trial.get("conditions", [])),
        ]
        combined = " | ".join(p for p in text_parts if p)
        return _encode_text(combined)

    async def upsert_trial(self, trial: dict) -> None:
        """Insert or update a single trial in the Qdrant collection.

        Args:
            trial: Trial dict from ClinicalTrialsClient.
        """
        vector = await asyncio.to_thread(self._embed_trial, trial)
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, trial["nct_id"]))

        from qdrant_client.http.models import PointStruct

        point = PointStruct(
            id=point_id,
            vector=vector,
            payload={
                "nct_id": trial["nct_id"],
                "title": trial["title"],
                "status": trial["status"],
                "phase": trial["phase"],
                "conditions": trial["conditions"],
                "brief_summary": trial["brief_summary"],
                "eligibility_criteria": trial["eligibility_criteria"],
                "sponsor": trial["sponsor"],
                "last_updated": trial["last_updated"],
                "locations": trial.get("locations", []),
            },
        )
        await self.client.upsert(collection_name=self.collection, points=[point])

    async def search(self, query_terms: list[str], top_k: int = TOP_K) -> list[dict]:
        """Search the Qdrant collection for trials matching the given clinical terms.

        Args:
            query_terms: List of approved entity terms from human verification.
            top_k: Maximum number of results to return.

        Returns:
            List of trial dicts with score and payload fields.
        """
        # An empty index is not evidence that a patient has no relevant study.
        # Fail the search so the background job remains available for retry.
        count = await self.client.count(collection_name=self.collection, exact=True)
        if not count.count:
            raise RuntimeError('Study catalog is empty')
        query_text = " ".join(query_terms)
        query_vector = await asyncio.to_thread(_encode_text, query_text)

        results = await self.client.search(
            collection_name=self.collection,
            query_vector=query_vector,
            limit=top_k,
            score_threshold=DEMO_MATCH_SCORE_THRESHOLD if settings.demo_mode else MATCH_SCORE_THRESHOLD,
            with_payload=True,
        )

        return [
            {
                "nct_id": r.payload.get("nct_id", ""),
                "title": r.payload.get("title", ""),
                "score": round(r.score, 4),
                "phase": r.payload.get("phase", "N/A"),
                "status": r.payload.get("status", ""),
                "brief_summary": r.payload.get("brief_summary", ""),
                "conditions": r.payload.get("conditions", []),
                "sponsor": r.payload.get("sponsor", ""),
                "eligibility_criteria": r.payload.get("eligibility_criteria", ""),
                "last_updated": r.payload.get("last_updated", ""),
                "locations": r.payload.get("locations", []),
            }
            for r in results
        ]

    async def is_connected(self) -> bool:
        """Ping Qdrant to check connectivity.

        Returns:
            True if Qdrant is reachable, False otherwise.
        """
        try:
            await self.client.get_collections()
            return True
        except Exception:
            return False


_qdrant_service: QdrantService | None = None


def get_qdrant_service() -> QdrantService:
    """Return the singleton QdrantService instance."""
    global _qdrant_service
    if _qdrant_service is None:
        _qdrant_service = QdrantService()
    return _qdrant_service
