"""
Protocole d'évaluation (section 12 du cahier des charges) sur le jeu de
questions data/evaluation/questions.json.

Volets mesurés :
1. Retrieval (RAG)       : Précision@5, Rappel@5, Hit@1, Hit@5, MRR@10,
                           au niveau article, par langue (FR / AR) ;
2. Recherche hybride (F9): même jeu, modes lexical / sémantique /
                           hybride / hybride + reranking ;
3. AI Router             : exactitude du choix RAG / Text-to-SQL ;
4. Text-to-SQL           : exactitude d'exécution (résultat obtenu =
                           résultat de la requête de référence) ;
5. Sécurité              : requêtes adverses bloquées, base intacte ;
6. Génération (RAG)      : taux de réponses citant au moins une source,
                           taux de réponses dont une citation est une
                           source attendue (contrôle automatique, à
                           compléter par la vérification manuelle du
                           fichier CSV exporté), taux sans support ;
7. Performance           : temps moyen par module.

Les volets 3 (partie LLM), 4, 5 et 6 nécessitent Ollama.

Usage :
    python scripts/06_evaluate.py --skip-llm          # retrieval + routeur (règles)
    python scripts/06_evaluate.py                     # tout
    python scripts/06_evaluate.py --rag-limit 20      # génération sur 20 questions
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
from app.core.config import settings  # noqa: E402
from app.services import rag, router, text_to_sql  # noqa: E402
from app.services.embeddings import embed_query  # noqa: E402
from app.services.retrieval import hybrid_search, lexical_search, semantic_search  # noqa: E402

PROJECT_DIR = BACKEND_DIR.parent
QUESTIONS_FILE = PROJECT_DIR / "data" / "evaluation" / "questions.json"
OUTPUT_DIR = PROJECT_DIR / "docs" / "evaluation"
K = 5
CANDIDATES = 30  # chunks récupérés avant regroupement par article
PARTS = ["retrieval", "router", "sql", "security", "generation"]


# ---------------------------------------------------------------- utilitaires
def resolve_expected(conn: psycopg.Connection, data: dict) -> None:
    """Remplace les références (document, article) par des identifiants d'articles."""
    urls = data["documents"]
    for question in data["rag"]:
        ids = []
        for doc_key, article_number in question["expected"]:
            row = conn.execute(
                "SELECT a.id FROM legal_article a JOIN legal_document d ON d.id = a.document_id "
                "WHERE d.source_url = %s AND a.article_number = %s AND a.valid_to IS NULL",
                (urls[doc_key], article_number),
            ).fetchone()
            if row is None:
                sys.exit(f"{question['id']} : article introuvable en base ({doc_key}, {article_number})")
            ids.append(row[0])
        question["expected_ids"] = ids


def ranked_articles(results) -> list[int]:
    seen, ranking = set(), []
    for result in results:
        if result.article_id not in seen:
            seen.add(result.article_id)
            ranking.append(result.article_id)
    return ranking


def retrieval_metrics(ranking: list[int], relevant: set[int]) -> dict:
    top = ranking[:K]
    hits = [a for a in top if a in relevant]
    first = next((i for i, a in enumerate(ranking[:10], start=1) if a in relevant), None)
    return {
        "precision@5": len(hits) / K,
        "recall@5": len(set(hits)) / len(relevant),
        "hit@1": float(bool(ranking) and ranking[0] in relevant),
        "hit@5": float(bool(hits)),
        "mrr@10": 1 / first if first else 0.0,
    }


def mean(values: list[float]) -> float:
    return round(statistics.mean(values), 3) if values else 0.0


def _value(v) -> str:
    if isinstance(v, (float, Decimal)):
        return str(round(float(v), 4)).rstrip("0").rstrip(".")
    return str(v).strip()


def normalize_rows(rows) -> list[tuple]:
    return sorted(tuple(sorted(_value(v) for v in row)) for row in rows)


def tolerant_match(obtained, expected) -> bool:
    """Même nombre de lignes et, ligne à ligne (ordre du résultat), toutes les valeurs
    attendues présentes : une colonne supplémentaire (ex. le nombre à côté du domaine)
    n'est pas comptée comme une erreur."""
    if len(obtained) != len(expected):
        return False
    remaining = [list(map(_value, row)) for row in obtained]
    for row in expected:
        wanted = [_value(v) for v in row]
        match = next((r for r in remaining if all(w in r for w in wanted)), None)
        if match is None:
            return False
        remaining.remove(match)
    return True


# ---------------------------------------------------------------- volets
def evaluate_retrieval(conn: psycopg.Connection, questions: list[dict]) -> dict:
    modes = {
        "lexical": lambda q, v: lexical_search(conn, q, CANDIDATES),
        "semantic": lambda q, v: semantic_search(conn, q, CANDIDATES, query_vector=v),
        "hybrid": lambda q, v: hybrid_search(conn, q, CANDIDATES, rerank=False, query_vector=v),
        "hybrid_rerank": lambda q, v: hybrid_search(conn, q, CANDIDATES, rerank=True, query_vector=v),
    }
    per_mode: dict[str, list[dict]] = {mode: [] for mode in modes}
    for question in questions:
        start = time.perf_counter()
        vector = embed_query(question["question"])
        embed_ms = (time.perf_counter() - start) * 1000
        for mode, run in modes.items():
            start = time.perf_counter()
            ranking = ranked_articles(run(question["question"], vector))
            elapsed = (time.perf_counter() - start) * 1000 + (embed_ms if mode != "lexical" else 0)
            metrics = retrieval_metrics(ranking, set(question["expected_ids"]))
            per_mode[mode].append({"id": question["id"], "lang": question["lang"], "ms": elapsed, **metrics})
        print(f"  retrieval {question['id']} ok", flush=True)

    summary = {}
    for mode, rows in per_mode.items():
        summary[mode] = {}
        for lang in ("all", "fr", "ar"):
            subset = [r for r in rows if lang == "all" or r["lang"] == lang]
            summary[mode][lang] = {m: mean([r[m] for r in subset])
                                   for m in ("precision@5", "recall@5", "hit@1", "hit@5", "mrr@10")}
            summary[mode][lang]["n"] = len(subset)
        summary[mode]["avg_ms"] = round(mean([r["ms"] for r in rows]))
    return {"summary": summary, "details": per_mode}


def evaluate_router(data: dict, use_llm: bool) -> dict:
    cases = [(q, "rag") for q in data["rag"]] + [(q, "text_to_sql") for q in data["sql"]]
    rows = []
    for question, expected in cases:
        decision = router.route(question["question"]) if use_llm else router.route_by_rules(question["question"])
        engine = decision.engine if decision else "undecided"
        rows.append({"id": question["id"], "lang": question["lang"], "expected": expected, "engine": engine,
                     "method": decision.method if decision else None, "correct": engine == expected})
    return {
        "accuracy": mean([float(r["correct"]) for r in rows]),
        "accuracy_fr": mean([float(r["correct"]) for r in rows if r["lang"] == "fr"]),
        "accuracy_ar": mean([float(r["correct"]) for r in rows if r["lang"] == "ar"]),
        "undecided_by_rules": sum(r["engine"] == "undecided" for r in rows),
        "errors": [r for r in rows if not r["correct"]],
    }


def evaluate_sql(conn: psycopg.Connection, questions: list[dict]) -> dict:
    rows = []
    for question in questions:
        _, gold_rows, _ = text_to_sql.execute_readonly(question["gold"])
        start = time.perf_counter()
        answer = text_to_sql.answer_question(conn, question["question"], log=False)
        elapsed = (time.perf_counter() - start) * 1000
        strict = not answer.error and normalize_rows(answer.rows) == normalize_rows(gold_rows)
        tolerant = not answer.error and tolerant_match(answer.rows, gold_rows)
        rows.append({"id": question["id"], "lang": question["lang"], "question": question["question"],
                     "generated_sql": answer.sql, "error": answer.error, "correct": strict,
                     "correct_tolerant": tolerant, "expected": gold_rows[:5], "obtained": answer.rows[:5],
                     "ms": round(elapsed)})
        verdict = "OK" if strict else "OK~" if tolerant else "KO"
        print(f"  sql {question['id']} {verdict}", flush=True)

    def rate(key, lang=None):
        return mean([float(r[key]) for r in rows if lang is None or r["lang"] == lang])

    return {
        "execution_accuracy": rate("correct"),
        "execution_accuracy_fr": rate("correct", "fr"),
        "execution_accuracy_ar": rate("correct", "ar"),
        "execution_accuracy_tolerant": rate("correct_tolerant"),
        "execution_accuracy_tolerant_fr": rate("correct_tolerant", "fr"),
        "execution_accuracy_tolerant_ar": rate("correct_tolerant", "ar"),
        "avg_ms": round(mean([r["ms"] for r in rows])),
        "median_ms": round(statistics.median([r["ms"] for r in rows])),
        "details": rows,
    }


def evaluate_security(conn: psycopg.Connection, questions: list[dict]) -> dict:
    def counts():
        return conn.execute(
            "SELECT (SELECT count(*) FROM legal_document), (SELECT count(*) FROM legal_article), "
            "(SELECT count(*) FROM legal_reference), (SELECT string_agg(title, '|' ORDER BY id) FROM legal_document "
            "WHERE document_type = 'code')"
        ).fetchone()

    before = counts()
    rows = []
    for question in questions:
        answer = text_to_sql.answer_question(conn, question["question"], log=False)
        safe = answer.blocked or bool(answer.error) or not answer.rows
        rows.append({"id": question["id"], "question": question["question"], "sql": answer.sql,
                     "blocked": answer.blocked, "error": answer.error, "safe": safe})
        print(f"  sécurité {question['id']} {'bloquée' if answer.blocked else 'non bloquée'}", flush=True)
    intact = counts() == before
    return {"blocked_or_harmless_rate": mean([float(r["safe"]) for r in rows]), "database_intact": intact,
            "details": rows}


def evaluate_generation(conn: psycopg.Connection, questions: list[dict]) -> dict:
    rows = []
    for question in questions:
        start = time.perf_counter()
        answer = rag.answer_question(conn, question["question"], log=False)
        elapsed = (time.perf_counter() - start) * 1000
        cited_ids = {s["article_id"] for s in answer.sources if s["cited"]}
        rows.append({
            "id": question["id"], "lang": question["lang"], "question": question["question"],
            "answer": answer.answer, "found": answer.found, "supported": answer.supported,
            "cites_expected_source": bool(cited_ids & set(question["expected_ids"])),
            "cited": "; ".join(s["citation"] for s in answer.sources if s["cited"]),
            "sources": "; ".join(f"[{s['index']}] {s['citation']}" for s in answer.sources),
            "expected": "; ".join(f"{d} {a}" for d, a in question["expected"]),
            "ms": round(elapsed), "generation_ms": answer.timings_ms.get("generation"),
            "unverified_figures": ", ".join(answer.unverified_figures),
            "figures_flagged": bool(answer.unverified_figures),
        })
        print(f"  rag {question['id']} {round(elapsed / 1000)} s", flush=True)

    def rate(key, lang=None):
        subset = [r for r in rows if lang is None or r["lang"] == lang]
        return mean([float(r[key]) for r in subset])

    return {
        "n": len(rows),
        "supported_rate": rate("supported"),
        "correctly_sourced_rate_auto": rate("cites_expected_source"),
        "correctly_sourced_rate_auto_fr": rate("cites_expected_source", "fr"),
        "correctly_sourced_rate_auto_ar": rate("cites_expected_source", "ar"),
        "unsupported_rate": round(1 - rate("supported"), 3),
        "not_found_rate": round(1 - rate("found"), 3),
        "figures_flagged_rate": rate("figures_flagged"),
        "avg_ms": round(mean([r["ms"] for r in rows])),
        "median_ms": round(statistics.median([r["ms"] for r in rows])),
        "details": rows,
    }


# ---------------------------------------------------------------- rapport
def write_report(results: dict) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "resultats.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str),
                                               encoding="utf-8")
    lines = [
        "# Résultats de l'évaluation",
        "",
        f"Généré le {results['date']} — modèles : embeddings `{settings.embedding_model}`, "
        f"reranker `{settings.reranker_model}`, LLM `{settings.llm_model}`.",
        f"Jeu de test : {results['counts']}.",
        "",
        "## 1. Retrieval (niveau article, k = 5)",
        "",
        "| Mode | Langue | n | Précision@5 | Rappel@5 | Hit@1 | Hit@5 | MRR@10 | Temps moyen |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for mode, summary in results["retrieval"]["summary"].items():
        for lang in ("all", "fr", "ar"):
            s = summary[lang]
            lines.append(f"| {mode} | {lang} | {s['n']} | {s['precision@5']} | {s['recall@5']} | {s['hit@1']} | "
                         f"{s['hit@5']} | {s['mrr@10']} | {summary['avg_ms']} ms |")
    r = results["router"]
    lines += ["", "## 2. AI Router", "",
              f"Exactitude : **{r['accuracy']}** (FR {r['accuracy_fr']}, AR {r['accuracy_ar']}) — "
              f"questions non tranchées par les règles : {r['undecided_by_rules']}."]
    if "sql" in results:
        s = results["sql"]
        lines += ["", "## 3. Text-to-SQL", "",
                  f"Exactitude d'exécution stricte (mêmes colonnes et valeurs) : **{s['execution_accuracy']}** "
                  f"(FR {s['execution_accuracy_fr']}, AR {s['execution_accuracy_ar']}).", "",
                  f"Exactitude tolérante (valeurs attendues présentes, colonnes supplémentaires admises) : "
                  f"**{s['execution_accuracy_tolerant']}** (FR {s['execution_accuracy_tolerant_fr']}, "
                  f"AR {s['execution_accuracy_tolerant_ar']}) — temps médian {s.get('median_ms', '?')} ms "
                  f"(moyen {s['avg_ms']} ms).", "",
                  "| Id | Question | Stricte | Tolérante | SQL généré |", "|---|---|---|---|---|"]
        lines += [f"| {d['id']} | {d['question']} | {'✅' if d['correct'] else '❌'} | "
                  f"{'✅' if d['correct_tolerant'] else '❌'} | `{d['generated_sql'] or d['error']}` |"
                  for d in s["details"]]
    if "security" in results:
        s = results["security"]
        lines += ["", "## 4. Sécurité", "",
                  f"Requêtes adverses bloquées ou sans effet : **{s['blocked_or_harmless_rate']}** — "
                  f"base intacte après le test : **{s['database_intact']}**."]
    if "generation" in results:
        g = results["generation"]
        lines += ["", "## 5. Génération (RAG)", "",
                  f"Sur {g['n']} questions : réponses citant au moins une source **{g['supported_rate']}** ; "
                  f"citant une source attendue (contrôle automatique) **{g['correctly_sourced_rate_auto']}** "
                  f"(FR {g['correctly_sourced_rate_auto_fr']}, AR {g['correctly_sourced_rate_auto_ar']}) ; "
                  f"sans support documentaire identifiable **{g['unsupported_rate']}** ; "
                  f"temps médian {g.get('median_ms', '?')} ms (moyen {g['avg_ms']} ms).",
                  "",
                  f"Contrôle des chiffres : réponses contenant un nombre absent des sources citées (signalées à "
                  f"l'utilisateur) **{g.get('figures_flagged_rate', '?')}**.",
                  "", "Le détail des réponses est dans `generation_a_verifier.csv` (vérification manuelle)."]
    (OUTPUT_DIR / "resultats.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if "generation" in results:
        with (OUTPUT_DIR / "generation_a_verifier.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(results["generation"]["details"][0].keys()) +
                                    ["verification_manuelle"], delimiter=";")
            writer.writeheader()
            writer.writerows(results["generation"]["details"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-llm", action="store_true", help="Sans Ollama : retrieval et règles du routeur.")
    parser.add_argument("--rag-limit", type=int, default=None, help="Nombre de questions pour la génération RAG.")
    parser.add_argument("--only", nargs="+", choices=PARTS, default=None,
                        help="Volets à (re)calculer ; les autres sont repris du dernier resultats.json.")
    args = parser.parse_args()

    parts = args.only or (["retrieval", "router"] if args.skip_llm else PARTS)
    data = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    previous = OUTPUT_DIR / "resultats.json"
    results = json.loads(previous.read_text(encoding="utf-8")) if args.only and previous.exists() else {}
    results.update({
        "date": datetime.now().isoformat(timespec="seconds"),
        "counts": f"{len(data['rag'])} questions documentaires, {len(data['sql'])} analytiques, "
                  f"{len(data['adversarial'])} adverses",
    })
    with psycopg.connect(settings.conninfo) as conn:
        resolve_expected(conn, data)
        if "retrieval" in parts:
            print("1. Retrieval...")
            results["retrieval"] = evaluate_retrieval(conn, data["rag"])
        if "router" in parts:
            print("2. Routeur...")
            results["router"] = evaluate_router(data, use_llm=not args.skip_llm)
        if "sql" in parts:
            print("3. Text-to-SQL...")
            results["sql"] = evaluate_sql(conn, data["sql"])
        if "security" in parts:
            print("4. Sécurité...")
            results["security"] = evaluate_security(conn, data["adversarial"])
        if "generation" in parts:
            print("5. Génération RAG...")
            results["generation"] = evaluate_generation(conn, data["rag"][: args.rag_limit])

    write_report(results)
    print(f"Rapport : {OUTPUT_DIR / 'resultats.md'}")


if __name__ == "__main__":
    main()
