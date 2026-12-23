"""
Teste la recherche sémantique (F3) : question en français ou en
arabe -> embedding -> recherche vectorielle pgvector (distance
cosinus) -> passages les plus pertinents avec leur référence
(document + article, F7).

C'est la partie « retrieval » du RAG ; la génération de la réponse
par le LLM local (Ollama) sera ajoutée en semaine 4.

Usage :
    python scripts/04_test_recherche_rag.py "préavis de licenciement"
    python scripts/04_test_recherche_rag.py "ما هي مدة العطلة السنوية؟" --k 3
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.embeddings import embed_query, to_pgvector  # noqa: E402


def search(conn: psycopg.Connection, question: str, k: int) -> list[tuple]:
    query_vector = to_pgvector(embed_query(question))
    return conn.execute(
        """
        SELECT d.title,
               a.article_number,
               c.content,
               1 - (c.embedding <=> %(v)s::vector) AS score,
               d.source_url
        FROM legal_chunk c
        JOIN legal_article a ON a.id = c.article_id
        JOIN legal_document d ON d.id = a.document_id
        ORDER BY c.embedding <=> %(v)s::vector
        LIMIT %(k)s
        """,
        {"v": query_vector, "k": k},
    ).fetchall()


def main() -> None:
    # La console Windows n'affiche pas l'arabe en cp1252 par défaut
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", type=str, help="Question en français ou en arabe")
    parser.add_argument("--k", type=int, default=5, help="Nombre de passages à afficher")
    args = parser.parse_args()

    with psycopg.connect(settings.conninfo) as conn:
        start = time.perf_counter()
        results = search(conn, args.question, args.k)
        elapsed_ms = (time.perf_counter() - start) * 1000

    print(f"\nQuestion : {args.question}")
    print(f"{len(results)} passage(s) en {elapsed_ms:.0f} ms\n")
    for rank, (title, article_number, content, score, source_url) in enumerate(results, start=1):
        excerpt = content if len(content) <= 400 else content[:400] + "..."
        print(f"[{rank}] Source : {title} - {article_number}   (score {score:.3f})")
        print(f"    {excerpt}")
        print(f"    {source_url}\n")


if __name__ == "__main__":
    main()
