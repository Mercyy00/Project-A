"""Formal memory architecture and lifecycle management for Project JARVIS (VAJRA).

Explicitly separates memory into five types with retrieval and retention policies:
- SHORT_TERM: Bounded active conversation context
- LONG_TERM_PREFERENCE: Persistent user preferences and persona settings
- EPISODIC: Timestamped interaction episodes and events
- SEMANTIC: Indexed knowledge/documents/notes
- TASK_HISTORY: Executed tool/task outcomes and verification records

Supports provenance, timestamps, confidence, expiration, editing, correction,
and deletion propagation across stores.
"""

from __future__ import annotations

from enum import Enum
import time
from typing import Any, Callable, Dict, List, Optional
import uuid
from pydantic import BaseModel, Field


class MemoryType(str, Enum):
    """Formal separation of memory types."""

    SHORT_TERM = "short_term"
    LONG_TERM_PREFERENCE = "long_term_preference"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    TASK_HISTORY = "task_history"


class MemoryRetentionPolicy(BaseModel):
    """Retrieval and retention policy per memory type."""

    memory_type: MemoryType
    ttl_seconds: Optional[float] = Field(default=None, description="None means non-expiring")
    max_items: Optional[int] = Field(default=None)
    retrieval_priority: int = Field(default=1)


DEFAULT_MEMORY_POLICIES: Dict[MemoryType, MemoryRetentionPolicy] = {
    MemoryType.SHORT_TERM: MemoryRetentionPolicy(
        memory_type=MemoryType.SHORT_TERM, ttl_seconds=3600.0, max_items=20, retrieval_priority=5
    ),
    MemoryType.LONG_TERM_PREFERENCE: MemoryRetentionPolicy(
        memory_type=MemoryType.LONG_TERM_PREFERENCE, ttl_seconds=None, max_items=500, retrieval_priority=4
    ),
    MemoryType.EPISODIC: MemoryRetentionPolicy(
        memory_type=MemoryType.EPISODIC, ttl_seconds=30 * 86400.0, max_items=5000, retrieval_priority=3
    ),
    MemoryType.SEMANTIC: MemoryRetentionPolicy(
        memory_type=MemoryType.SEMANTIC, ttl_seconds=None, max_items=20000, retrieval_priority=2
    ),
    MemoryType.TASK_HISTORY: MemoryRetentionPolicy(
        memory_type=MemoryType.TASK_HISTORY, ttl_seconds=90 * 86400.0, max_items=10000, retrieval_priority=1
    ),
}


class MemoryRecord(BaseModel):
    """Structured memory entry with provenance, confidence, and expiry metadata."""

    record_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    memory_type: MemoryType
    key: str
    content: str
    provenance: str = Field(default="user_interaction")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    expires_at: Optional[float] = None
    deleted: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MemoryLifecycleManager:
    """Manages memory storage, editing, correction, expiry, and deletion propagation."""

    def __init__(
        self,
        policies: Optional[Dict[MemoryType, MemoryRetentionPolicy]] = None,
    ) -> None:
        self.policies: Dict[MemoryType, MemoryRetentionPolicy] = dict(
            policies or DEFAULT_MEMORY_POLICIES
        )
        self._records: Dict[str, MemoryRecord] = {}
        self._deletion_hooks: List[Callable[[MemoryRecord], None]] = []

    def register_deletion_hook(self, hook: Callable[[MemoryRecord], None]) -> None:
        """Register a downstream store callback (SQLite, Chroma, preferences) for deletion propagation."""
        self._deletion_hooks.append(hook)

    def store(
        self,
        memory_type: MemoryType,
        key: str,
        content: str,
        provenance: str = "user_interaction",
        confidence: float = 1.0,
        ttl_seconds: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> MemoryRecord:
        """Store a memory record applying the type's retention policy."""
        now = time.time()
        policy = self.policies[memory_type]
        effective_ttl = ttl_seconds if ttl_seconds is not None else policy.ttl_seconds
        expires_at = (now + effective_ttl) if effective_ttl is not None else None
        rec = MemoryRecord(
            memory_type=memory_type,
            key=key,
            content=content,
            provenance=provenance,
            confidence=confidence,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
            metadata=dict(metadata or {}),
        )
        self._records[rec.record_id] = rec
        return rec

    def edit(self, record_id: str, new_content: str, confidence: Optional[float] = None) -> Optional[MemoryRecord]:
        """Edit an existing non-deleted memory record and update its timestamp."""
        rec = self._records.get(record_id)
        if not rec or rec.deleted:
            return None
        updated = rec.model_copy(
            update={
                "content": new_content,
                "confidence": confidence if confidence is not None else rec.confidence,
                "updated_at": time.time(),
            }
        )
        self._records[record_id] = updated
        return updated

    def correct(
        self,
        record_id: str,
        corrected_content: str,
        provenance: str = "user_correction",
    ) -> Optional[MemoryRecord]:
        """Supersede an inaccurate memory record with a high-confidence correction."""
        old = self._records.get(record_id)
        if not old or old.deleted:
            return None
        self.delete(record_id)
        return self.store(
            memory_type=old.memory_type,
            key=old.key,
            content=corrected_content,
            provenance=provenance,
            confidence=1.0,
            metadata={**old.metadata, "supersedes": record_id},
        )

    def retrieve(
        self,
        memory_type: Optional[MemoryType] = None,
        query: Optional[str] = None,
        min_confidence: float = 0.0,
    ) -> List[MemoryRecord]:
        """Retrieve active, non-expired memory records ordered by policy priority and recency."""
        self.prune_expired()
        q = (query or "").strip().lower()
        results = [
            rec
            for rec in self._records.values()
            if not rec.deleted
            and rec.confidence >= min_confidence
            and (memory_type is None or rec.memory_type == memory_type)
            and (not q or q in rec.key.lower() or q in rec.content.lower())
        ]
        results.sort(
            key=lambda r: (self.policies[r.memory_type].retrieval_priority, r.updated_at),
            reverse=True,
        )
        return results

    def prune_expired(self, now: Optional[float] = None) -> int:
        """Remove expired records and propagate deletion."""
        current = now if now is not None else time.time()
        expired_ids = [
            rid
            for rid, rec in self._records.items()
            if rec.expires_at is not None and current > rec.expires_at
        ]
        for rid in expired_ids:
            self.delete(rid)
        return len(expired_ids)

    def delete(self, record_id: str) -> bool:
        """Delete a memory record and propagate deletion to all registered hooks."""
        rec = self._records.pop(record_id, None)
        if rec is None:
            return False
        tombstone = rec.model_copy(update={"deleted": True, "updated_at": time.time()})
        for hook in self._deletion_hooks:
            try:
                hook(tombstone)
            except Exception:
                pass
        return True
