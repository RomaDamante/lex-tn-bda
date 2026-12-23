"""
Historique d'un article : comment la règle a changé avec le temps.

Sources, de la plus ancienne à la plus récente :
1. le texte d'origine du code (référence et date du document) ;
2. les mentions de modification en tête des articles consolidés :
   « (Modifié par la loi n° 94-29 du 21 février 1994) »,
   « Ajouté par la loi n° 2004-73 du 2 août 2004 et modifié par la loi organique n° 2017-58 ... » ;
3. les versions successives enregistrées en base (valid_from / valid_to),
   par exemple l'article remplacé par la loi n° 2025-9 ;
4. les modifications partielles signalées (note).
"""

from __future__ import annotations

import re
from datetime import date

import psycopg
from psycopg.rows import dict_row

MONTHS = {
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
}
MENTION_RE = re.compile(
    r"(loi\s+organique|loi|décret[-\s]loi|décret\s+gouvernemental|décret)\s*n\s*°\s*(\d{2,4})\s*-\s*(\d{1,4})"
    r"(?:\s+du\s+(?:(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})|(\d{1,2})/(\d{1,2})/(\d{4})))?",
    re.IGNORECASE,
)
ACTION_RE = re.compile(r"(ajouté|modifié|abrogé|supprimé|complété|remplacé)", re.IGNORECASE)
HEADER_END_RE = re.compile(r"\)\s*\.?\s*[-–]|\)\s*\.|\s[-–]\s")


def _header(content: str) -> str:
    """Mention de modification en tête d'article, s'il y en a une."""
    start = content.lstrip()[:500]
    if not re.match(r"\(?\s*(ajouté|modifié|abrogé|complété)", start, re.IGNORECASE):
        return ""
    end = HEADER_END_RE.search(start)
    return start[: end.start() + 1] if end else start


MODIFIED = "modifié"


def _year4(year: str) -> int:
    """« 96 » -> 1996, « 2011 » -> 2011."""
    value = int(year)
    if value >= 100:
        return value
    return 1900 + value if value >= 40 else 2000 + value


def _parse_date(day: str | None, month: str | None, year: str | None) -> date | None:
    if not (day and month and year) or month.lower() not in MONTHS:
        return None
    try:
        return date(int(year), MONTHS[month.lower()], int(day))
    except ValueError:
        return None


def _parse_numeric_date(day: str | None, month: str | None, year: str | None) -> date | None:
    """« 18/04/2011 »."""
    if not (day and month and year):
        return None
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def normalize_reference(year: str, number: str) -> tuple[str, str]:
    """« décret-loi n° 28-2011 » (numéro et année inversés) -> (« 2011 », « 28 »)."""
    if len(year) <= 3 and len(number) == 4 and 1956 <= int(number) <= date.today().year:
        return number, year
    return year, number


def parse_annotations(content: str) -> list[dict]:
    """Modifications mentionnées en tête de l'article."""
    header = _header(content)
    events, action = [], MODIFIED
    for match in MENTION_RE.finditer(header):
        before = ACTION_RE.findall(header[: match.start()])
        if before:
            action = before[-1].lower()
            if action in ("complété", "remplacé"):
                action = MODIFIED
            elif action == "supprimé":
                action = "abrogé"
        kind, year, number, day, month, full_year, num_day, num_month, num_year = match.groups()
        year, number = normalize_reference(year, number)
        when = _parse_date(day, month, full_year) or _parse_numeric_date(num_day, num_month, num_year)
        event_year = when.year if when else _year4(year)
        if event_year > date.today().year:
            continue        # référence mal saisie dans la source : on ne l'invente pas
        events.append({
            "date": when.isoformat() if when else None,
            "year": event_year,
            "action": action,
            "reference": f"{kind[0].upper()}{kind[1:].lower()} n° {year}-{number}",
        })
    return events


def article_history(conn: psycopg.Connection, article_id: int) -> list[dict]:
    """Chronologie complète de l'article (toutes versions confondues)."""
    cur = conn.cursor(row_factory=dict_row)
    article = cur.execute(
        "SELECT a.document_id, a.article_number, d.reference_number, d.publication_date, d.document_type "
        "FROM legal_article a JOIN legal_document d ON d.id = a.document_id WHERE a.id = %s",
        (article_id,),
    ).fetchone()
    if article is None:
        return []
    versions = cur.execute(
        """
        SELECT a.id, a.content, a.valid_from, a.valid_to, a.note,
               m.reference_number AS amended_by, m.publication_date AS amended_on
        FROM legal_article a LEFT JOIN legal_document m ON m.id = a.amended_by_document_id
        WHERE a.document_id = %s AND regexp_replace(a.article_number, '\\s*\\(abrogé\\)$', '') = %s
        ORDER BY a.valid_from NULLS FIRST, a.id
        """,
        (article["document_id"], re.sub(r"\s*\(abrogé\)$", "", article["article_number"])),
    ).fetchall()

    events: list[dict] = []
    # Le texte d'origine n'est signalé que si la base en contient une version
    # (valid_from IS NULL) : un article connu seulement par sa rédaction issue
    # d'une loi modificative (ex. 6-3 de la loi n° 2025-9) n'a pas d'origine attestée.
    has_original = any(v["valid_from"] is None for v in versions)
    if article["document_type"] == "code" and article["reference_number"] and has_original:
        pub = article["publication_date"]
        events.append({"date": pub.isoformat() if pub else None, "year": pub.year if pub else None,
                       "action": "origine", "reference": article["reference_number"]})
    for version in versions:
        events.extend(parse_annotations(version["content"]))
        if version["valid_from"] and version["amended_by"]:
            events.append({"date": version["valid_from"].isoformat(), "year": version["valid_from"].year,
                           "action": "remplacé", "reference": version["amended_by"],
                           "current": version["valid_to"] is None})
        if version["note"] and version["valid_to"] is None and not version["valid_from"]:
            amended_on = version["amended_on"]
            events.append({"date": amended_on.isoformat() if amended_on else None,
                           "year": amended_on.year if amended_on else None,
                           "action": "note", "reference": version["amended_by"], "detail": version["note"]})

    # Article ajouté après coup : il n'existait pas dans le texte d'origine du code.
    if any(e["action"] == "ajouté" for e in events):
        events = [e for e in events if e["action"] != "origine"]

    # Une même modification peut être mentionnée dans plusieurs versions : dédoublonnage
    seen, unique = set(), []
    for event in events:
        key = (event["reference"], event["action"])
        if key not in seen:
            seen.add(key)
            unique.append(event)
    unique.sort(key=lambda e: (e["year"] is None, e["year"] or 0, e["date"] or ""))
    return unique


def previous_version(conn: psycopg.Connection, article_id: int) -> dict | None:
    """Rédaction remplacée par la version en vigueur (« ancienne règle »), si la base la contient.

    Permet d'afficher, sous la réponse fondée sur la règle actuelle, la règle applicable
    avant la date de la modification (situations antérieures)."""
    row = conn.cursor(row_factory=dict_row).execute(
        """
        SELECT p.id AS article_id, p.article_number, p.content, COALESCE(p.language, d.language) AS language,
               p.valid_to AS replaced_on, m.reference_number AS replaced_by
        FROM legal_article a
        JOIN legal_article p ON p.id = a.previous_version_id
        JOIN legal_document d ON d.id = p.document_id
        LEFT JOIN legal_document m ON m.id = a.amended_by_document_id
        WHERE a.id = %s
        """,
        (article_id,),
    ).fetchone()
    if row and row["replaced_on"]:
        row["replaced_on"] = row["replaced_on"].isoformat()
    return row
