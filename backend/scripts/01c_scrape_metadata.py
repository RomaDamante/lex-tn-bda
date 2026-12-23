"""
Collecte les MÉTADONNÉES des textes juridiques (lois, décrets...)
depuis les pages de recherche de lois.tn -- base du module
Text-to-SQL (F5), qui interroge type, domaine, date, référence.

Seules les métadonnées sont récupérées (titre, type, référence,
date, domaine, URL) : le texte intégral de ces milliers de textes
n'est disponible qu'en PDF et n'entre pas dans le périmètre V1 du
RAG (qui porte sur les codes et la Constitution).

Pour chaque type de texte :
  1. une passe par catégorie « métier » (Social, Fiscal, ...) donne
     le domaine de chaque texte ;
  2. une passe sans filtre récupère aussi les textes non classés.

robots.txt : /search est autorisé. Pause entre deux pages, et pause
longue avant chaque nouvel essai si le site ne répond plus.

Chaque page lue est mise en cache (data/raw/metadata/cache/) : si la
collecte est interrompue (coupure réseau, site indisponible), une
relance reprend là où elle s'était arrêtée sans redemander les pages.

Sortie : data/raw/metadata/documents_lois_tn.json

Usage :
    python scripts/01c_scrape_metadata.py
    python scripts/01c_scrape_metadata.py --types Loi "Loi organique" --max-pages 2   # aperçu
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

SEARCH_URL = "https://lois.tn/search"
OUTPUT_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "metadata" / "documents_lois_tn.json"
CACHE_DIR = OUTPUT_PATH.parent / "cache"
HEADERS = {"User-Agent": "ProjetBDA-ISIMM/1.0 (usage academique, Master Pro Genie Logiciel)"}
PAUSE_SECONDS = 2.0
RETRY_WAITS = [30, 60, 120, 300, 600]  # secondes d'attente avant chaque nouvel essai

# Type affiché par lois.tn -> valeur de legal_document.document_type
TEXT_TYPES = {
    "Loi": "loi",
    "Loi organique": "loi_organique",
    "Décret-loi": "decret_loi",
    "Décret": "decret",
    "Décret gouvernemental": "decret_gouvernemental",
    "Décret présidentiel": "decret_presidentiel",
    "Arrêté": "arrete",
}
DEFAULT_TYPES = ["Loi", "Loi organique", "Décret-loi", "Décret", "Décret gouvernemental", "Décret présidentiel"]

# Catégorie lois.tn -> legal_document.domain, par ordre de priorité
# (un texte classé dans plusieurs catégories garde la plus spécifique).
# Les catégories génériques (« Lois », « Décrets », « Cadre législatif
# et réglementaire »...) ne donnent pas de domaine.
CATEGORY_DOMAINS = [
    ("Lois de Finances", "finances_publiques"),
    ("Lois de finances", "finances_publiques"),
    ("Marché Financier", "marche_financier"),
    ("Microfinance", "microfinance"),
    ("Assurance", "assurance"),
    ("Collectivités locales", "collectivites_locales"),
    ("Hydrocarbures", "energie"),
    ("Santé", "sante"),
    ("Douane", "douane"),
    ("Foncier", "foncier"),
    ("Banque", "banque"),
    ("Investissement", "investissement"),
    ("Fiscal", "fiscal"),
    ("Social", "social"),
]

MONTHS = {
    "janvier": 1, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
}
DATE_RE = re.compile(r"(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})")
# « Loi n° 2026-20 du ... », « Décret gouvernemental n° 2016-1 du ... »
TITLE_REF_RE = re.compile(r"^(.{1,60}?n°\s*[\d]+[-/][\d]+)")


def parse_french_date(text: str) -> str | None:
    match = DATE_RE.search(text)
    if not match or match.group(2).lower() not in MONTHS:
        return None
    day, month, year = int(match.group(1)), MONTHS[match.group(2).lower()], int(match.group(3))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def fetch_results(params: dict) -> tuple[list[dict], bool]:
    """Une page de résultats -> (documents, existe-t-il une page suivante)."""
    response = requests.get(SEARCH_URL, params=params, headers=HEADERS, timeout=60)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")

    documents = []
    for item in soup.select("li.res"):
        link = item.select_one(".res__title a[href^='/doc/']")
        if link is None:
            continue
        title = link.get_text(" ", strip=True)
        ref = item.select_one(".res__ref")
        raw_date = item.select_one(".res__date")
        lois_tn_ref = ref.get_text(" ", strip=True) if ref is not None else None
        title_ref = TITLE_REF_RE.match(title)
        documents.append(
            {
                "doc_id": int(link["href"].rsplit("/", 1)[1]),
                "title": title,
                "lois_tn_ref": lois_tn_ref,
                # « Loi n° 2019-15 » tiré du titre ; à défaut, la référence courte du site (« L 2019/15 »)
                "reference_number": title_ref.group(1) if title_ref else lois_tn_ref,
                "publication_date": parse_french_date(raw_date.get_text(" ", strip=True)) if raw_date else None,
                "has_pdf": item.select_one(".res__pdf") is not None,
            }
        )
    next_page = soup.find("a", href=re.compile(rf"[?&]page={int(params.get('page', 1)) + 1}(&|$)")) is not None
    return documents, next_page


def fetch_cached(params: dict) -> tuple[list[dict], bool]:
    """Page de résultats depuis le cache, sinon depuis le site (avec nouveaux
    essais espacés). Seules les pages lues avec succès sont mises en cache."""
    key = hashlib.sha1(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cache_file = CACHE_DIR / f"{key}.json"
    if cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        return cached["documents"], cached["has_next"]

    for attempt, wait in enumerate([0, *RETRY_WAITS]):
        if wait:
            print(f"    nouvel essai dans {wait} s ({attempt}/{len(RETRY_WAITS)})", file=sys.stderr, flush=True)
            time.sleep(wait)
        try:
            documents, has_next = fetch_results(params)
            break
        except requests.RequestException as exc:
            print(f"    {params} : {exc.__class__.__name__}", file=sys.stderr, flush=True)
    else:
        raise RuntimeError("lois.tn ne répond plus : relancez le script plus tard (les pages lues sont en cache).")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"params": params, "documents": documents, "has_next": has_next},
                                     ensure_ascii=False), encoding="utf-8")
    time.sleep(PAUSE_SECONDS)
    return documents, has_next


def crawl(params: dict, max_pages: int | None) -> list[dict]:
    documents: list[dict] = []
    page = 1
    while True:
        batch, has_next = fetch_cached({**params, "page": page})
        documents.extend(batch)
        if not has_next or not batch or (max_pages and page >= max_pages):
            return documents
        page += 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--types", nargs="+", default=DEFAULT_TYPES, choices=list(TEXT_TYPES))
    parser.add_argument("--max-pages", type=int, default=None, help="Limite de pages par passe (aperçu).")
    args = parser.parse_args()

    all_documents: dict[int, dict] = {}
    for text_type in args.types:
        domains: dict[int, str] = {}
        for category, domain in CATEGORY_DOMAINS:
            found = crawl({"text_type": text_type, "category": category}, args.max_pages)
            for doc in found:
                domains.setdefault(doc["doc_id"], domain)
            if found:
                print(f"  {text_type} / {category} : {len(found)}", flush=True)

        everything = crawl({"text_type": text_type}, args.max_pages)
        for doc in everything:
            doc["document_type"] = TEXT_TYPES[text_type]
            doc["domain"] = domains.get(doc["doc_id"])
            doc["source_url"] = f"https://lois.tn/doc/{doc['doc_id']}"
            all_documents.setdefault(doc["doc_id"], doc)
        classified = sum(1 for d in everything if d["domain"])
        print(f"{text_type} : {len(everything)} texte(s), dont {classified} avec un domaine")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "source": "https://lois.tn/search",
        "collected_on": date.today().isoformat(),
        "language": "fr",
        "documents": sorted(all_documents.values(), key=lambda d: d["doc_id"]),
    }
    OUTPUT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(all_documents)} document(s) -> {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
