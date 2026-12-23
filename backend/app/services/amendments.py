"""
Application d'un texte modificatif à un code (versions d'articles).

Pour chaque article remplacé ou ajouté par le texte :
- la version en vigueur du code est close (valid_to = date d'entrée en vigueur) ;
- la nouvelle version est insérée (valid_from = même date, valid_to NULL),
  liée au texte modificatif (amended_by_document_id) et à l'ancienne
  version (previous_version_id).
Les anciennes versions restent en base pour l'historique ; la recherche
n'utilise que les versions en vigueur (valid_to IS NULL).

Le texte modificatif lui-même (ses articles) est rangé dans sa fiche déjà
présente en base (métadonnées lois.tn), et les liens « modifie » sont créés.
Une traduction française indicative (« content_fr ») peut accompagner chaque
article arabe : elle est rangée dans translation_fr.
Rejouable : un second chargement ne duplique rien ; une traduction modifiée
est mise à jour et l'article est réindexé (relancer 03_chunk_and_embed.py).
"""

from __future__ import annotations

import psycopg

from app.services.text_cleaning import clean_text


def _document_id(conn: psycopg.Connection, source_url: str) -> int:
    row = conn.execute("SELECT id FROM legal_document WHERE source_url = %s", (source_url,)).fetchone()
    if row is None:
        raise ValueError(f"Document introuvable en base : {source_url}")
    return row[0]


# Articles transitoires d'une loi (« transitional »: true dans le JSON) : ils règlent le sort
# des situations antérieures (contrats en cours...) et ne disent pas la règle actuelle.
TRANSITIONAL_NOTE = "disposition transitoire : situations antérieures à l'entrée en vigueur ({date})"


PARAGRAPHS = {"الأولى": "premier", "الثانية": "deuxième", "الثالثة": "troisième", "الرابعة": "quatrième"}


def paragraph_note(paragraph: str | None, reference: str) -> str | None:
    """« الفقرة الأولى » -> « Premier alinéa remplacé par la Loi n° 2025-9 » (le reste de l'article
    est inchangé : le texte affiché est celui du nouvel alinéa)."""
    if not paragraph:
        return None
    ordinal = next((fr for ar, fr in PARAGRAPHS.items() if ar in paragraph), None)
    label = f"{ordinal.capitalize()} alinéa" if ordinal else paragraph
    return f"{label} remplacé par la {reference} (le texte ci-dessus est le nouvel alinéa)"


def _translation(article: dict) -> str | None:
    text = article.get("content_fr")
    return clean_text(text).strip() or None if text else None


def apply_amendment(conn: psycopg.Connection, data: dict) -> dict:
    law_id = _document_id(conn, data["metadata_url"])
    code_id = _document_id(conn, data["code_url"])
    in_force = data["in_force_from"]
    report = {"law_id": law_id, "code_id": code_id, "law_articles": 0, "replaced": 0, "added": 0, "unchanged": 0,
              "notes": 0, "translations": 0}

    # 1. Texte du texte modificatif (remplacé à chaque chargement)
    conn.execute("DELETE FROM legal_article WHERE document_id = %s", (law_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO legal_article (document_id, article_number, content, language, valid_from, translation_fr, note) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [(law_id, a["article_number"], clean_text(a["content"]), data["language"], in_force, _translation(a),
              TRANSITIONAL_NOTE.format(date=in_force) if a.get("transitional") else None)
             for a in data["articles"]],
        )
    report["law_articles"] = len(data["articles"])

    # 2. Nouvelles versions des articles du code
    for article in data["code_articles"]:
        number = article["article_number"]
        content = clean_text(article["content"])
        translation = _translation(article)
        note = paragraph_note(article.get("paragraph"), data["reference_number"])
        existing = conn.execute(
            """
            SELECT id, content, amended_by_document_id, translation_fr, note FROM legal_article
            WHERE document_id = %s AND valid_to IS NULL
              AND (article_number = %s OR article_number = %s || ' (abrogé)')
            """,
            (code_id, number, number),
        ).fetchone()
        if existing and existing[2] == law_id and existing[1] == content:
            if existing[4] != note:
                conn.execute("UPDATE legal_article SET note = %s WHERE id = %s", (note, existing[0]))
            if existing[3] != translation:    # traduction ajoutée ou corrigée : mise à jour + réindexation
                conn.execute("UPDATE legal_article SET translation_fr = %s WHERE id = %s", (translation, existing[0]))
                conn.execute("DELETE FROM legal_chunk WHERE article_id = %s", (existing[0],))
                report["translations"] += 1
            else:
                report["unchanged"] += 1      # déjà appliqué lors d'un précédent chargement
            continue
        previous_id = None
        if existing:
            previous_id = existing[0]
            conn.execute("UPDATE legal_article SET valid_to = %s WHERE id = %s", (in_force, previous_id))
            report["replaced"] += 1
        else:
            report["added"] += 1
        conn.execute(
            """
            INSERT INTO legal_article (document_id, article_number, content, language, valid_from,
                                       amended_by_document_id, previous_version_id, note, translation_fr)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (code_id, number, content, data["language"], in_force, law_id, previous_id, note, translation),
        )

    # 3. Modifications partielles (sans nouvelle version du texte)
    for amendment in data.get("partial_amendments", []):
        updated = conn.execute(
            """
            UPDATE legal_article SET note = %s, amended_by_document_id = %s
            WHERE document_id = %s AND valid_to IS NULL AND article_number = %s
            """,
            (amendment["note_fr"], law_id, code_id, amendment["article_number"]),
        ).rowcount
        report["notes"] += updated

    # 4. Lien « modifie » entre le texte et le code
    conn.execute(
        "INSERT INTO legal_reference (source_document_id, target_document_id, reference_type) "
        "VALUES (%s, %s, 'modifie') ON CONFLICT DO NOTHING",
        (law_id, code_id),
    )
    return report
