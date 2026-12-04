"""Retrieval quality evaluation for vector/semantic memory.

Evaluates a retrieval function against a fixed labeled dataset and computes
Precision@K, Recall@K, Mean Reciprocal Rank (MRR), and nDCG@K.
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Sequence
from pydantic import BaseModel, Field


class RetrievalEvalCase(BaseModel):
    """Single labeled query and expected relevant document/chunk IDs."""

    query: str
    relevant_ids: List[str]


class RetrievalEvalReport(BaseModel):
    """Aggregated retrieval quality metrics."""

    k: int
    total_queries: int
    precision_at_k: float
    recall_at_k: float
    mrr: float
    ndcg_at_k: float
    per_query: List[Dict[str, float]] = Field(default_factory=list)


DEFAULT_EVAL_DATASET: List[RetrievalEvalCase] = [
    RetrievalEvalCase(query="Where is the FastAPI backend configured?", relevant_ids=["ui/server.py", "ui/routers"]),
    RetrievalEvalCase(query="How are confirmation tokens validated?", relevant_ids=["core/confirm.py"]),
    RetrievalEvalCase(query="How does VAJRA isolate unsafe file paths?", relevant_ids=["tools/safety.py"]),
    RetrievalEvalCase(query="Where is the multilingual STT engine implemented?", relevant_ids=["voice/stt.py"]),
]


def evaluate_retrieval(
    search_fn: Callable[[str, int], Sequence[str]],
    dataset: Sequence[RetrievalEvalCase] = DEFAULT_EVAL_DATASET,
    k: int = 3,
) -> RetrievalEvalReport:
    """Evaluate `search_fn(query, k) -> List[doc_id]` on `dataset`."""
    if k <= 0:
        raise ValueError("k must be positive.")
    if not dataset:
        return RetrievalEvalReport(k=k, total_queries=0, precision_at_k=0.0, recall_at_k=0.0, mrr=0.0, ndcg_at_k=0.0)

    precisions: List[float] = []
    recalls: List[float] = []
    rrs: List[float] = []
    ndcgs: List[float] = []
    per_query: List[Dict[str, float]] = []

    for case in dataset:
        retrieved = list(search_fn(case.query, k))[:k]
        rel_set = set(case.relevant_ids)

        hits = [1 if doc_id in rel_set else 0 for doc_id in retrieved]
        p_at_k = sum(hits) / float(k)
        r_at_k = sum(hits) / float(len(rel_set)) if rel_set else 0.0

        rr = 0.0
        for rank, hit in enumerate(hits, start=1):
            if hit:
                rr = 1.0 / rank
                break

        dcg = sum(hit / math.log2(rank + 1) for rank, hit in enumerate(hits, start=1))
        ideal_hits = min(len(rel_set), k)
        idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
        ndcg = (dcg / idcg) if idcg > 0 else 0.0

        precisions.append(p_at_k)
        recalls.append(r_at_k)
        rrs.append(rr)
        ndcgs.append(ndcg)
        per_query.append({
            "precision": round(p_at_k, 4),
            "recall": round(r_at_k, 4),
            "rr": round(rr, 4),
            "ndcg": round(ndcg, 4),
        })

    n = float(len(dataset))
    return RetrievalEvalReport(
        k=k,
        total_queries=len(dataset),
        precision_at_k=round(sum(precisions) / n, 4),
        recall_at_k=round(sum(recalls) / n, 4),
        mrr=round(sum(rrs) / n, 4),
        ndcg_at_k=round(sum(ndcgs) / n, 4),
        per_query=per_query,
    )
