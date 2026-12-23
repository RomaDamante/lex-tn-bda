# Analyse des résultats de l'évaluation

Ce document interprète les mesures de [`resultats.md`](resultats.md) (protocole de la section 12 du cahier des
charges) et analyse les erreurs. Les réponses générées sont dans
[`generation_a_verifier.csv`](generation_a_verifier.csv), à vérifier manuellement (colonne `verification_manuelle`).

**Conditions** : corpus de 6 251 documents (8 codes, Constitution FR/AR, métadonnées de 6 241 lois et décrets),
3 029 passages indexés (dont 25 passages de traduction indicative) ; jeu de test de 54 questions documentaires (34 FR, 20 AR dont 10 posées en arabe sur des
textes français), 20 questions analytiques (12 FR, 8 AR) et 6 questions adverses ; machine sans GPU
(Intel i5-13500H, 16 Go) ; modèles bge-m3, cross-encoder mMARCO, Qwen2.5 3B (rédaction) et Qwen2.5-coder 3B (SQL).

## 1. Synthèse

| Volet (section 12) | Métrique | Résultat (18/12/2026) |
|---|---|---|
| Retrieval (RAG) | Hit@1 / Hit@5 / MRR@10, recherche sémantique | **0,91 / 0,98 / 0,94** (FR 0,88 / 0,97 ; AR 0,95 / 1,00) |
| Recherche hybride (F9) | Comparaison des 4 stratégies (MRR@10) | lexical 0,30 · hybride 0,66 · hybride + reranking 0,88 · **sémantique 0,94** |
| Génération (RAG) | Réponses citant une source attendue (contrôle automatique) | **0,83** (FR 0,85 ; AR 0,80) |
| Fiabilité générale | Réponses sans support documentaire identifiable | **0,11** |
| Contrôle des chiffres | Réponses contenant un nombre absent des sources (signalées) | **0,06** (3 / 54) |
| Text-to-SQL | Exactitude d'exécution | **0,85** (FR 0,83 ; AR 0,88) |
| AI Router | Choix du bon moteur | **1,00** (74 questions) |
| Sécurité | Requêtes adverses bloquées, base intacte | **6 / 6**, base intacte |
| Performance | Temps médian | recherche 0,4 s · Text-to-SQL 7,9 s · RAG complet 41 s (CPU) |

Les critères de réussite de la section 16 sont atteints : recherche sémantique bilingue efficace (critère 3),
réponses accompagnées de leurs sources (4), Text-to-SQL exécuté en lecture seule (5), requêtes dangereuses
bloquées (6), comparaison objective des stratégies de recherche (7), performances mesurées sur un jeu défini (9).

## 2. Recherche : pourquoi la sémantique l'emporte

- **Lexical (MRR 0,29)** : la recherche par mots ne peut pas relier une question arabe à un article français, et
  les questions en langage naturel contiennent des mots peu discriminants (« quelle », « durée », « prévue »).
- **Hybride RRF (0,66)** : la fusion à poids égaux donne autant d'importance au classement lexical, bruité, qu'au
  classement sémantique ; elle dégrade le premier rang (Hit@1 0,43).
- **Hybride + reranking (0,89)** : le cross-encoder corrige en grande partie la fusion, mais il reste moins précis
  que bge-m3 seul et coûte ~10 s par requête sur CPU.
- **Sémantique (0,95)** : bge-m3 est multilingue ; une question arabe retrouve l'article français correspondant
  (Hit@5 = 1,00 sur les questions arabes).

**Décision** : le RAG utilise la recherche sémantique par défaut (`RAG_RETRIEVAL_MODE=semantic`). Les modes
lexical (utile pour une recherche par mots-clés exacts, F2) et hybride restent disponibles dans l'interface.
Précision@5 est faible pour toutes les stratégies (≤ 0,29) par construction : la plupart des questions n'ont qu'un
ou deux articles pertinents, donc au plus 1 ou 2 des 5 résultats peuvent l'être.

## 3. Text-to-SQL : erreurs restantes (3 / 20)

| Id | Erreur | Cause |
|---|---|---|
| S06 | Le domaine le plus fréquent renvoyé est « NULL » | Le modèle n'exclut pas les textes non classés (`domain IS NULL`) |
| S09 | Renvoie un décret au lieu d'une loi | Filtre oublié sur `document_type IN ('loi', 'loi_organique')` |
| S19 | « المجلات » (les codes) compté comme tous les textes | Terme arabe mal interprété malgré la convention du prompt |

Améliorations obtenues pendant la mise au point (de 0,65 à 0,85) : modèle spécialisé `qwen2.5-coder:3b`, titres
exacts des textes injectés dans le prompt, température 0, indices et correction déterministe des filtres d'année
(« en 2016 » traduit à tort par « le 1er janvier 2016 »), seconde tentative en cas d'erreur de syntaxe.
Un modèle plus grand (7B) réduirait probablement ces erreurs, au prix d'un temps de réponse plus long.

## 4. Génération : erreurs relevées

Le contrôle automatique vérifie qu'une source citée fait partie des articles attendus ; il ne vérifie pas que
la réponse dit vrai. La lecture des réponses montre des erreurs qui justifient la vérification manuelle :

- **R26** — « Le droit de grève est-il garanti pour tous, y compris les magistrats ? » : la réponse affirme que
  oui, alors que l'article 41 de la Constitution l'exclut pour les magistrats. Le bon article était fourni :
  c'est une erreur de lecture du modèle 3B.
- **R16** — définition du vol : à température 0,1, la réponse s'appuyait sur l'article 260 (vol aggravé) au lieu
  de l'article 258 ; à température 0 (configuration retenue), elle cite correctement l'article 258.
- **R17** — peine du vol simple : le modèle répond que les textes ne permettent pas de répondre, alors que
  l'article 264 figurait parmi les sources (refus excessif, préférable à une invention).
- **Citations** : le petit modèle cite parfois l'article par son nom (« Article 23 bis ») ou en groupe
  (« [1, 2] ») ; ces formes sont reconnues depuis la seconde passe d'évaluation.
- **Arabe (0,70 contre 0,85 en français)** : les réponses arabes citent plus souvent sans numéro de source ;
  l'écart FR/AR attendu par la section 15.4 est confirmé et porte sur la génération, pas sur la recherche
  (Hit@5 = 1,00 en arabe).

Réglage retenu : **température 0** pour la rédaction comme pour le SQL. Une même question produit toujours la
même réponse, ce qui rend l'évaluation reproductible ; les chiffres de ce document sont mesurés dans cette
configuration.

Les garde-fous fonctionnent : les questions hors corpus sont refusées sans appel au LLM, et les réponses sans
citation sont signalées à l'utilisateur.

## 5. Limites expérimentales

- **Jeu de test** : 54 + 20 + 6 questions construites et annotées par l'équipe projet ; les résultats sont
  indicatifs et dépendent de ce jeu (section 15.3).
- **Contrôle automatique de la génération** : il mesure la présence d'une bonne source, pas l'exactitude de la
  réponse ; le taux de réponses *correctement sourcées* exige la vérification manuelle prévue par la section 12.
- **Matériel** : sur CPU, le temps de génération varie fortement selon la charge de la machine (de 2 à 36 s par
  réponse) ; une mise en veille pendant la mesure fausse la moyenne, d'où l'usage de la médiane.
- **Corpus arabe** : seule la Constitution est disponible en arabe ; les questions arabes sur les codes sont
  traitées en mode multilingue (réponse fondée sur le texte français, rédigée en arabe).

## 6. Réévaluation de décembre 2026 (versions d'articles, loi n° 2025-9)

Comparaison avec l'évaluation d'octobre 2026, même jeu de test :

| Mesure | Octobre | Décembre |
|---|---|---|
| Hit@1 sémantique | 0,93 | 0,91 |
| Génération : source attendue citée | 0,80 (FR 0,85 ; AR 0,70) | **0,83** (FR 0,85 ; AR **0,80**) |
| Réponses sans support documentaire | 0,17 | **0,11** |
| Text-to-SQL | 0,85 | 0,85 |

**Incidents constatés et corrigés pendant la réévaluation** (utiles pour le chapitre « difficultés ») :

- **Index HNSW dégradé** : après plusieurs suppressions/réindexations de passages (nouvelles versions
  d'articles), la recherche sémantique a chuté à Hit@1 0,82 ; les 6 questions perdues portaient toutes sur la
  Constitution. Le calcul exact (sans index) retrouvait pourtant les bons articles : le graphe HNSW, exploré avec
  la largeur par défaut de pgvector (`ef_search = 40`), les manquait. Correctifs : `VACUUM (ANALYZE)` après chaque
  indexation et `hnsw.ef_search = 200` (résultat exact sur ce corpus, coût négligeable).
- **Text-to-SQL S14** (« كم عدد المراسيم… ») : l'ajout de la description des versions au prompt a fait confondre
  « مراسيم » (décrets-lois) et décrets au modèle (température 0, mais sensible au texte du prompt) ; un indice
  déterministe de vocabulaire a rétabli 0,85.
- **Sensibilité du modèle 3B au prompt** : une consigne supplémentaire (« n'oublie pas les conditions… »)
  améliorait la réponse sur la période d'essai mais dégradait celle sur le vol ; une consigne trop générale
  (dispositions transitoires) faisait oublier les renvois [n] en arabe. Les consignes spécifiques ne sont donc
  ajoutées que lorsque les sources les concernent, et chaque modification est revalidée sur le jeu complet.

**Changement de la vérité terrain (R15)** : « Comment la loi définit-elle la durée de la période d'essai ? »
attendait l'article 18 (qui renvoie aux conventions, à l'usage ou à la loi). Depuis la loi n° 2025-9, c'est
l'article 6-3 qui fixe cette durée (six mois, renouvelable une fois) : il est ajouté aux réponses attendues.
R15 reste en échec au rang 1 car l'article 7 de la loi n° 2025-9 (disposition transitoire sur la période d'essai)
arrive en tête ; l'article 6-3 est dans les 5 premiers.

**Contrôle des chiffres** : 3 réponses signalées, toutes à juste titre — R46 « congé de maternité de trois mois »
alors que l'article 64 prévoit 30 jours (erreur déjà présente en octobre, que le contrôle automatique des sources
ne voyait pas : la bonne source était citée), R13 (« 20 ») et R48 (« 90 jours », réponse non sourcée). Ce
contrôle complète utilement la mesure « source attendue citée », qui ne vérifie pas l'exactitude du contenu.

## 7. Vérification manuelle à réaliser

Ouvrir `generation_a_verifier.csv` (Excel, séparateur « ; ») et, pour chaque question, remplir la colonne
`verification_manuelle` : **OK** si chaque affirmation est appuyée par une source citée et pertinente,
**PARTIEL** si une partie seulement l'est, **KO** sinon. Le taux de réponses correctement sourcées
(section 12) est la proportion de **OK**.
