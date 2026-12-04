"""Multilingual Speech-to-Text (STT) quality benchmark for Project JARVIS (VAJRA).

Defines measurable WER/CER quality targets across English, Hindi, Marathi, and
code-mixed speech under clean, noisy, and accented conditions.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence
from pydantic import BaseModel, Field


class STTSample(BaseModel):
    """A single labeled speech recognition evaluation sample."""

    sample_id: str
    language: str = Field(description="en | hi | mr | mixed")
    condition: str = Field(default="clean", description="clean | noisy | accented")
    reference_text: str
    audio_path: Optional[str] = None


class STTQualityTarget(BaseModel):
    """Target Word Error Rate (WER) threshold for a language/condition slice."""

    language: str
    max_wer: float = Field(ge=0.0, le=1.0)
    max_cer: float = Field(ge=0.0, le=1.0)


STT_QUALITY_TARGETS: Dict[str, STTQualityTarget] = {
    "en": STTQualityTarget(language="en", max_wer=0.15, max_cer=0.08),
    "hi": STTQualityTarget(language="hi", max_wer=0.25, max_cer=0.12),
    "mr": STTQualityTarget(language="mr", max_wer=0.25, max_cer=0.12),
    "mixed": STTQualityTarget(language="mixed", max_wer=0.30, max_cer=0.15),
}


DEFAULT_MULTILINGUAL_CORPUS: List[STTSample] = [
    STTSample(sample_id="en_clean_1", language="en", condition="clean", reference_text="open notepad and check system status"),
    STTSample(sample_id="en_noisy_1", language="en", condition="noisy", reference_text="what is the weather in mumbai today"),
    STTSample(sample_id="en_accent_1", language="en", condition="accented", reference_text="search python asyncio documentation"),
    STTSample(sample_id="hi_clean_1", language="hi", condition="clean", reference_text="आज का मौसम कैसा है"),
    STTSample(sample_id="hi_noisy_1", language="hi", condition="noisy", reference_text="मेरा नोटपैड खोलो और समय बताओ"),
    STTSample(sample_id="mr_clean_1", language="mr", condition="clean", reference_text="वेळ काय झाली आहे"),
    STTSample(sample_id="mr_accent_1", language="mr", condition="accented", reference_text="माझी फाइल उघडा आणि बॅटरी तपासा"),
    STTSample(sample_id="mixed_1", language="mixed", condition="noisy", reference_text="vajra मेरी latest pdf report open करो"),
]


def _levenshtein(seq_a: Sequence[str], seq_b: Sequence[str]) -> int:
    """Compute edit distance between two token/character sequences."""
    n, m = len(seq_a), len(seq_b)
    if n == 0:
        return m
    if m == 0:
        return n
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            cost = 0 if seq_a[i - 1] == seq_b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[m]


def compute_wer(reference: str, hypothesis: str) -> float:
    """Compute Word Error Rate (WER)."""
    ref_words = reference.strip().lower().split()
    hyp_words = hypothesis.strip().lower().split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return round(_levenshtein(ref_words, hyp_words) / float(len(ref_words)), 4)


def compute_cer(reference: str, hypothesis: str) -> float:
    """Compute Character Error Rate (CER)."""
    ref_chars = list(reference.strip().lower())
    hyp_chars = list(hypothesis.strip().lower())
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0
    return round(_levenshtein(ref_chars, hyp_chars) / float(len(ref_chars)), 4)


class STTBenchmarkReport(BaseModel):
    """Aggregated multilingual STT benchmark report."""

    total_samples: int
    overall_wer: float
    overall_cer: float
    by_language: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    by_condition: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    targets_met: bool


def evaluate_stt_benchmark(
    transcribe_fn: Callable[[STTSample], str],
    samples: Sequence[STTSample] = DEFAULT_MULTILINGUAL_CORPUS,
    targets: Dict[str, STTQualityTarget] = STT_QUALITY_TARGETS,
) -> STTBenchmarkReport:
    """Run `transcribe_fn(sample)` over `samples` and check quality targets."""
    if not samples:
        return STTBenchmarkReport(total_samples=0, overall_wer=0.0, overall_cer=0.0, targets_met=True)

    wers: List[float] = []
    cers: List[float] = []
    lang_buckets: Dict[str, List[tuple[float, float]]] = {}
    cond_buckets: Dict[str, List[tuple[float, float]]] = {}

    for sample in samples:
        hyp = transcribe_fn(sample)
        w = compute_wer(sample.reference_text, hyp)
        c = compute_cer(sample.reference_text, hyp)
        wers.append(w)
        cers.append(c)
        lang_buckets.setdefault(sample.language, []).append((w, c))
        cond_buckets.setdefault(sample.condition, []).append((w, c))

    by_lang: Dict[str, Dict[str, float]] = {}
    targets_met = True
    for lang, vals in lang_buckets.items():
        avg_w = round(sum(x[0] for x in vals) / len(vals), 4)
        avg_c = round(sum(x[1] for x in vals) / len(vals), 4)
        tgt = targets.get(lang)
        passed = True if not tgt else (avg_w <= tgt.max_wer and avg_c <= tgt.max_cer)
        if not passed:
            targets_met = False
        by_lang[lang] = {"wer": avg_w, "cer": avg_c, "passed": float(passed)}

    by_cond = {
        cond: {
            "wer": round(sum(x[0] for x in vals) / len(vals), 4),
            "cer": round(sum(x[1] for x in vals) / len(vals), 4),
        }
        for cond, vals in cond_buckets.items()
    }

    return STTBenchmarkReport(
        total_samples=len(samples),
        overall_wer=round(sum(wers) / len(wers), 4),
        overall_cer=round(sum(cers) / len(cers), 4),
        by_language=by_lang,
        by_condition=by_cond,
        targets_met=targets_met,
    )
