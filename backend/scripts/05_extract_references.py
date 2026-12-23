"""
Remplit legal_reference (liens entre textes, modèle conceptuel section 8)
à partir des données déjà en base -- aucune requête réseau.

Sources des liens :
1. Articles des codes : « (Modifié par la loi n° 96-62 du ...) »,
   « Abrogé par la loi n° ... » -> la loi citée (source) modifie /
   abroge le code (cible).
2. Titres des lois et décrets : « ... modifiant la loi n° ... »,
   « ... fixant les modalités d'application de la loi n° ... »,
   « ... abrogeant ... » -> ce texte (source) modifie / applique /
   abroge le texte cité (cible).
3. Texte de promulgation d'un code (même référence, ex. Loi n° 66-27)
   -> « promulgue » le code ; titres qui modifient « le code du travail »...
4. Versions linguistiques d'un même texte (Constitution FR / AR)
   -> « traduction_de ».

Un texte cité n'est relié que s'il existe en base (métadonnées chargées
par 01c_scrape_metadata.py + 02_load_into_db.py).

Usage :
    python scripts/05_extract_references.py
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core.config import settings  # noqa: E402
from app.services.history import normalize_reference  # noqa: E402

# « loi n° 96-62 », « loi organique n° 2015-26 », « décret gouvernemental n° 2016-1 », « décret-loi n° 2011-87 »
MENTION_RE = re.compile(
    r"(loi\s+organique|loi|décret[-\s]loi|décret\s+gouvernemental|décret\s+présidentiel|décret)"
    r"\s+n\s*°\s*(\d{2,4})\s*[-–/]\s*(\d{1,4})",
    re.IGNORECASE,
)

ARTICLE_VERBS = [
    ("abroge", re.compile(r"abrog", re.IGNORECASE)),
    ("modifie", re.compile(r"modifi|compl[ée]t|ajout|remplac|introdu|insér", re.IGNORECASE)),
]
TITLE_VERBS = [
    ("abroge", re.compile(r"abrogeant|abrogation|[إا]لغاء", re.IGNORECASE)),
    # « portant modification de l'article 445 du code du travail », « portant suspension
    # exceptionnelle de certaines dispositions du Code du travail » : modifications aussi.
    # Titres arabes : « يتعلق بتنقيح بعض أحكام المجلة الجزائية », « بإتمام », « بتعويض ».
    ("modifie", re.compile(r"modifiant|modification|complétant|completant|remplaçant|suspension|supprimant"
                           r"|تنقيح|[إا]تمام|تعديل|تعويض", re.IGNORECASE)),
    ("application_de", re.compile(r"application|تطبيق", re.IGNORECASE)),
]

# Mention d'un code dans un titre -> slug du code en base (source_url)
CODE_TITLES = {
    "code du travail": "travail",
    "code des droits et procédures fiscaux": "cdpf",
    "code pénal": "code-penal",
    "code des droits d'enregistrement et de timbre": "det",
    "code des douanes": "douanes",
    "code de l'impôt sur le revenu": "irpp-is",
    "code de la route": "route",
    "code de la taxe sur la valeur ajoutée": "tva",
    # Titres en arabe
    "مجلة الشغل": "travail",
    "مجلة الحقوق والإجراءات الجبائية": "cdpf",
    "المجلة الجزائية": "code-penal",
    "مجلة معاليم التسجيل والطابع الجبائي": "det",
    "مجلة الديوانة": "douanes",
    "مجلة الضريبة على دخل الأشخاص الطبيعيين": "irpp-is",
    "مجلة الطرقات": "route",
    "مجلة الأداء على القيمة المضافة": "tva",
}


def family(kind: str) -> str:
    kind = unicodedata.normalize("NFKC", kind.lower())
    if "loi" in kind and "décret" in kind:
        return "decret_loi"
    if kind.startswith("loi"):
        return "loi"
    return "decret"


def year4(year: str) -> int:
    value = int(year)
    if value >= 100:
        return value
    return 1900 + value if value >= 40 else 2000 + value


def mention_key(match: re.Match) -> tuple[str, int, int]:
    year, number = normalize_reference(match.group(2), match.group(3))
    return family(match.group(1)), year4(year), int(number)


def verb_before(text: str, start: int, verbs) -> str:
    window = text[max(0, start - 60):start]
    for reference_type, pattern in verbs:
        if pattern.search(window):
            return reference_type
    return "cite"


def main() -> None:
    links: set[tuple[int, int, str]] = set()

    with psycopg.connect(settings.conninfo) as conn:
        documents = conn.execute(
            "SELECT id, title, document_type, reference_number, language, source_url FROM legal_document"
        ).fetchall()

        # Index des textes par (famille, année, numéro)
        by_key: dict[tuple, int] = {}
        for doc_id, _title, doc_type, reference, _lang, _url in documents:
            if doc_type in ("code", "constitution") or not reference:
                continue
            match = MENTION_RE.search(reference)
            if match:
                by_key.setdefault(mention_key(match), doc_id)
        codes = {url.rsplit("/", 1)[1]: doc_id for doc_id, _, t, _, _, url in documents if t == "code"}
        print(f"{len(by_key)} texte(s) indexés par référence, {len(codes)} code(s).")

        # 1. Articles des codes / Constitution : « Modifié par la loi n° ... »
        rows = conn.execute(
            "SELECT a.document_id, a.content FROM legal_article a "
            "JOIN legal_document d ON d.id = a.document_id WHERE d.language = 'fr'"
        ).fetchall()
        for target_id, content in rows:
            for match in MENTION_RE.finditer(content):
                source_id = by_key.get(mention_key(match))
                if source_id and source_id != target_id:
                    reference_type = verb_before(content, match.start(), ARTICLE_VERBS)
                    if reference_type != "cite":
                        links.add((source_id, target_id, reference_type))
                    else:
                        # Le code cite ce texte (renvoi simple).
                        links.add((target_id, source_id, "cite"))

        # 2 et 3. Titres des lois et décrets
        for doc_id, title, doc_type, reference, _lang, _url in documents:
            if doc_type in ("code", "constitution"):
                continue
            own = MENTION_RE.match(title)
            own_key = mention_key(own) if own else None
            for match in MENTION_RE.finditer(title):
                key = mention_key(match)
                target_id = by_key.get(key)
                if key == own_key or not target_id or target_id == doc_id:
                    continue
                links.add((doc_id, target_id, verb_before(title, match.start(), TITLE_VERBS)))
            lowered = title.lower()
            for code_title, slug in CODE_TITLES.items():
                if code_title in lowered and slug in codes:
                    if "promulgation" in lowered:
                        reference_type = "promulgue"
                    else:
                        reference_type = verb_before(lowered, lowered.index(code_title), TITLE_VERBS)
                    links.add((doc_id, codes[slug], reference_type))

        # Texte de promulgation d'un code : même référence (ex. « Loi n° 66-27 »).
        code_refs = {reference: doc_id for doc_id, _, t, reference, _, _ in documents if t == "code" and reference}
        for doc_id, _title, doc_type, reference, _lang, _url in documents:
            if doc_type != "code" and reference in code_refs:
                links.add((doc_id, code_refs[reference], "promulgue"))

        # 4. Versions linguistiques (même référence et même type, langues différentes)
        versions: dict[tuple, dict[str, int]] = {}
        for doc_id, _title, doc_type, reference, lang, _url in documents:
            if doc_type in ("code", "constitution") and reference:
                versions.setdefault((doc_type, reference), {})[lang] = doc_id
        for langs in versions.values():
            if "fr" in langs and "ar" in langs:
                links.add((langs["ar"], langs["fr"], "traduction_de"))

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO legal_reference (source_document_id, target_document_id, reference_type) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                sorted(links),
            )
        # Un lien « cite » est redondant quand un lien plus précis relie les mêmes textes
        # (ex. ancien classement « cite » devenu « modifie » avec les règles ci-dessus).
        removed = conn.execute(
            """
            DELETE FROM legal_reference r WHERE r.reference_type = 'cite' AND EXISTS (
                SELECT 1 FROM legal_reference o WHERE o.source_document_id = r.source_document_id
                  AND o.target_document_id = r.target_document_id AND o.reference_type <> 'cite')
            """
        ).rowcount
        print(f"{removed} lien(s) « cite » redondant(s) retiré(s).")
        conn.commit()
        total = conn.execute("SELECT count(*) FROM legal_reference").fetchone()[0]

    print(f"{len(links)} lien(s) extrait(s) : {dict(Counter(t for _, _, t in links))}")
    print(f"Total dans legal_reference : {total}")


if __name__ == "__main__":
    main()
