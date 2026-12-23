"""
Chargement des documents juridiques dans legal_document / legal_article.

Utilisé par scripts/02_load_into_db.py et par l'import d'administration
(F1 : « importer des documents, renseigner leurs métadonnées, leur
langue, leur type et leur domaine »).

Un document est identifié par son source_url (contrainte d'unicité) :
recharger un document met ses métadonnées à jour au lieu de le dupliquer.
"""

from __future__ import annotations

import re

import psycopg

from app.services.text_cleaning import clean_text

UPSERT_DOCUMENT = """
    INSERT INTO legal_document
        (title, document_type, reference_number, publication_date, language, domain, source_url)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (source_url) DO UPDATE SET
        title = EXCLUDED.title,
        document_type = EXCLUDED.document_type,
        reference_number = EXCLUDED.reference_number,
        publication_date = EXCLUDED.publication_date,
        language = EXCLUDED.language,
        domain = EXCLUDED.domain
"""


def clean_article_number(raw: str) -> str:
    """Nettoie un numéro d'article issu d'un ancien scraping :
    "Article 2⋯" -> "Article 2", "Article 12Abrogé⋯" -> "Article 12 (abrogé)"."""
    number = raw.replace("⋯", "").strip()
    return re.sub(r"\s*Abrogé$", " (abrogé)", number)


def load_text_document(conn: psycopg.Connection, data: dict, replace: bool = False) -> tuple[int, str]:
    """Document + articles. Renvoie (id du document, message)."""
    document_id = conn.execute(
        UPSERT_DOCUMENT + " RETURNING id",
        (
            data["document_title"],
            data["document_type"],
            data.get("reference_number"),
            data.get("publication_date"),
            data["language"],
            data.get("domain"),
            data["source_url"],
        ),
    ).fetchone()[0]

    existing = conn.execute("SELECT count(*) FROM legal_article WHERE document_id = %s", (document_id,)).fetchone()[0]
    if existing and not replace:
        return document_id, f"'{data['document_title']}' (id={document_id}) : {existing} article(s) déjà présents, conservés"
    if existing:
        # ON DELETE CASCADE : les chunks de ces articles sont supprimés aussi.
        conn.execute("DELETE FROM legal_article WHERE document_id = %s", (document_id,))

    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO legal_article (document_id, article_number, content) VALUES (%s, %s, %s)",
            [(document_id, clean_article_number(a["article_number"]), clean_text(a["content"])) for a in data["articles"]],
        )
    action = "remplacés" if existing else "chargés"
    return document_id, f"'{data['document_title']}' (id={document_id}) : {len(data['articles'])} article(s) {action}"


def load_metadata(conn: psycopg.Connection, data: dict) -> str:
    """Liste de documents sans texte (métadonnées seules)."""
    rows = [
        (
            d["title"],
            d["document_type"],
            d.get("reference_number"),
            d.get("publication_date"),
            data.get("language", "fr"),
            d.get("domain"),
            d["source_url"],
        )
        for d in data["documents"]
    ]
    with conn.cursor() as cur:
        cur.executemany(UPSERT_DOCUMENT, rows)
    return f"{len(rows)} document(s) (métadonnées) chargés ou mis à jour"
