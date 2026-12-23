"""
Interrogation en langage naturel :
- POST /api/ask : AI Router -> RAG (F4) ou Text-to-SQL (F5), réponse complète ;
- POST /api/ask/stream : même chose en affichage progressif (NDJSON : articles
  trouvés tout de suite, puis réponse mot à mot, puis réponse vérifiée) ;
- POST /api/rag et /api/sql : un moteur précis (tests, évaluation) ;
- POST /api/route : décision du routeur seule (traçabilité).

Une question identique déjà posée est servie depuis la mémoire des réponses
(services/answer_cache.py), tant que le corpus n'a pas changé.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.api.deps import get_conn
from app.api.schemas import AskIn
from app.core.config import settings
from app.services import answer_cache, rag, router as ai_router, text_to_sql
from app.services.journal import log_interaction
from app.services.llm import LLMUnavailableError

router = APIRouter(prefix="/api")


def _decide(body: AskIn) -> ai_router.RouteDecision:
    if body.engine == "auto":
        return ai_router.route(body.question)
    return ai_router.RouteDecision(body.engine, "user", "moteur choisi par l'utilisateur")


def _cache_key(conn: psycopg.Connection, body: AskIn, engine: str) -> str:
    return answer_cache.make_key(
        conn, body.question, engine=engine, language=body.answer_language, k=body.k, mode=body.mode,
        filters=body.filters.model_dump() if body.filters else None,
    )


def _from_cache(key: str, body: AskIn) -> dict | None:
    """Réponse mémorisée, journalisée comme une nouvelle interrogation (traçabilité F8)."""
    result = answer_cache.get(key)
    if result is None:
        return None
    result["cached"] = True
    result["timings_ms"] = {"total": 0}
    result["log_id"] = log_interaction(
        question=body.question, question_language=result.get("question_language", "fr"),
        engine_used=result.get("engine", "rag"), final_answer=result.get("answer"),
        generated_sql=result.get("sql"), response_time_ms=0,
    )
    return result


def _run(conn: psycopg.Connection, body: AskIn, engine: str) -> dict:
    try:
        if engine == "text_to_sql":
            return text_to_sql.answer_question(conn, body.question, body.answer_language).to_dict()
        filters = body.filters.to_filters() if body.filters else None
        return rag.answer_question(conn, body.question, body.answer_language, filters, body.k, body.mode).to_dict()
    except LLMUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/ask")
def ask(body: AskIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    decision = _decide(body)
    key = _cache_key(conn, body, decision.engine)
    result = _from_cache(key, body)
    if result is None:
        result = _run(conn, body, decision.engine)
        answer_cache.put(key, result)
    result["route"] = decision.to_dict()
    return result


def _stream(body: AskIn) -> Iterator[str]:
    def line(event: dict) -> str:
        return json.dumps(event, ensure_ascii=False, default=str) + "\n"

    # La connexion est ouverte ici : celle des dépendances FastAPI serait déjà fermée
    # pendant l'envoi d'une réponse en flux.
    with psycopg.connect(settings.conninfo) as conn:
        decision = _decide(body)
        key = _cache_key(conn, body, decision.engine)
        cached = _from_cache(key, body)
        if cached is not None:
            yield line({"type": "final", "result": {**cached, "route": decision.to_dict()}})
            return
        if decision.engine == "text_to_sql":
            try:
                result = text_to_sql.answer_question(conn, body.question, body.answer_language).to_dict()
            except LLMUnavailableError as exc:
                yield line({"type": "error", "message": str(exc)})
                return
            answer_cache.put(key, result)
            yield line({"type": "final", "result": {**result, "route": decision.to_dict()}})
            return
        yield line({"type": "route", "route": decision.to_dict()})
        filters = body.filters.to_filters() if body.filters else None
        for event in rag.stream_answer(conn, body.question, body.answer_language, filters, body.k, body.mode):
            if event["type"] == "final":
                answer_cache.put(key, event["result"])
                event = {"type": "final", "result": {**event["result"], "route": decision.to_dict()}}
            yield line(event)


@router.post("/ask/stream")
def ask_stream(body: AskIn) -> StreamingResponse:
    return StreamingResponse(_stream(body), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/rag")
def ask_rag(body: AskIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _run(conn, body, "rag")


@router.post("/sql")
def ask_sql(body: AskIn, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    return _run(conn, body, "text_to_sql")


@router.post("/route")
def route_only(body: AskIn) -> dict:
    return ai_router.route(body.question).to_dict()
