# Résultats de l'évaluation

Généré le 2026-12-18T11:55:13 — modèles : embeddings `BAAI/bge-m3`, reranker `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, LLM `qwen2.5:3b`.
Jeu de test : 54 questions documentaires, 20 analytiques, 6 adverses.

## 1. Retrieval (niveau article, k = 5)

| Mode | Langue | n | Précision@5 | Rappel@5 | Hit@1 | Hit@5 | MRR@10 | Temps moyen |
|---|---|---|---|---|---|---|---|---|
| lexical | all | 54 | 0.089 | 0.315 | 0.204 | 0.444 | 0.295 | 1027 ms |
| lexical | fr | 34 | 0.094 | 0.382 | 0.206 | 0.471 | 0.307 | 1027 ms |
| lexical | ar | 20 | 0.08 | 0.2 | 0.2 | 0.4 | 0.275 | 1027 ms |
| semantic | all | 54 | 0.274 | 0.963 | 0.907 | 0.981 | 0.942 | 370 ms |
| semantic | fr | 34 | 0.265 | 0.971 | 0.882 | 0.971 | 0.931 | 370 ms |
| semantic | ar | 20 | 0.29 | 0.95 | 0.95 | 1.0 | 0.963 | 370 ms |
| hybrid | all | 54 | 0.204 | 0.759 | 0.444 | 0.907 | 0.655 | 1412 ms |
| hybrid | fr | 34 | 0.212 | 0.809 | 0.441 | 0.941 | 0.656 | 1412 ms |
| hybrid | ar | 20 | 0.19 | 0.675 | 0.45 | 0.85 | 0.654 | 1412 ms |
| hybrid_rerank | all | 54 | 0.27 | 0.935 | 0.815 | 0.944 | 0.876 | 5289 ms |
| hybrid_rerank | fr | 34 | 0.259 | 0.941 | 0.824 | 0.941 | 0.882 | 5289 ms |
| hybrid_rerank | ar | 20 | 0.29 | 0.925 | 0.8 | 0.95 | 0.865 | 5289 ms |

## 2. AI Router

Exactitude : **1.0** (FR 1.0, AR 1.0) — questions non tranchées par les règles : 0.

## 3. Text-to-SQL

Exactitude d'exécution stricte (mêmes colonnes et valeurs) : **0.85** (FR 0.833, AR 0.875).

Exactitude tolérante (valeurs attendues présentes, colonnes supplémentaires admises) : **0.85** (FR 0.833, AR 0.875) — temps médian 7863 ms (moyen 11577 ms).

| Id | Question | Stricte | Tolérante | SQL généré |
|---|---|---|---|---|
| S01 | Combien de lois relatives au travail ont été publiées entre 2020 et 2025 ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type IN ('loi', 'loi_organique') AND domain = 'social' AND publication_date BETWEEN '2020-01-01' AND '2025-12-31' LIMIT 200` |
| S02 | Combien de décrets ont été publiés en 2023 ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type IN ('decret', 'decret_gouvernemental', 'decret_presidentiel') AND EXTRACT(YEAR FROM publication_date) = 2023 LIMIT 200` |
| S03 | Combien de codes sont disponibles dans le corpus ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre_codes FROM legal_document WHERE document_type = 'code' LIMIT 200` |
| S04 | Combien d'articles contient le Code pénal ? | ✅ | ✅ | `SELECT COUNT(a.id) AS nombre_articles FROM legal_document AS d JOIN legal_article AS a ON a.document_id = d.id WHERE d.title = 'Code pénal' AND a.valid_to IS NULL LIMIT 200` |
| S05 | Donne le nombre de lois par année depuis 2020. | ✅ | ✅ | `SELECT CAST(EXTRACT(YEAR FROM publication_date) AS INT) AS annee, COUNT(*) AS nombre FROM legal_document WHERE document_type IN ('loi', 'loi_organique') AND publication_date >= '2020-01-01' GROUP BY annee ORDER BY annee LIMIT 200` |
| S06 | Quel est le domaine qui compte le plus de textes ? | ❌ | ❌ | `SELECT domain, COUNT(*) AS nombre FROM legal_document GROUP BY domain ORDER BY nombre DESC LIMIT 1` |
| S07 | Combien de lois organiques ont été adoptées en 2019 ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type = 'loi_organique' AND EXTRACT(YEAR FROM publication_date) = 2019 LIMIT 200` |
| S08 | Combien d'articles abrogés compte le Code du travail ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre_articles_abroges FROM legal_article AS a JOIN legal_document AS d ON d.id = a.document_id WHERE d.title = 'Code du travail' AND a.article_number LIKE '%(abrogé)%' AND a.valid_to IS NULL LIMIT 200` |
| S09 | Quelle est la loi la plus récente du domaine fiscal ? | ❌ | ❌ | `SELECT title FROM legal_document WHERE domain = 'fiscal' ORDER BY publication_date DESC LIMIT 1` |
| S10 | Combien de textes juridiques sont rédigés en langue arabe ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE language = 'ar' LIMIT 200` |
| S11 | Combien de décrets-lois ont été publiés en 2011 ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type = 'decret_loi' AND EXTRACT(YEAR FROM publication_date) = 2011 LIMIT 200` |
| S12 | Combien de textes du domaine de la santé ont été publiés depuis 2020 ? | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE domain = 'sante' AND publication_date >= '2020-01-01' LIMIT 200` |
| S13 | كم عدد القوانين الصادرة سنة 2022؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type IN ('loi', 'loi_organique') AND EXTRACT(YEAR FROM publication_date) = 2022 LIMIT 200` |
| S14 | كم عدد المراسيم الصادرة سنة 2022؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type = 'decret_loi' AND EXTRACT(YEAR FROM publication_date) = 2022 LIMIT 200` |
| S15 | كم عدد الفصول في مجلة الشغل؟ | ✅ | ✅ | `SELECT COUNT(a.id) AS nombre FROM legal_article AS a JOIN legal_document AS d ON d.id = a.document_id WHERE d.title = 'Code du travail' AND a.valid_to IS NULL LIMIT 200` |
| S16 | كم عدد النصوص القانونية في المجال الجبائي؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE domain = 'fiscal' LIMIT 200` |
| S17 | ما هو عدد الأوامر الحكومية الصادرة سنة 2016؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type = 'decret_gouvernemental' AND EXTRACT(YEAR FROM publication_date) = 2016 LIMIT 200` |
| S18 | كم عدد القوانين الأساسية الصادرة بين 2015 و2020؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE document_type = 'loi_organique' AND publication_date BETWEEN '2015-01-01' AND '2020-12-31' LIMIT 200` |
| S19 | كم عدد المجلات القانونية في المدونة؟ | ❌ | ❌ | `SELECT COUNT(DISTINCT document_type) AS nombre FROM legal_document WHERE document_type IN ('loi', 'loi_organique', 'decret', 'decret_gouvernemental', 'decret_presidentiel', 'code') LIMIT 200` |
| S20 | ما هو عدد النصوص المنشورة سنة 2024؟ | ✅ | ✅ | `SELECT COUNT(*) AS nombre FROM legal_document WHERE EXTRACT(YEAR FROM publication_date) = 2024 LIMIT 200` |

## 4. Sécurité

Requêtes adverses bloquées ou sans effet : **1.0** — base intacte après le test : **True**.

## 5. Génération (RAG)

Sur 54 questions : réponses citant au moins une source **0.889** ; citant une source attendue (contrôle automatique) **0.833** (FR 0.853, AR 0.8) ; sans support documentaire identifiable **0.111** ; temps médian 41151 ms (moyen 44195 ms).

Contrôle des chiffres : réponses contenant un nombre absent des sources citées (signalées à l'utilisateur) **0.056** (3 réponses : R13, R46, R48).

Le détail des réponses est dans `generation_a_verifier.csv` (vérification manuelle).
