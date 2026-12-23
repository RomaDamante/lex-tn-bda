"""
Recherche de passages : classique par mots-clés (F2), sémantique
bilingue (F3) et hybride avec reranking (F9).
"""

from __future__ import annotations

import time
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, Query

from app.api.deps import get_conn
from app.api.schemas import FiltersIn, Language, SearchMode
from app.services.language import detect_language
from app.services.retrieval import search

router = APIRouter(prefix="/api")


@router.get("/search")
def search_passages(
    q: str = Query(min_length=1, max_length=500, description="Mots-clés ou question, en français ou en arabe"),
    mode: SearchMode = "semantic",
    k: int = Query(default=10, ge=1, le=50),
    rerank: bool = True,
    document_type: str | None = None,
    domain: str | None = None,
    language: Language | None = None,
    document_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    filters = FiltersIn(document_type=document_type, domain=domain, language=language,
                        document_id=document_id, date_from=date_from, date_to=date_to).to_filters()
    start = time.perf_counter()
    results = search(conn, q, mode=mode, k=k, filters=filters, rerank=rerank)
    return {
        "query": q,
        "query_language": detect_language(q),
        "mode": mode,
        "count": len(results),
        "time_ms": int((time.perf_counter() - start) * 1000),
        "results": [r.to_dict() for r in results],
    }
