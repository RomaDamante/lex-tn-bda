"""
Scraping du Code du travail tunisien depuis lois.tn.

IMPORTANT -- à exécuter sur votre machine, pas dans ce bac à sable :
l'environnement de développement de cette session n'a pas accès au
réseau externe (seuls les registres de paquets et GitHub sont
autorisés), donc ce script n'a pas pu être testé contre le vrai site
ici. Il est écrit de façon défensive (sans classes CSS devinées,
seulement sur la structure visible : des <h3> contenant un lien
d'ancre "#art-N" pour chaque article), mais DOIT être vérifié avant
un run complet.

Mode d'emploi recommandé :
    1. Lancez d'abord en mode aperçu (--limit 5) et vérifiez le
       résultat dans data/raw/code_travail_apercu.json.
    2. Si la structure détectée est correcte, relancez sans --limit
       pour récupérer les 465 articles.
    3. Si aucun article n'est détecté, ouvrez la page dans un
       navigateur, inspectez le DOM (clic droit > Inspecter sur un
       titre d'article) et ajustez SELECTOR_STRATEGY ci-dessous.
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

SOURCE_URL = "https://lois.tn/code/travail"
OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw"


@dataclass
class ScrapedArticle:
    article_number: str
    content: str
    source_url: str


def fetch_page(url: str) -> BeautifulSoup:
    """Télécharge la page et renvoie l'arbre HTML parsé."""
    headers = {
        # Un User-Agent explicite et honnête, identifiant le projet.
        "User-Agent": "ProjetBDA-ISIMM/1.0 (usage academique, Master Pro Genie Logiciel)"
    }
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    # On utilise response.content (les octets bruts) plutôt que response.text :
    # requests devine parfois mal l'encodage de la page (ici il fallait de
    # l'UTF-8), ce qui corrompt les accents. BeautifulSoup sait détecter
    # le bon encodage lui-même à partir des octets et des balises <meta>.
    return BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")


def extract_articles(soup: BeautifulSoup) -> list[ScrapedArticle]:
    """
    Repère chaque titre d'article (un <h3> contenant un lien dont le
    href commence par "#art-"), puis collecte tout le texte qui suit
    jusqu'au prochain titre (h2 ou h3).
    """
    articles: list[ScrapedArticle] = []

    # Tous les titres h2 (sections) et h3 (articles), dans l'ordre du document
    headings = soup.find_all(["h2", "h3"])

    for i, heading in enumerate(headings):
        if heading.name != "h3":
            continue

        anchor = heading.find("a", href=re.compile(r"^#art-"))
        if anchor is None:
            continue

        article_number = heading.get_text(strip=True)

        # Collecte le texte entre ce titre et le prochain titre (h2 ou h3)
        content_parts: list[str] = []
        for sibling in heading.find_next_siblings():
            if sibling.name in ("h2", "h3"):
                break
            text = sibling.get_text(" ", strip=True)
            if text:
                content_parts.append(text)

        content = " ".join(content_parts).strip()
        if content:
            articles.append(
                ScrapedArticle(
                    article_number=article_number,
                    content=content,
                    source_url=SOURCE_URL,
                )
            )

    return articles


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limiter le nombre d'articles extraits (utile pour un premier test).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Chemin du fichier JSON de sortie (par défaut : data/raw/code_travail.json).",
    )
    args = parser.parse_args()

    print(f"Téléchargement de {SOURCE_URL} ...")
    try:
        soup = fetch_page(SOURCE_URL)
    except requests.RequestException as exc:
        print(f"ERREUR réseau : {exc}", file=sys.stderr)
        print(
            "Vérifiez votre connexion internet. Ce script doit être exécuté "
            "sur votre machine, pas dans un environnement sans accès réseau.",
            file=sys.stderr,
        )
        sys.exit(1)

    articles = extract_articles(soup)

    if args.limit:
        articles = articles[: args.limit]

    if not articles:
        print(
            "AUCUN article détecté. La structure du site a probablement "
            "changé par rapport à ce qui a été vérifié initialement.\n"
            "Ouvrez la page dans un navigateur, inspectez un titre "
            "d'article (clic droit > Inspecter) et ajustez la fonction "
            "extract_articles() dans ce script en conséquence.",
            file=sys.stderr,
        )
        sys.exit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = Path(args.output) if args.output else OUTPUT_DIR / (
        "code_travail_apercu.json" if args.limit else "code_travail.json"
    )

    data = {
        "document_title": "Code du travail",
        "document_type": "code",
        "language": "fr",
        "domain": "travail",
        "source_url": SOURCE_URL,
        "articles": [asdict(a) for a in articles],
    }
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{len(articles)} article(s) extrait(s) -> {output_path}")
    print("Vérifiez le contenu avant de lancer 02_load_into_db.py.")


if __name__ == "__main__":
    main()