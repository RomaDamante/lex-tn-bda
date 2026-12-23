"""
Administration (acteur « Administrateur », section 5.2, et F1) :
état du corpus, import de documents, lancement et suivi de
l'indexation, journaux d'utilisation et d'erreurs.

Tous les endpoints exigent une session administrateur valide
(en-tête « Authorization: Bearer <jeton> », cf. app/api/auth.py).
"""

from __future__ import annotations

import threading
import time

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from psycopg.rows import dict_row

from app.api.deps import get_conn, require_admin
from app.api.schemas import DocumentImport, IndexIn
from app.core.config import settings
from app.services import llm
from app.services.corpus import load_text_document
from app.services.indexing import index_pending

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])

# État de la dernière indexation lancée depuis l'API (un seul job à la fois)
_index_lock = threading.Lock()
_index_status: dict = {"state": "idle"}


def _run_indexing(reset: bool, document_id: int | None) -> None:
    if not _index_lock.acquire(blocking=False):
        return
    try:
        _index_status.update(state="running", started_at=time.time(), done=0, total=None, error=None, report=None)

        def progress(done: int, total: int) -> None:
            _index_status.update(done=done, total=total)

        with psycopg.connect(settings.conninfo) as conn:
            report = index_pending(conn, reset=reset, document_id=document_id, progress=progress)
        _index_status.update(state="finished", report=report.__dict__, finished_at=time.time())
    except Exception as exc:  # l'erreur est rapportée à l'administrateur
        _index_status.update(state="failed", error=str(exc), finished_at=time.time())
    finally:
        _index_lock.release()


@router.get("/stats")
def stats(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    cursor = conn.cursor(row_factory=dict_row)
    corpus = cursor.execute(
        """
        SELECT d.document_type, d.language, count(DISTINCT d.id) AS documents, count(a.id) AS articles
        FROM legal_document d LEFT JOIN legal_article a ON a.document_id = d.id
        GROUP BY d.document_type, d.language ORDER BY documents DESC
        """
    ).fetchall()
    totals = cursor.execute(
        """
        SELECT (SELECT count(*) FROM legal_document) AS documents,
               (SELECT count(*) FROM legal_article) AS articles,
               (SELECT count(*) FROM legal_chunk) AS chunks,
               (SELECT count(*) FROM legal_chunk WHERE embedding IS NULL) AS chunks_without_embedding,
               (SELECT count(*) FROM legal_article a WHERE a.article_number NOT LIKE '%%(abrogé)'
                  AND NOT EXISTS (SELECT 1 FROM legal_chunk c WHERE c.article_id = a.id)) AS articles_to_index,
               (SELECT count(*) FROM legal_reference) AS references,
               (SELECT count(*) FROM evaluation_log) AS logged_queries,
               (SELECT count(*) FROM evaluation_log WHERE error IS NOT NULL) AS logged_errors
        """
    ).fetchone()
    engines = cursor.execute(
        """
        SELECT engine_used, count(*) AS queries,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY response_time_ms))::int AS median_ms,
               count(*) FILTER (WHERE error IS NOT NULL) AS errors
        FROM evaluation_log GROUP BY engine_used
        """
    ).fetchall()
    # Activité des 14 derniers jours (tableau de bord)
    daily = cursor.execute(
        """
        SELECT d::date AS day, count(l.id) AS questions, count(l.id) FILTER (WHERE l.error IS NOT NULL) AS errors
        FROM generate_series(current_date - 13, current_date, interval '1 day') AS d
        LEFT JOIN evaluation_log l ON l.created_at::date = d::date
        GROUP BY d ORDER BY d
        """
    ).fetchall()
    recent = cursor.execute(
        """
        SELECT id, created_at, question, question_language, engine_used, response_time_ms, error IS NOT NULL AS failed
        FROM evaluation_log ORDER BY id DESC LIMIT 8
        """
    ).fetchall()
    return {
        "totals": totals,
        "corpus": corpus,
        "engines": engines,
        "daily": daily,
        "recent": recent,
        "indexing": _index_status,
        "models": {"embedding": settings.embedding_model, "reranker": settings.reranker_model, **llm.status()},
    }


@router.get("/logs")
def logs(
    limit: int = Query(default=50, ge=1, le=500),
    engine: str | None = None,
    errors_only: bool = False,
    conn: psycopg.Connection = Depends(get_conn),
) -> list[dict]:
    conditions, params = ["true"], {"limit": limit}
    if engine:
        conditions.append("engine_used = %(engine)s")
        params["engine"] = engine
    if errors_only:
        conditions.append("error IS NOT NULL")
    return conn.cursor(row_factory=dict_row).execute(
        f"SELECT * FROM evaluation_log WHERE {' AND '.join(conditions)} ORDER BY id DESC LIMIT %(limit)s",
        params,
    ).fetchall()


@router.post("/documents")
def import_document(body: DocumentImport, background: BackgroundTasks,
                    conn: psycopg.Connection = Depends(get_conn)) -> dict:
    data = body.model_dump(exclude={"replace", "index"})
    data["publication_date"] = body.publication_date.isoformat() if body.publication_date else None
    document_id, message = load_text_document(conn, data, replace=body.replace)
    conn.commit()
    if body.index:
        background.add_task(_run_indexing, False, document_id)
    return {"document_id": document_id, "message": message, "indexing": body.index}


@router.delete("/documents/{document_id}")
def delete_document(document_id: int, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    deleted = conn.execute("DELETE FROM legal_document WHERE id = %s RETURNING title", (document_id,)).fetchone()
    if deleted is None:
        raise HTTPException(404, "Document introuvable.")
    conn.commit()
    return {"deleted": document_id, "title": deleted[0]}


@router.post("/index")
def start_indexing(body: IndexIn, background: BackgroundTasks) -> dict:
    if _index_lock.locked():
        raise HTTPException(409, "Une indexation est déjà en cours.")
    background.add_task(_run_indexing, body.reset, body.document_id)
    return {"started": True}


@router.get("/index")
def indexing_status() -> dict:
    return _index_status
