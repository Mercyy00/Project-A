"""Notes, memory facts, conversations, and recent documents router."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ui.services.auth import require_privileged_auth, require_read_auth
from ui.services.chat_service import memory_manager

router = APIRouter()

class NoteCreate(BaseModel):
    """Payload schema for creating a new note."""

    title: str = Field(..., min_length=1, max_length=200, description="Title of the note")
    content: str = Field(..., min_length=1, description="Body content of the note")


class NoteResponse(BaseModel):
    """Schema representing an existing persistent note."""

    id: int
    title: str
    content: str
    created_at: str


@router.post("/api/notes", status_code=status.HTTP_201_CREATED, response_model=Dict[str, Any], dependencies=[Depends(require_privileged_auth)])
async def create_note(note: NoteCreate) -> Dict[str, Any]:
    """Create a persistent note in SQLite database."""
    try:
        note_id = await memory_manager.add_note(title=note.title, content=note.content)
        notes = await memory_manager.list_notes(limit=1)
        created_note = notes[0] if notes and notes[0]["id"] == note_id else {
            "id": note_id,
            "title": note.title,
            "content": note.content,
        }
        return created_note
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create note: {str(exc)}",
        ) from exc


@router.get("/api/notes", response_model=List[Dict[str, Any]], dependencies=[Depends(require_read_auth)])
async def get_notes(limit: int = Query(20, ge=1, le=100)) -> List[Dict[str, Any]]:
    """Retrieve the latest persistent notes."""
    try:
        return await memory_manager.list_notes(limit=limit)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve notes: {str(exc)}",
        ) from exc


@router.get("/api/notes/search", response_model=List[Dict[str, Any]], dependencies=[Depends(require_read_auth)])
async def search_notes(q: str = Query(..., min_length=1)) -> List[Dict[str, Any]]:
    """Search notes matching a keyword in title or content."""
    try:
        return await memory_manager.search_notes(query=q)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to search notes: {str(exc)}",
        ) from exc


@router.delete("/api/notes/{note_id}", dependencies=[Depends(require_privileged_auth)])
async def delete_note(note_id: int) -> Dict[str, Any]:
    """Delete a persistent note by ID."""
    try:
        deleted = await memory_manager.delete_note(note_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Note {note_id} not found.")
        return {"success": True, "deleted_id": note_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete note: {str(exc)}",
        ) from exc


@router.delete("/api/memory/fact/{fact_key}", dependencies=[Depends(require_privileged_auth)])
async def delete_memory_fact(fact_key: str) -> Dict[str, Any]:
    """Delete an auto-learned or saved personal fact by key."""
    try:
        from memory.manager import preference_manager
        removed = preference_manager.remove_fact(fact_key)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Fact '{fact_key}' not found.")
        return {"success": True, "deleted_key": fact_key}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to delete fact: {exc}") from exc


@router.get("/api/memory/overview", dependencies=[Depends(require_read_auth)])
async def get_memory_overview() -> Dict[str, Any]:
    """Return aggregated notes, semantic vector counts, learned skills, and user facts."""
    notes: List[Dict[str, Any]] = []
    skills: List[Dict[str, Any]] = []
    facts: Dict[str, Any] = {}
    vector_stats: Dict[str, int] = {"notes": 0, "chats": 0, "workspace_docs": 0}

    try:
        notes = await memory_manager.list_notes(limit=50)
    except Exception as exc:
        logger.debug("Overview notes fetch failed: %s", exc)

    try:
        from memory.manager import preference_manager
        skills = preference_manager.list_skills()
        facts = preference_manager.get_all_facts()
    except Exception as exc:
        logger.debug("Overview prefs fetch failed: %s", exc)

    try:
        from memory.vector_store import VectorMemoryStore
        vstore = VectorMemoryStore.get_instance()
        vector_stats = {
            "notes": int(vstore.notes_collection.count()),
            "chats": int(vstore.chat_collection.count()),
            "workspace_docs": int(vstore.workspace_collection.count()),
        }
    except Exception as exc:
        logger.debug("Overview vector stats failed: %s", exc)

    return {
        "notes": notes,
        "skills": skills,
        "facts": facts,
        "vector_stats": vector_stats,
    }


@router.get("/api/conversations/recent", response_model=List[Dict[str, Any]], dependencies=[Depends(require_read_auth)])
async def get_recent_conversations(limit: int = 10) -> List[Dict[str, Any]]:
    """Retrieve recent user conversation topics from persistent memory."""
    try:
        from memory.storage import MemoryManager
        mem = MemoryManager()
        history = await mem.get_recent_history(limit=limit * 3)
        user_turns = [turn for turn in reversed(history) if turn.get("role") == "user"]
        unique_topics: List[Dict[str, Any]] = []
        seen = set()
        for turn in user_turns:
            content = str(turn.get("content", "")).strip()
            if not content:
                continue
            short_title = content if len(content) <= 32 else content[:30].strip() + "..."
            lower_title = short_title.lower()
            if lower_title not in seen:
                seen.add(lower_title)
                unique_topics.append({
                    "id": turn.get("id"),
                    "title": short_title,
                    "prompt": content,
                    "timestamp": turn.get("timestamp"),
                })
            if len(unique_topics) >= limit:
                break
        return unique_topics
    except Exception as exc:
        logger.debug("Failed to fetch recent conversations: %s", exc)
        return []


@router.get("/api/documents/recent", response_model=List[Dict[str, Any]], dependencies=[Depends(require_read_auth)])
async def get_recent_documents(limit: int = 20) -> List[Dict[str, Any]]:
    """Retrieve recent generated documents from workspace and downloads."""
    try:
        docs: List[Dict[str, Any]] = []
        search_dirs = [
            Path("workspace"),
            Path("downloads"),
            Path("output"),
            Path.home() / "Downloads",
            Path.home() / "Desktop",
        ]
        seen_paths = set()
        for sdir in search_dirs:
            if not sdir.exists():
                continue
            for ext in ("*.pdf", "*.docx", "*.pptx", "*.html"):
                try:
                    for fpath in sdir.glob(ext):
                        full_str = str(fpath.resolve())
                        if full_str in seen_paths:
                            continue
                        seen_paths.add(full_str)
                        st = fpath.stat()
                        docs.append({
                            "title": fpath.stem.replace("_", " ").title(),
                            "filename": fpath.name,
                            "path": full_str,
                            "size": st.st_size,
                            "modified": st.st_mtime,
                            "format": fpath.suffix.lstrip(".").lower(),
                        })
                except Exception:
                    pass
        docs.sort(key=lambda x: x["modified"], reverse=True)
        return docs[:limit]
    except Exception as exc:
        logger.debug("Failed to list recent documents: %s", exc)
        return []
