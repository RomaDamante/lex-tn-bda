"""
Indexation des articles : découpage en chunks + embeddings -> legal_chunk.

Utilisé par scripts/03_chunk_and_embed.py et par l'administration (F1 :
« lancer ou contrôler l'indexation »).

- Les articles abrogés ne sont pas indexés (aucun contenu exploitable).
- Le texte vectorisé est préfixé par « <document> - <article> » pour
  donner son contexte au passage ; content garde le texte brut.
- Traitement par lots, chaque lot étant enregistré (commit) : une
  interruption ne perd pas le travail fait, et une relance ne traite que
  les articles qui n'ont pas encore de chunks.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import psycopg
from langchain_text_splitters import RecursiveCharacterTextSplitter
from psycopg.types.json import Jsonb

from app.core.config import settings
from app.services.embeddings import embed_texts, to_pgvector

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
BATCH_ARTICLES = 50


@dataclass
class IndexingReport:
    articles: int = 0
    chunks: int = 0
    seconds: float = 0.0
    total_chunks: int = 0


def make_splitter(chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        # Paragraphes, puis ponctuation française et arabe (؛ ،)
        separators=["\n\n", "\n", "; ", "؛ ", ". ", ", ", "، ", " ", ""],
    )


def pending_articles(conn: psycopg.Connection, document_id: int | None = None) -> list[tuple]:
    query = """
        SELECT a.id, a.article_number, a.content, d.title, COALESCE(a.language, d.language), d.source_url, d.id,
               m.title AS amended_by_title, a.translation_fr
        FROM legal_article a
        JOIN legal_document d ON d.id = a.document_id
        LEFT JOIN legal_document m ON m.id = a.amended_by_document_id
        WHERE a.article_number NOT LIKE '%%(abrogé)'
          AND NOT EXISTS (SELECT 1 FROM legal_chunk c WHERE c.article_id = a.id)
    """
    params: tuple = ()
    if document_id is not None:
        query += " AND d.id = %s"
        params = (document_id,)
    return conn.execute(query + " ORDER BY a.id", params).fetchall()


def build_chunks(articles: list[tuple], splitter: RecursiveCharacterTextSplitter) -> list[dict]:
    rows = []
    for article_id, article_number, content, doc_title, language, source_url, doc_id, *extra in articles:
        # Version issue d'une loi modificative : le titre officiel de cette loi
        # (exact, souvent en français) aide à retrouver un article rédigé en arabe.
        amended_by_title = extra[0] if extra else None
        translation = extra[1] if len(extra) > 1 else None
        context = f"{doc_title} - {article_number}" + (f" ({amended_by_title})" if amended_by_title else "")
        texts = [(content, language, False)]
        # Traduction indicative d'un article arabe : passages français supplémentaires,
        # pour qu'une question en français retrouve l'article (le texte affiché reste l'officiel).
        if translation and language == "ar":
            texts.append((translation, "fr", True))
        for text, text_language, is_translation in texts:
            pieces = splitter.split_text(text)
            for index, piece in enumerate(pieces):
                metadata = {
                    "document_id": doc_id,
                    "document_title": doc_title,
                    "article_number": article_number,
                    "chunk_index": index,
                    "chunk_count": len(pieces),
                    "source_url": source_url,
                    "embedding_model": settings.embedding_model,
                }
                if is_translation:
                    metadata["translation"] = True
                rows.append(
                    {
                        "article_id": article_id,
                        "content": piece,
                        "language": text_language,
                        "text_to_embed": f"{context} : {piece}",
                        "metadata": metadata,
                    }
                )
    return rows


def index_pending(
    conn: psycopg.Connection,
    reset: bool = False,
    document_id: int | None = None,
    splitter: RecursiveCharacterTextSplitter | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> IndexingReport:
    """Indexe les articles sans chunks. progress(articles_faits, total)."""
    start = time.perf_counter()
    splitter = splitter or make_splitter()
    if reset:
        conn.execute("TRUNCATE legal_chunk")
        conn.commit()

    articles = pending_articles(conn, document_id)
    report = IndexingReport(articles=len(articles))
    for offset in range(0, len(articles), BATCH_ARTICLES):
        batch = articles[offset:offset + BATCH_ARTICLES]
        rows = build_chunks(batch, splitter)
        vectors = embed_texts([r["text_to_embed"] for r in rows])
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO legal_chunk (article_id, content, language, embedding, metadata) "
                "VALUES (%s, %s, %s, %s::vector, %s)",
                [(r["article_id"], r["content"], r["language"], to_pgvector(v), Jsonb(r["metadata"]))
                 for r, v in zip(rows, vectors)],
            )
        conn.commit()
        report.chunks += len(rows)
        if progress:
            progress(min(offset + BATCH_ARTICLES, len(articles)), len(articles))

    if report.chunks:
        vacuum_chunks()
    report.seconds = round(time.perf_counter() - start, 1)
    report.total_chunks = conn.execute("SELECT count(*) FROM legal_chunk").fetchone()[0]
    return report


def vacuum_chunks() -> None:
    """Nettoie les passages supprimés (réindexation, nouvelles versions) et met à jour
    les statistiques. Sans cela, les entrées mortes de l'index HNSW dégradaient la
    recherche (constaté le 15/12/2026 : 547 lignes mortes, articles de la Constitution
    manqués). VACUUM ne peut pas s'exécuter dans une transaction : connexion dédiée."""
    with psycopg.connect(settings.conninfo, autocommit=True) as conn:
        conn.execute("VACUUM (ANALYZE) legal_chunk")
