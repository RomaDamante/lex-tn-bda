"""
Textes récents à vérifier : lois et décrets qui MODIFIENT un code cité dans la
réponse, publiés APRÈS la dernière mise à jour de son texte consolidé, et dont
le contenu n'est pas encore intégré en base (ex. loi n° 14 de 2025 modifiant
le Code pénal). Le système ne peut pas en citer le contenu : il les signale
pour que l'utilisateur les consulte.

- « À jour jusqu'à » d'un code = la modification la plus récente mentionnée
  dans ses articles consolidés (« Modifié par la loi n° ... du ... »).
- Textes modificatifs = liens « modifie » / « abroge » de legal_reference
  (scripts/05_extract_references.py) ; ceux déjà intégrés comme nouvelles
  versions d'articles (amended_by_document_id) sont exclus.
- Si le titre vise des articles précis (« portant modification de l'article 445
  du code du travail »), le texte n'est signalé que si l'un de ces articles
  fait partie des sources de la réponse.

Choix (calibrage du 15/12/2026) : la similarité question / titre (bge-m3) a
été écartée, trop bruitée (0,33 à 0,51 entre textes pertinents et hors sujet).
"""


from __future__ import annotations

import re
from datetime import date
from functools import lru_cache

import psycopg
from psycopg.rows import dict_row

from app.core.config import settings
from app.services.history import MENTION_RE, _parse_date, _parse_numeric_date, _year4, normalize_reference

# Codes fiscaux : « (Ajouté Art 33-1 LF 2010-58 ...) », « loi de finances n° 2022-79 »
FINANCE_LAW_RE = re.compile(r"\bLF\s*(?:n\s*°\s*)?(\d{2,4})\s*-\s*(\d{1,4})")


def mentioned_dates(content: str) -> list[date]:
    """Dates des textes cités n'importe où dans un article consolidé.

    Un texte consolidé qui cite la loi n° X la connaît déjà : la date la plus
    récente citée est une borne inférieure de sa mise à jour. On regarde tout
    l'article, pas seulement l'en-tête, car les codes fiscaux signalent leurs
    modifications dans le corps du texte (alinéa par alinéa)."""
    today = date.today()
    found: list[date] = []
    for match in MENTION_RE.finditer(content):
        _kind, year, number, day, month, full_year, num_day, num_month, num_year = match.groups()
        year, _ = normalize_reference(year, number)
        when = _parse_date(day, month, full_year) or _parse_numeric_date(num_day, num_month, num_year)
        found.append(when or date(_year4(year), 12, 31))
    for year, number in FINANCE_LAW_RE.findall(content):
        year, _ = normalize_reference(year, number)
        found.append(date(_year4(year), 12, 31))
    return [d for d in found if d <= today]


@lru_cache(maxsize=64)
def code_updated_until(document_id: int) -> date | None:
    """Date de la modification la plus récente intégrée au texte consolidé du code."""
    with psycopg.connect(settings.conninfo) as conn:
        rows = conn.execute(
            "SELECT content FROM legal_article WHERE document_id = %s AND valid_from IS NULL", (document_id,)
        ).fetchall()
        promulgated = conn.execute(
            "SELECT publication_date FROM legal_document WHERE id = %s", (document_id,)
        ).fetchone()
    dates = [d for (content,) in rows for d in mentioned_dates(content)]
    # Un code est au moins à jour de sa propre promulgation (ex. Code des douanes de 2008 :
    # la loi de 2001 modifiait l'ancien code, elle ne doit pas être signalée).
    if promulgated and promulgated[0]:
        dates.append(promulgated[0])
    return max(dates, default=None)


TITLE_ARTICLES_RE = re.compile(
    r"(?:\barticles?|الفصل|الفصلين|الفصول)\s+((?:\d+(?:[-\s]\d+)?(?:\s*(?:bis|ter|quater|مكرر|ثالثا|رابعا))?"
    r"(?:\s*(?:,|et|و|و\s)\s*)?)+)",
    re.IGNORECASE,
)


def _base_number(article_number: str) -> str:
    """« Article 445 » -> « 445 » ; « Article 6-4 » -> « 6-4 »."""
    match = re.search(r"\d+(?:-\d+)?", article_number)
    return match.group(0) if match else ""


def title_articles(title: str) -> set[str]:
    """Numéros d'articles visés par le titre d'un texte modificatif (vide = modification générale)."""
    numbers: set[str] = set()
    for group in TITLE_ARTICLES_RE.findall(title):
        numbers.update(re.findall(r"\d+(?:-\d+)?", group))
    return numbers


def related_recent_texts(conn: psycopg.Connection, sources: list[dict], limit: int = 3) -> list[dict]:
    codes: dict[int, list[dict]] = {}
    for source in sources:
        if source.get("document_type") == "code":
            codes.setdefault(source["document_id"], []).append(source)
    results: dict[int, dict] = {}
    for code_id, code_sources in codes.items():
        since = code_updated_until(code_id)
        if since is None:
            continue
        cited = {_base_number(s.get("article_number") or "") for s in code_sources}
        rows = conn.cursor(row_factory=dict_row).execute(
            """
            SELECT DISTINCT d.id, d.title, d.reference_number, d.publication_date, d.document_type
            FROM legal_reference r
            JOIN legal_document d ON d.id = r.source_document_id
            WHERE r.target_document_id = %(code)s
              AND r.reference_type IN ('modifie', 'abroge')
              AND d.publication_date > %(since)s
              AND NOT EXISTS (SELECT 1 FROM legal_article a WHERE a.amended_by_document_id = d.id)
            ORDER BY d.publication_date DESC
            """,
            {"code": code_id, "since": since},
        ).fetchall()
        for row in rows:
            targeted = title_articles(row["title"])
            if targeted and not targeted & cited:
                continue        # vise d'autres articles que ceux de la réponse
            row["code_updated_until"] = since.isoformat()
            row["publication_date"] = row["publication_date"].isoformat() if row["publication_date"] else None
            results.setdefault(row["id"], row)
    return sorted(results.values(), key=lambda r: r["publication_date"] or "", reverse=True)[:limit]
