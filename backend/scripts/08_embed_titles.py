"""
Vectorise le titre de chaque texte juridique (legal_document.title_embedding).

Sert à signaler, sous une réponse, les lois et décrets RÉCENTS liés à la
question dont le texte intégral n'est pas en base (ex. un décret fixant le
SMIG en 2026) : leur titre suffit à les retrouver et à prévenir l'utilisateur.
Enregistrement par lots : une relance reprend là où le calcul s'était arrêté.

Usage :
    python scripts/08_embed_titles.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.embeddings import embed_texts, to_pgvector  # noqa: E402

BATCH = 128


def main() -> None:
    start = time.perf_counter()
    with psycopg.connect(settings.conninfo) as conn:
        rows = conn.execute(
            "SELECT id, title FROM legal_document WHERE title_embedding IS NULL ORDER BY publication_date DESC NULLS LAST"
        ).fetchall()
        print(f"{len(rows)} titre(s) à vectoriser avec {settings.embedding_model}", flush=True)
        for offset in range(0, len(rows), BATCH):
            batch = rows[offset:offset + BATCH]
            vectors = embed_texts([title for _, title in batch], batch_size=32)
            with conn.cursor() as cur:
                cur.executemany(
                    "UPDATE legal_document SET title_embedding = %s::vector WHERE id = %s",
                    [(to_pgvector(v), doc_id) for (doc_id, _), v in zip(batch, vectors)],
                )
            conn.commit()
            print(f"  {min(offset + BATCH, len(rows))}/{len(rows)}", flush=True)
    print(f"Terminé en {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
