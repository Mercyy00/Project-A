"""Unit tests covering issues 31-40 (memory, voice, vision, multimodal)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from core.multimodal import (
    MultimodalContentType,
    MultimodalNormalizer,
    ProcessingStatus,
)
from memory.eval import DEFAULT_EVAL_DATASET, evaluate_retrieval
from memory.lifecycle import MemoryLifecycleManager, MemoryType
from vision.privacy import VisionPrivacyGuard
from voice.stt_benchmark import (
    DEFAULT_MULTILINGUAL_CORPUS,
    compute_wer,
    evaluate_stt_benchmark,
)


def test_memory_types_lifecycle_edit_correct_expiry_and_delete() -> None:
    """MemoryLifecycleManager enforces types, editing, correction, expiry, and deletion propagation."""
    mgr = MemoryLifecycleManager()
    propagated = []
    mgr.register_deletion_hook(lambda rec: propagated.append(rec.record_id))

    pref = mgr.store(MemoryType.LONG_TERM_PREFERENCE, "theme", "obsidian_gold")
    edited = mgr.edit(pref.record_id, "stealth_violet", confidence=0.95)
    assert edited is not None
    assert edited.content == "stealth_violet"

    corrected = mgr.correct(pref.record_id, "combat_crimson")
    assert corrected is not None
    assert corrected.metadata.get("supersedes") == pref.record_id
    assert pref.record_id in propagated

    short = mgr.store(MemoryType.SHORT_TERM, "ephemeral", "temp", ttl_seconds=0.01)
    pruned = mgr.prune_expired(now=short.created_at + 10.0)
    assert pruned == 1
    assert short.record_id in propagated


def test_vector_retrieval_evaluation_metrics() -> None:
    """evaluate_retrieval computes precision@k, recall@k, MRR, and nDCG@k."""
    def fake_search(query: str, k: int):
        for case in DEFAULT_EVAL_DATASET:
            if case.query == query:
                return case.relevant_ids[:k]
        return []

    report = evaluate_retrieval(fake_search, DEFAULT_EVAL_DATASET, k=3)
    assert report.total_queries == len(DEFAULT_EVAL_DATASET)
    assert report.recall_at_k == 1.0
    assert report.mrr == 1.0
    assert report.ndcg_at_k == 1.0


def test_voice_authoritative_public_api_and_barge_in() -> None:
    """voice/__init__.py exposes public API and GeminiLiveEngine handles barge-in & bounded queues."""
    import voice

    assert hasattr(voice, "GeminiLiveEngine")
    assert hasattr(voice, "list_audio_devices")

    with patch("voice.gemini_live.genai.Client"):
        engine = voice.GeminiLiveEngine(api_key="fake-key")
        assert engine._audio_out_queue.maxsize == 256
        assert engine._mic_queue.maxsize == 128

        events = []
        engine.event_callback = lambda ev: events.append(ev)
        engine._audio_out_queue.put_nowait(b"\x00\x01")
        engine._is_speaking = True
        engine.handle_barge_in("user_speech")

        assert engine._audio_out_queue.empty()
        assert engine._is_speaking is False
        assert engine.conversation_state == "listening"
        assert any(e.get("status") == "interrupted" for e in events)


def test_multilingual_stt_benchmark_en_hi_mr() -> None:
    """STT benchmark evaluates English, Hindi, Marathi, and mixed-language WER/CER targets."""
    assert compute_wer("open notepad", "open notepad") == 0.0
    report = evaluate_stt_benchmark(lambda sample: sample.reference_text, DEFAULT_MULTILINGUAL_CORPUS)
    assert report.total_samples == len(DEFAULT_MULTILINGUAL_CORPUS)
    assert report.targets_met is True
    assert set(report.by_language.keys()) == {"en", "hi", "mr", "mixed"}


def test_vision_privacy_consent_pause_indicator_redaction_and_retention(tmp_path: Path, monkeypatch) -> None:
    """VisionPrivacyGuard enforces pause, consent, capture indicator, secret redaction, and retention."""
    monkeypatch.setenv("VISION_PAUSED", "0")
    guard = VisionPrivacyGuard()
    indicators = []
    guard.register_indicator(lambda active, src: indicators.append((active, src)))

    assert guard.can_capture()[0] is False
    guard.grant_consent("screen")
    assert guard.can_capture() == (True, None)
    guard.emit_indicator(True, "screen")
    assert indicators[-1] == (True, "screen")

    guard.pause()
    assert guard.can_capture()[0] is False
    guard.resume()

    guard.revoke_consent("screen")
    assert guard.can_capture()[0] is False
    guard.grant_consent("screen")
    assert guard.can_capture() == (True, None)

    redacted = guard.filter_sensitive_text("My key is AIzaSyABCDEF1234567890XYZ_12345")
    assert "[REDACTED_API_KEY]" in redacted

    # Retention limits
    for i in range(5):
        f = tmp_path / f"frame_{i}.png"
        f.write_bytes(b"\x89PNG\r\n\x1a\n")
    guard.policy.max_retained_files = 2
    removed = guard.enforce_retention(tmp_path)
    assert removed == 3
    assert len(list(tmp_path.glob("*.png"))) == 2


def test_unified_multimodal_message_schema(tmp_path: Path) -> None:
    """MultimodalNormalizer normalizes text, images, documents, and blocks unsafe paths."""
    doc = Path("workspace") / "_mm_test.pdf"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_bytes(b"%PDF-1.7\n")
    try:
        msg = MultimodalNormalizer.build(text="Summarize this", file_paths=[str(doc)], source="ui")
        assert msg.status == ProcessingStatus.VALIDATED
        assert msg.parts[0].content_type == MultimodalContentType.TEXT
        assert msg.parts[1].content_type == MultimodalContentType.DOCUMENT

        blocked = MultimodalNormalizer.build(file_paths=[r"C:\Windows\System32\cmd.exe"], source="ui")
        assert blocked.status == ProcessingStatus.BLOCKED
    finally:
        doc.unlink(missing_ok=True)
