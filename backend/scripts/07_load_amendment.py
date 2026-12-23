"""
Charge un texte modificatif (produit par 01d_extract_jort_amendment.py et
relu) : nouvelles versions des articles du code concerné, texte du texte
modificatif, liens « modifie » (logique : app/services/amendments.py).

Les nouveaux articles sont ensuite indexés (03_chunk_and_embed.py).

Usage :
    python scripts/07_load_amendment.py data/raw/amendments/loi_2025_9.json
    python scripts/07_load_amendment.py            # tous les fichiers de data/raw/amendments
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.amendments import apply_amendment  # noqa: E402

AMENDMENTS_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "amendments"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()

    # Ordre chronologique : une modification de 2025 s'applique après une de 2022.
    files = args.files or sorted(AMENDMENTS_DIR.glob("*.json"))
    amendments = sorted((json.loads(f.read_text(encoding="utf-8")) for f in files), key=lambda d: d["in_force_from"])
    with psycopg.connect(settings.conninfo) as conn:
        for data in amendments:
            report = apply_amendment(conn, data)
            conn.commit()
            print(f"{data['reference_number']} (en vigueur le {data['in_force_from']}) : "
                  f"{report['law_articles']} article(s) du texte ; code : {report['replaced']} remplacé(s), "
                  f"{report['added']} ajouté(s), {report['unchanged']} déjà à jour, {report['notes']} note(s), "
                  f"{report['translations']} traduction(s) mise(s) à jour.")
    print("Indexer ensuite les nouveaux articles : python scripts/03_chunk_and_embed.py")


if __name__ == "__main__":
    main()
