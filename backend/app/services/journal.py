"""
Journalisation de chaque requête dans evaluation_log (F8, et
traçabilité de la section 11) : question, langue, moteur, passages
retrouvés, SQL généré, résultat, réponse, temps, erreur.

Le journal utilise sa propre connexion et son propre commit : une
erreur dans le traitement de la question est elle aussi enregistrée.
"""

from __future__ import annotations

import logging

import psycopg
from psycopg.types.json import Jsonb

from app.core.config import settings

logger = logging.getLogger(__name__)


def log_interaction(
    *,
    question: str,
    question_language: str,
    engine_used: str,
    retrieved_chunk_ids: list[int] | None = None,
    generated_sql: str | None = None,
    sql_result: dict | list | None = None,
    final_answer: str | None = None,
    response_time_ms: int | None = None,
    error: str | None = None,
) -> int | None:
    try:
        with psycopg.connect(settings.conninfo) as conn:
            row = conn.execute(
                """
                INSERT INTO evaluation_log (question, question_language, engine_used, retrieved_chunk_ids,
                    generated_sql, sql_result, final_answer, response_time_ms, error)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    question, question_language, engine_used, retrieved_chunk_ids, generated_sql,
                    Jsonb(sql_result) if sql_result is not None else None,
                    final_answer, response_time_ms, error,
                ),
            ).fetchone()
            conn.commit()
            return row[0]
    except psycopg.Error as exc:
        # Le journal ne doit jamais faire échouer la réponse à l'utilisateur.
        logger.error("Échec de journalisation : %s", exc)
        return None
