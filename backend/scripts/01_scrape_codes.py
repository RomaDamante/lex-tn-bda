"""
Scraping des codes tunisiens consolidés publiés sur lois.tn
(semaine 1-2 du planning, corpus V1 du cahier des charges).

Structure exploitée sur chaque page /code/<slug> :
    <h2>                     -> livre / titre / chapitre
    <h3 class="art__num">    -> titre d'article
        <a href="#art-N">Article N</a>     (numéro, seul texte retenu)
        <span class="badge--bad">Abrogé</span>  (éventuel)
    <div class="art__text">  -> contenu de l'article (paragraphes <p>)

robots.txt de lois.tn : /code/* autorisé, variantes « ?lang= » interdites
(elles ne sont donc jamais demandées). Une pause est respectée entre
deux pages pour ne pas surcharger le site.

Usage :
    python scripts/01_scrape_codes.py                 # les 8 codes
    python scripts/01_scrape_codes.py --code travail  # un seul code
    python scripts/01_scrape_codes.py --code travail --limit 5   # aperçu
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://lois.tn/code/"
OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw" / "codes"
HEADERS = {"User-Agent": "ProjetBDA-ISIMM/1.0 (usage academique, Master Pro Genie Logiciel)"}
PAUSE_SECONDS = 2

# Métadonnées des codes : texte de promulgation (référence officielle)
# et domaine juridique (vocabulaire commun avec les autres textes, cf.
# 01c_scrape_metadata.py et docs/dictionnaire_donnees.md).
CODES: dict[str, dict] = {
    "travail": {"title": "Code du travail", "domain": "social",
                "reference_number": "Loi n° 66-27", "publication_date": "1966-04-30"},
    "cdpf": {"title": "Code des droits et procédures fiscaux", "domain": "fiscal",
             "reference_number": "Loi n° 2000-82", "publication_date": "2000-08-09"},
    "code-penal": {"title": "Code pénal", "domain": "penal",
                   "reference_number": "Décret du 9 juillet 1913", "publication_date": "1913-07-09"},
    "det": {"title": "Code des droits d'enregistrement et de timbre", "domain": "fiscal",
            "reference_number": "Loi n° 93-53", "publication_date": "1993-05-17"},
    "douanes": {"title": "Code des douanes", "domain": "douane",
                "reference_number": "Loi n° 2008-34", "publication_date": "2008-06-02"},
    "irpp-is": {"title": "Code de l'impôt sur le revenu des personnes physiques et de l'impôt sur les sociétés",
                "domain": "fiscal", "reference_number": "Loi n° 89-114", "publication_date": "1989-12-30"},
    "route": {"title": "Code de la route", "domain": "transport",
              "reference_number": "Loi n° 99-71", "publication_date": "1999-07-26"},
    "tva": {"title": "Code de la taxe sur la valeur ajoutée", "domain": "fiscal",
            "reference_number": "Loi n° 88-61", "publication_date": "1988-06-02"},
}


SUB_NUMBER_RE = re.compile(r"^(\d+)\s*(\((?:Ajouté|Modifié|Abrogé)\b.*)$", re.DOTALL)


@dataclass
class ScrapedArticle:
    article_number: str
    content: str
    section: str
    abrogated: bool
    source_url: str


def fetch_page(url: str) -> BeautifulSoup:
    response = requests.get(url, headers=HEADERS, timeout=60)
    response.raise_for_status()
    # Octets bruts : BeautifulSoup détecte l'UTF-8 mieux que requests.
    return BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")


def extract_articles(soup: BeautifulSoup, source_url: str) -> list[ScrapedArticle]:
    articles: list[ScrapedArticle] = []
    section = ""

    for heading in soup.find_all(["h2", "h3"]):
        if heading.name == "h2":
            section = heading.get_text(" ", strip=True)
            continue

        anchor = heading.find("a", href=re.compile(r"^#art-"))
        if anchor is None:
            continue

        article_number = anchor.get_text(" ", strip=True)
        abrogated = heading.find(class_="badge--bad") is not None

        # Texte entre ce titre et le titre suivant ; un paragraphe par ligne.
        parts: list[str] = []
        for sibling in heading.find_next_siblings():
            if sibling.name in ("h2", "h3"):
                break
            text = sibling.get_text("\n", strip=True)
            if text:
                parts.append(text)
        content = "\n".join(parts).strip()

        # Articles à sous-numéro (ex. 6-4, 53-2) : lois.tn n'affiche que
        # « Article 6 » et le « 4 » se retrouve en tête du contenu :
        # « 4 (Ajouté par la loi n° 96-62 ...) ». On le remet à sa place.
        sub_number = SUB_NUMBER_RE.match(content)
        if sub_number:
            article_number = f"{article_number}-{sub_number.group(1)}"
            content = sub_number.group(2)

        if content:
            articles.append(
                ScrapedArticle(
                    article_number=article_number + (" (abrogé)" if abrogated else ""),
                    content=content,
                    section=section,
                    abrogated=abrogated,
                    source_url=f"{source_url}#{anchor['href'].lstrip('#')}",
                )
            )
    return articles


def scrape_code(slug: str, limit: int | None) -> Path:
    meta = CODES[slug]
    url = BASE_URL + slug
    print(f"Téléchargement de {url} ...")
    articles = extract_articles(fetch_page(url), url)
    if limit:
        articles = articles[:limit]
    if not articles:
        raise RuntimeError(
            f"Aucun article détecté sur {url} : la structure du site a changé, "
            "ajustez extract_articles()."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / (f"{slug}_apercu.json" if limit else f"{slug}.json")
    data = {
        "document_title": meta["title"],
        "document_type": "code",
        "reference_number": meta["reference_number"],
        "publication_date": meta["publication_date"],
        "language": "fr",
        "domain": meta["domain"],
        "source_url": url,
        "articles": [asdict(a) for a in articles],
    }
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    abrogated = sum(a.abrogated for a in articles)
    print(f"  {len(articles)} article(s) dont {abrogated} abrogé(s) -> {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--code", choices=sorted(CODES), help="Un seul code (par défaut : tous).")
    parser.add_argument("--limit", type=int, default=None, help="Nombre max d'articles (aperçu).")
    args = parser.parse_args()

    slugs = [args.code] if args.code else list(CODES)
    failures = []
    for i, slug in enumerate(slugs):
        if i:
            time.sleep(PAUSE_SECONDS)
        try:
            scrape_code(slug, args.limit)
        except (requests.RequestException, RuntimeError) as exc:
            print(f"  ERREUR ({slug}) : {exc}", file=sys.stderr)
            failures.append(slug)

    if failures:
        print(f"Codes en échec : {', '.join(failures)} -- relancez avec --code <slug>.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
