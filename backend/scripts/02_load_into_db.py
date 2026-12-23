"""
Charge les fichiers JSON produits par les scripts 01* dans PostgreSQL
(tables legal_document / legal_article).

Deux formats sont reconnus :
- texte avec articles (01_scrape_codes.py, 01b_scrape_constitution.py) :
  {"document_title", "document_type", ..., "articles": [...]}
- métadonnées seules (01c_scrape_metadata.py) :
  {"documents": [{"title", "document_type", ...}, ...]}

Le chargement est rejouable (logique dans app/services/corpus.py) : un
document est identifié par son source_url et ses métadonnées sont mises
à jour. Les articles d'un document déjà chargé ne sont remplacés
qu'avec --replace (ce qui supprime aussi ses chunks : relancer ensuite
03_chunk_and_embed.py).

Usage :
    python scripts/02_load_into_db.py                       # tout data/raw
    python scripts/02_load_into_db.py data/raw/codes/travail.json --replace
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.corpus import load_metadata, load_text_document  # noqa: E402

RAW_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw"
DEFAULT_FILES = [
    *sorted((RAW_DIR / "codes").glob("*.json")),
    RAW_DIR / "constitution_fr.json",
    RAW_DIR / "constitution_ar.json",
    RAW_DIR / "metadata" / "documents_lois_tn.json",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("json_files", nargs="*", type=Path, help="Fichiers JSON (par défaut : tout data/raw)")
    parser.add_argument("--replace", action="store_true", help="Remplacer les articles des documents déjà chargés.")
    args = parser.parse_args()

    files = args.json_files or [f for f in DEFAULT_FILES if f.exists() and not f.stem.endswith("_apercu")]
    missing = [f for f in files if not f.exists()]
    if missing:
        sys.exit(f"Fichier(s) introuvable(s) : {', '.join(map(str, missing))}")
    if not files:
        sys.exit("Aucun fichier à charger : lancez d'abord les scripts 01*.")

    with psycopg.connect(settings.conninfo) as conn:
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            if "articles" in data:
                print(load_text_document(conn, data, args.replace)[1])
            elif "documents" in data:
                print(load_metadata(conn, data))
            else:
                sys.exit(f"Format non reconnu : {path}")
        conn.commit()

        documents = conn.execute("SELECT count(*) FROM legal_document").fetchone()[0]
        articles = conn.execute("SELECT count(*) FROM legal_article").fetchone()[0]
    print(f"Total en base : {documents} document(s), {articles} article(s).")


if __name__ == "__main__":
    main()
