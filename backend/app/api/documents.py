"""
Consultation du corpus -- recherche classique (F2) par numéro de texte,
type, domaine, date, langue ou numéro d'article, et accès au passage
cité par une réponse (F7).
"""

from __future__ import annotations

import re
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import sql
from psycopg.rows import dict_row

from app.api.deps import get_conn
from app.api.schemas import Language
from app.services.history import article_history
from app.services.recent import code_updated_until

router = APIRouter(prefix="/api")

# Ordre d'affichage des textes intégraux : du plus consulté par les citoyens au plus spécialisé
TEXT_ORDER = ["constitution", "دستور", "travail", "pénal", "route", "impôt sur le revenu", "taxe sur la valeur",
              "procédures fiscaux", "enregistrement", "douanes"]


def _text_rank(title: str) -> tuple[int, str]:
    lowered = title.lower()
    return (next((i for i, key in enumerate(TEXT_ORDER) if key in lowered), len(TEXT_ORDER)), lowered)


LATIN_SUFFIXES = ["", "bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "nonies", "decies",
                  "undecies", "duodecies"]
ARTICLE_KEY_RE = re.compile(r"(\d+)(?:-(\d+))?\s*([a-zA-Z]*)")


def article_sort_key(article_number: str) -> tuple[int, int, int]:
    """Ordre de lecture d'un code : « Article premier » < 6 < 6-2 < 6-4 < 30 < 30 bis < 30 ter < 31.
    Les articles ajoutés par une loi récente (6-2, 30 bis...) prennent ainsi leur place."""
    if re.search(r"premier|الأول", article_number, re.IGNORECASE):
        return (1, 0, 0)
    match = ARTICLE_KEY_RE.search(article_number)
    if not match:
        return (10**6, 0, 0)
    number, sub, suffix = match.groups()
    rank = LATIN_SUFFIXES.index(suffix.lower()) if suffix.lower() in LATIN_SUFFIXES else len(LATIN_SUFFIXES)
    return (int(number), int(sub or 0), rank)


def article_number_pattern(text: str) -> str:
    """Expression régulière (PostgreSQL) d'un numéro d'article tapé par l'utilisateur :
    « 14 » trouve « Article 14 » ou « الفصل 14 » mais pas « Article 140 » ;
    « 6-4 » exige le tiret (ne trouve pas « Article 64 ») ; « 5 bis » tolère les espaces."""
    parts = []
    for char in text.strip():
        if char.isalnum():
            parts.append(f"[{char}]")
        elif char.isspace():
            parts.append(r"\s+")
        else:
            parts.append(r"\s*" + re.escape(char) + r"\s*")
    return r"(^|\s)" + "".join(parts) + r"(\s|$)"


DOCUMENT_COLUMNS = sql.SQL(
    "d.id, d.title, d.document_type, d.reference_number, d.publication_date, d.language, d.domain, d.source_url"
)


@router.get("/documents")
def list_documents(
    q: str | None = Query(default=None, max_length=300, description="Mot(s) du titre ou de la référence"),
    reference: str | None = Query(default=None, max_length=100, description="Numéro de texte, ex. 66-27 ou 2019-15"),
    document_type: str | None = None,
    domain: str | None = None,
    language: Language | None = None,
    year_from: int | None = Query(default=None, ge=1800, le=2100),
    year_to: int | None = Query(default=None, ge=1800, le=2100),
    with_articles: bool | None = Query(default=None, description="Uniquement les textes dont les articles sont en base"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    conditions: list[sql.Composable] = []
    params: dict = {}
    if q:
        conditions.append(sql.SQL("(d.title ILIKE %(q)s OR d.reference_number ILIKE %(q)s)"))
        params["q"] = f"%{q}%"
    if reference:
        conditions.append(sql.SQL("d.reference_number ILIKE %(reference)s"))
        params["reference"] = f"%{reference}%"
    for name, value in (("document_type", document_type), ("domain", domain), ("language", language)):
        if value:
            conditions.append(sql.SQL("d.{} = %({})s").format(sql.Identifier(name), sql.SQL(name)))
            params[name] = value
    if year_from:
        conditions.append(sql.SQL("d.publication_date >= make_date(%(year_from)s, 1, 1)"))
        params["year_from"] = year_from
    if year_to:
        conditions.append(sql.SQL("d.publication_date <= make_date(%(year_to)s, 12, 31)"))
        params["year_to"] = year_to
    if with_articles is not None:
        exists = sql.SQL("EXISTS (SELECT 1 FROM legal_article a WHERE a.document_id = d.id)")
        conditions.append(exists if with_articles else sql.SQL("NOT ") + exists)

    where = sql.SQL("WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
    cursor = conn.cursor(row_factory=dict_row)
    total = cursor.execute(sql.SQL("SELECT count(*) AS n FROM legal_document d {}").format(where), params).fetchone()["n"]
    items = cursor.execute(
        sql.SQL("""
            SELECT {cols}, (SELECT count(*) FROM legal_article a WHERE a.document_id = d.id AND a.valid_to IS NULL) AS article_count
            FROM legal_document d {where}
            ORDER BY d.publication_date DESC NULLS LAST, d.id DESC
            LIMIT %(limit)s OFFSET %(offset)s
        """).format(cols=DOCUMENT_COLUMNS, where=where),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()
    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/documents/{document_id}")
def get_document(
    document_id: int,
    article: str | None = Query(default=None, max_length=50, description="Filtrer les articles par numéro, ex. 14 ou 5 bis"),
    conn: psycopg.Connection = Depends(get_conn),
) -> dict:
    cursor = conn.cursor(row_factory=dict_row)
    document = cursor.execute(
        sql.SQL("SELECT {} FROM legal_document d WHERE d.id = %s").format(DOCUMENT_COLUMNS), (document_id,)
    ).fetchone()
    if document is None:
        raise HTTPException(404, "Document introuvable.")

    article_filter, params = sql.SQL(""), {"id": document_id}
    if article:
        # « 14 » doit trouver « Article 14 » / « الفصل 14 » mais pas « Article 140 »
        article_filter = sql.SQL(" AND a.article_number ~* %(pattern)s")
        params["pattern"] = article_number_pattern(article)
    # Versions en vigueur seulement ; une nouvelle version est rangée à la place de l'ancienne.
    document["articles"] = cursor.execute(
        sql.SQL("""
            SELECT a.id, a.article_number, a.content, COALESCE(a.language, %(doc_language)s) AS language,
                   a.valid_from, a.note, a.translation_fr, m.reference_number AS amended_by_reference, m.id AS amended_by_id,
                   EXISTS (SELECT 1 FROM legal_article o WHERE o.document_id = a.document_id
                           AND o.article_number = a.article_number AND o.valid_to IS NOT NULL) AS has_previous_versions
            FROM legal_article a LEFT JOIN legal_document m ON m.id = a.amended_by_document_id
            WHERE a.document_id = %(id)s AND a.valid_to IS NULL{}
            ORDER BY COALESCE(a.previous_version_id, a.id), a.id
        """).format(article_filter),
        {**params, "doc_language": document["language"]},
    ).fetchall()
    if document["document_type"] in ("code", "constitution"):
        document["articles"].sort(key=lambda a: article_sort_key(a["article_number"]))
    if document["document_type"] == "code":
        until = code_updated_until(document_id)
        document["updated_until"] = until.isoformat() if until else None
        document["latest_amendments"] = cursor.execute(
            """
            SELECT DISTINCT ON (s.id) s.id, s.title, s.reference_number, s.publication_date,
                   -- Intégré : déjà pris en compte par le texte consolidé (publié avant sa
                   -- dernière mise à jour) ou chargé comme nouvelle version d'articles.
                   (s.publication_date <= %(until)s
                    OR EXISTS (SELECT 1 FROM legal_article a WHERE a.amended_by_document_id = s.id)) AS integrated
            FROM legal_reference r JOIN legal_document s ON s.id = r.source_document_id
            WHERE r.target_document_id = %(id)s AND r.reference_type IN ('modifie', 'abroge')
              -- un texte antérieur au code ne peut pas l'avoir modifié (lien mal détecté)
              AND (s.publication_date IS NULL OR s.publication_date >= %(promulgated)s)
            ORDER BY s.id
            """,
            {"id": document_id, "until": until or date.min,
             "promulgated": document.get("publication_date") or date.min},
        ).fetchall()
        document["latest_amendments"].sort(key=lambda r: r["publication_date"] or date.min, reverse=True)
    document["references"] = cursor.execute(
        """
        SELECT 'sortant' AS direction, r.reference_type, d.id, d.title, d.reference_number, d.publication_date
        FROM legal_reference r JOIN legal_document d ON d.id = r.target_document_id
        WHERE r.source_document_id = %(id)s
        UNION ALL
        SELECT 'entrant', r.reference_type, d.id, d.title, d.reference_number, d.publication_date
        FROM legal_reference r JOIN legal_document d ON d.id = r.source_document_id
        WHERE r.target_document_id = %(id)s
        ORDER BY publication_date DESC NULLS LAST
        LIMIT 200
        """,
        {"id": document_id},
    ).fetchall()
    return document


@router.get("/articles/{article_id}")
def get_article(article_id: int, conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """Passage complet d'un article cité dans une réponse (F7)."""
    article = conn.cursor(row_factory=dict_row).execute(
        sql.SQL("""
            SELECT a.id, a.article_number, a.content, a.translation_fr, {cols}
            FROM legal_article a JOIN legal_document d ON d.id = a.document_id
            WHERE a.id = %s
        """).format(cols=sql.SQL("d.id AS document_id, d.title AS document_title, d.document_type, "
                                 "d.reference_number, d.publication_date, d.language, d.domain, d.source_url")),
        (article_id,),
    ).fetchone()
    if article is None:
        raise HTTPException(404, "Article introuvable.")
    article["history"] = article_history(conn, article_id)
    return article


@router.get("/facets")
def facets(conn: psycopg.Connection = Depends(get_conn)) -> dict:
    """Valeurs disponibles pour les filtres de l'interface, avec effectifs."""
    cursor = conn.cursor(row_factory=dict_row)

    def counts(column: str) -> list[dict]:
        return cursor.execute(
            sql.SQL("SELECT {c} AS value, count(*) AS count FROM legal_document WHERE {c} IS NOT NULL "
                    "GROUP BY {c} ORDER BY count DESC").format(c=sql.Identifier(column))
        ).fetchall()

    years = cursor.execute(
        "SELECT min(EXTRACT(YEAR FROM publication_date))::int AS min, max(EXTRACT(YEAR FROM publication_date))::int AS max "
        "FROM legal_document"
    ).fetchone()
    texts = cursor.execute(
        "SELECT d.id, d.title, d.language, count(a.id) FILTER (WHERE a.valid_to IS NULL) AS article_count FROM legal_document d "
        "JOIN legal_article a ON a.document_id = d.id WHERE d.document_type IN ('code', 'constitution') "
        "GROUP BY d.id ORDER BY d.document_type DESC, d.title"
    ).fetchall()
    texts.sort(key=lambda t: _text_rank(t["title"]))
    return {
        "document_types": counts("document_type"),
        "domains": counts("domain"),
        "languages": counts("language"),
        "years": years,
        "full_text_documents": texts,
    }
