"""
Découpe les articles (legal_article) en chunks, calcule leurs
embeddings (bge-m3) et les insère dans legal_chunk -- semaine 3 du
planning (recherche sémantique bilingue, F3).

La logique est dans app/services/indexing.py (partagée avec
l'administration, F1) :
- articles longs découpés avec chevauchement, courts = un seul chunk ;
- articles abrogés non indexés ;
- enregistrement par lots : une relance reprend là où l'indexation
  s'était arrêtée (seuls les articles sans chunks sont traités).

Usage :
    python scripts/03_chunk_and_embed.py            # articles non indexés
    python scripts/03_chunk_and_embed.py --reset    # tout réindexer
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.indexing import CHUNK_OVERLAP, CHUNK_SIZE, index_pending, make_splitter  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="Supprimer tous les chunks et tout réindexer.")
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE, help="Taille max d'un chunk (caractères).")
    parser.add_argument("--overlap", type=int, default=CHUNK_OVERLAP, help="Chevauchement entre chunks (caractères).")
    args = parser.parse_args()

    print(f"Indexation avec {settings.embedding_model} (CPU)...")
    with psycopg.connect(settings.conninfo) as conn:
        report = index_pending(
            conn,
            reset=args.reset,
            splitter=make_splitter(args.chunk_size, args.overlap),
            progress=lambda done, total: print(f"  {done}/{total} articles", flush=True),
        )

    if not report.articles:
        print("Aucun nouvel article à indexer.")
    print(f"{report.articles} article(s) -> {report.chunks} chunk(s) en {report.seconds:.0f} s. "
          f"Total dans legal_chunk : {report.total_chunks}")


if __name__ == "__main__":
    main()
