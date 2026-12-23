"""
Récupère la Constitution de la République tunisienne de 2022 en
français ET en arabe, article par article (corpus bilingue V1).

- Français : pages HTML des 11 chapitres sur lois.tn (/doc/46471 à
  /doc/46481). Le PDF officiel n'est pas exploitable (police sans
  table Unicode : les accents sont perdus).
- Arabe : le PDF officiel du JORT est un scan (pas de texte) ; on
  utilise la transcription de Wikisource arabe, qui reproduit le
  texte publié au JORT n° 92 du 18 août 2022 (référence officielle
  conservée dans les métadonnées). La révision utilisée est figée
  (oldid) pour la reproductibilité.

Sorties : data/raw/constitution_fr.json, data/raw/constitution_ar.json

Usage :
    python scripts/01b_scrape_constitution.py
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw"
HEADERS = {"User-Agent": "ProjetBDA-ISIMM/1.0 (usage academique, Master Pro Genie Logiciel)"}
PAUSE_SECONDS = 1

FR_CHAPTER_DOC_IDS = range(46471, 46482)
WIKISOURCE_API = "https://ar.wikisource.org/w/api.php"
WIKISOURCE_PAGE = "دستور الجمهورية التونسية 2022"

COMMON = {
    "document_type": "constitution",
    "reference_number": "Constitution 2022",
    "publication_date": "2022-08-17",
    "domain": "constitutionnel",
}

# \s couvre aussi l'espace insécable (\xa0) très présent sur lois.tn
FR_ARTICLE_RE = re.compile(r"^Article\s+(Premier|premier|\d+)$")
# Titre collé au texte en début de ligne : « Article 133 Les conseils ... »
FR_INLINE_ARTICLE_RE = re.compile(r"^(Article\s+\d+)\s+([A-ZÀ-ÖØ-Þ].*)$")
AR_ARTICLE_RE = re.compile(r"^الفصل\s+(\d+)$")
AR_SECTION_RE = re.compile(r"^الباب\s")


def fetch(url: str, **params) -> requests.Response:
    response = requests.get(url, params=params or None, headers=HEADERS, timeout=60)
    response.raise_for_status()
    return response


def split_articles(lines: list[str], article_re: re.Pattern, label, section_re=None, section="") -> list[dict]:
    """Découpe une suite de lignes en articles : une ligne qui correspond
    à article_re ouvre un nouvel article, les lignes suivantes forment
    son contenu. Les lignes avant le premier article sont ignorées."""
    articles: list[dict] = []
    current: dict | None = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = article_re.match(line)
        if match:
            current = {"article_number": label(match.group(1)), "content": [], "section": section}
            articles.append(current)
        elif section_re and section_re.match(line):
            section = line
            current = None
        elif current is not None:
            current["content"].append(line)
    for article in articles:
        article["content"] = "\n".join(article["content"])
    return articles


def normalize_french_lines(lines: list[str]) -> list[str]:
    """Ramène les titres d'articles irréguliers de lois.tn à « Article N »
    seul sur sa ligne :
      « Article » / « 131 »             -> « Article 131 »
      « Article 133 Les conseils ... »  -> « Article 133 » / « Les conseils ... »"""
    result: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line == "Article" and i + 1 < len(lines) and lines[i + 1].strip().isdigit():
            result.append(f"Article {lines[i + 1].strip()}")
            i += 2
            continue
        inline = FR_INLINE_ARTICLE_RE.match(line)
        if inline:
            result.extend([inline.group(1), inline.group(2)])
        else:
            result.append(line)
        i += 1
    return result


def scrape_french() -> dict:
    articles: list[dict] = []
    for i, doc_id in enumerate(FR_CHAPTER_DOC_IDS):
        if i:
            time.sleep(PAUSE_SECONDS)
        url = f"https://lois.tn/doc/{doc_id}"
        soup = BeautifulSoup(fetch(url).content, "html.parser", from_encoding="utf-8")
        h1 = soup.find("h1")
        body = soup.find("article", class_="legal-text")
        if h1 is None or body is None:
            raise RuntimeError(f"Structure inattendue sur {url} (titre ou texte introuvable)")
        title = h1.get_text(" ", strip=True)
        chapter = title.split(":", 1)[1].strip() if ":" in title else title
        text = body.get_text("\n", strip=True)
        chapter_articles = split_articles(
            normalize_french_lines(text.split("\n")),
            FR_ARTICLE_RE,
            lambda n: "Article premier" if n.lower() == "premier" else f"Article {n}",
            section=chapter,
        )
        for article in chapter_articles:
            article["source_url"] = url
        articles.extend(chapter_articles)
        print(f"  {url} : {len(chapter_articles)} article(s) -- {chapter[:60]}")

    return {
        "document_title": "Constitution de la République tunisienne 2022",
        "language": "fr",
        "source_url": "https://lois.tn/doc/46470",
        **COMMON,
        "articles": articles,
    }


def scrape_arabic() -> dict:
    data = fetch(
        WIKISOURCE_API, action="parse", page=WIKISOURCE_PAGE, prop="text|revid", format="json", formatversion=2
    ).json()["parse"]
    revid = data["revid"]
    lines = BeautifulSoup(data["text"], "html.parser").get_text("\n", strip=True).split("\n")

    # Le texte se termine par la formule de promulgation (« وصدر بقصر قرطاج ... »)
    end = next((i for i, line in enumerate(lines) if line.startswith("وصدر بقصر")), len(lines))
    articles = split_articles(lines[:end], AR_ARTICLE_RE, lambda n: f"الفصل {n}", section_re=AR_SECTION_RE)

    source_url = f"https://ar.wikisource.org/w/index.php?oldid={revid}"
    for article in articles:
        article["source_url"] = source_url
    print(f"  Wikisource (oldid={revid}) : {len(articles)} article(s)")

    return {
        "document_title": "دستور الجمهورية التونسية 2022",
        "language": "ar",
        "source_url": source_url,
        "official_source": "الرائد الرسمي للجمهورية التونسية عدد 92 بتاريخ 18 أوت 2022",
        **COMMON,
        "articles": articles,
    }


def check(data: dict, expected: int = 142) -> None:
    count = len(data["articles"])
    empty = [a["article_number"] for a in data["articles"] if not a["content"]]
    if count != expected or empty:
        raise RuntimeError(f"{data['language']} : {count} articles (attendu {expected}), vides : {empty}")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, scrape in (("constitution_fr.json", scrape_french), ("constitution_ar.json", scrape_arabic)):
        print(f"{name} ...")
        data = scrape()
        check(data)
        path = OUTPUT_DIR / name
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  -> {path}")


if __name__ == "__main__":
    main()
