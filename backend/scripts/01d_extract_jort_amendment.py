"""
Extrait un texte modificatif publié au JORT (PDF en arabe) et le structure
pour mettre à jour un code : articles du texte lui-même, et nouvelles
versions des articles du code qu'il remplace ou ajoute.

1. Extraction caractère par caractère, de droite à gauche : l'extraction
   brute des PDF du JORT mélange l'ordre des mots arabes. Les caractères
   sont regroupés en lignes (avec une tolérance verticale, les chiffres
   étant imprimés légèrement décalés), puis les nombres (écrits de gauche
   à droite) et les parenthèses (en miroir) sont remis dans le bon sens.
2. Découpage :
   - « الفصل الأول ـ », « الفصل 4 ـ » ............ articles du texte modificatif ;
   - « الفصل 6-3 (جديد): », « الفصل 30 مكرر: » ... nouvelles versions des
     articles du code, avec leur numéro converti (« Article 30 bis »).
   En-têtes et pieds de page du JORT et notes de bas de page sont ignorés.

Le JSON produit est à RELIRE avant le chargement (scripts/07_load_amendment.py).

Usage :
    python scripts/01d_extract_jort_amendment.py texte.pdf data/raw/amendments/loi_2025_9.json \
        --title "Loi n° 2025-9 du 21 mai 2025, ..." --title-ar "قانون عدد 9 لسنة 2025 ..." \
        --reference "Loi n° 2025-9" --date 2025-05-21 --published 2025-05-23 \
        --source-url URL_DU_PDF --metadata-url https://lois.tn/doc/91231 \
        --code-url https://lois.tn/code/travail
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.text_cleaning import clean_text  # noqa: E402

# Numéros arabes des articles ajoutés -> numérotation française
ORDINALS = {"مكرر": "bis", "ثالثا": "ter", "رابعا": "quater", "خامسا": "quinquies", "سادسا": "sexies",
            "سابعا": "septies", "ثامنا": "octies"}
ORDINAL_WORDS = {"الأول": "premier", "الثاني": "2", "الثالث": "3"}

LAW_ARTICLE_RE = re.compile(r"^الفصل\s+(الأول|\d+)\s*ـ\s*(.*)$")
CODE_ARTICLE_RE = re.compile(
    r"^الفصل\s+([\d-]+)\s*(" + "|".join(ORDINALS) + r")?\s*(?:الفقرة\s+(\S+)\s*)?(\((?:\s*جديد(?:ة)?\s*)\))?\s*:\s*(.*)$"
)
NOISE_RE = re.compile(r"الرائد الرسمي للجمهورية التونسية|الأعمال التحضيرية|مداولة مجلس نواب الشعب|^ـ{3,}|^\d+\)$")
SECTION_RE = re.compile(r"^(الباب|العنوان)\s")


def extract_lines(pdf_path: Path) -> list[str]:
    lines: list[str] = []
    for page in pymupdf.open(pdf_path):
        chars = []
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    for ch in span["chars"]:
                        x0, y0, x1, y1 = ch["bbox"]
                        chars.append(((y0 + y1) / 2, x0, x1, ch["c"], span["size"]))
        chars.sort(key=lambda c: c[0])
        rows, current = [], []
        for c in chars:
            if current and c[0] - current[-1][0] > c[4] * 0.45:
                rows.append(current)
                current = []
            current.append(c)
        if current:
            rows.append(current)
        for row in rows:
            text, prev_left = "", None
            for _, x0, x1, ch, size in sorted(row, key=lambda c: -c[2]):  # droite -> gauche
                if ch.isspace():
                    text += "" if text.endswith(" ") else " "
                elif prev_left is not None and prev_left - x1 > size * 0.22 and not text.endswith(" "):
                    text += " " + ch
                else:
                    text += ch
                prev_left = x0
            line = clean_text(unicodedata.normalize("NFKC", " ".join(text.split())))
            line = re.sub(r"\d+", lambda m: m.group(0)[::-1], line)
            line = line.translate(str.maketrans("()", ")("))
            line = re.sub(r"(\d+)\s*-\s*(\d+)", r"\1-\2", line)
            if line:
                lines.append(line)
    return lines


def french_number(number: str, ordinal: str | None) -> str:
    base = number.strip("-")
    return f"Article {base}" + (f" {ORDINALS[ordinal]}" if ordinal else "")


def structure(lines: list[str]) -> tuple[list[dict], list[dict]]:
    law_articles: list[dict] = []
    code_articles: list[dict] = []
    current: dict | None = None
    for line in lines:
        if NOISE_RE.search(line) or line.startswith("قانون عدد") or line in ("باسم الشعب،",):
            continue
        law = LAW_ARTICLE_RE.match(line)
        code = CODE_ARTICLE_RE.match(line)
        if law:
            number = ORDINAL_WORDS.get(law.group(1), law.group(1))
            current = {"article_number": f"Article {number}", "number_ar": f"الفصل {law.group(1)}",
                       "content": [law.group(2)]}
            law_articles.append(current)
        elif code:
            number, ordinal, paragraph, _new, rest = code.groups()
            current = {
                "article_number": french_number(number, ordinal),
                "number_ar": f"الفصل {number}" + (f" {ordinal}" if ordinal else ""),
                "paragraph": f"الفقرة {paragraph}" if paragraph else None,
                "content": [rest],
            }
            code_articles.append(current)
        elif SECTION_RE.match(line) or line.startswith(("في ", "مؤسسات ", "أحكام ", "ينشر هذا القانون", "تونس في", "رئيس الجمهورية", "قيس سعيد")):
            # Titres de parties et formule finale : ferment l'article en cours.
            if line.startswith(("ينشر هذا القانون", "تونس في")) and law_articles:
                current = None
            elif SECTION_RE.match(line) or line in ("في عقود الشغل", "في منع المناولة", "أحكام مختلفة", "أحكام انتقالية",
                                                    "مؤسسات إسداء الخدمات والقيام بأشغال", "رئيس الجمهورية", "قيس سعيد"):
                current = None
            elif current is not None:
                current["content"].append(line)
        elif current is not None:
            current["content"].append(line)

    for article in law_articles + code_articles:
        article["content"] = re.sub(r"\s+([.,:،])", r"\1", " ".join(article["content"])).strip()
    return law_articles, code_articles


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--title", required=True, help="Titre français (celui des métadonnées)")
    parser.add_argument("--title-ar", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--date", required=True, help="Date du texte (AAAA-MM-JJ)")
    parser.add_argument("--published", required=True, help="Date de publication au JORT (entrée en vigueur retenue)")
    parser.add_argument("--jort", default=None, help="Référence de publication, ex. « JORT n° 61 du 23 mai 2025 »")
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--metadata-url", required=True, help="source_url de la fiche du texte déjà en base")
    parser.add_argument("--code-url", required=True, help="source_url du code modifié")
    args = parser.parse_args()

    law_articles, code_articles = structure(extract_lines(args.pdf))
    data = {
        "document_title": args.title_ar,
        "document_title_fr": args.title,
        "document_type": "loi",
        "reference_number": args.reference,
        "publication_date": args.date,
        "in_force_from": args.published,
        "jort": args.jort,
        "language": "ar",
        "source_url": args.source_url,
        "metadata_url": args.metadata_url,
        "code_url": args.code_url,
        "articles": law_articles,
        "code_articles": code_articles,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(law_articles)} article(s) du texte, {len(code_articles)} nouvelle(s) version(s) d'articles du code -> {args.output}")
    for a in code_articles:
        print(f"  {a['article_number']:<22} {a['number_ar']} {a.get('paragraph') or ''}  ({len(a['content'])} caractères)")


if __name__ == "__main__":
    main()
