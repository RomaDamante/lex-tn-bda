# Guide utilisateur — Lex·TN

Lex·TN permet de rechercher et d'interroger les textes juridiques tunisiens en **français** ou en **arabe**.
Le bouton en haut à droite (**العربية / Français**) change la langue de l'interface ; en arabe, toute la page
s'affiche de droite à gauche.

> Lex·TN est un outil de recherche documentaire : ses réponses ne sont pas des avis juridiques.
> Vérifiez toujours les textes sources ; seule la publication au Journal Officiel (JORT) fait foi.

## 1. Assistant — poser une question

Tapez votre question puis **Entrée** (ou **Envoyer**). Deux types de questions sont possibles :

| Type | Exemple | Ce que fait le système |
|---|---|---|
| Sur le **contenu** des textes | « Quelle est la durée du préavis de licenciement ? » · « ما هي شروط الترشح لرئاسة الجمهورية؟ » | Retrouve les articles pertinents et rédige une réponse **à partir de ces seuls articles** |
| **Analytique** sur le corpus | « Combien de lois relatives au travail ont été publiées entre 2020 et 2025 ? » · « كم عدد القوانين الصادرة سنة 2022؟ » | Construit une requête sur la base de données et affiche le résultat |

Le système choisit seul le bon moteur (indiqué au-dessus de la réponse). Vous pouvez l'imposer avec la liste
**Moteur**, et choisir la **langue de la réponse** : une question en arabe peut recevoir une réponse en français
et inversement.

Les **codes** (travail, pénal, route, fiscalité, douanes) ne sont disponibles **qu'en français** dans le corpus.
Une question en arabe sur un code reçoit donc une réponse **en français**, précédée d'une note en arabe : la
réponse reste ainsi fidèle au texte de la loi (une traduction automatique par le modèle changeait des chiffres et
des termes). Les questions sur la **Constitution** et sur la **loi n° 2025-9** reçoivent une réponse en arabe.

**Lire une réponse documentaire**

- Les numéros entre crochets **[1]**, **[2]** renvoient aux sources listées sous la réponse : cliquez dessus pour
  afficher la source correspondante.
- Chaque source indique le texte et l'article (ex. *Code du travail – Article 14 bis*), le type, la référence et la
  langue. **Voir l'article complet** affiche le texte intégral ; **Source officielle** ouvre la page d'origine.
- Un bandeau orange signale une réponse sans citation, ou l'absence de texte pertinent : dans ce cas, le système
  préfère ne pas répondre plutôt qu'inventer.

**Lire une réponse analytique** : la requête SQL générée est affichée (elle est toujours exécutée en lecture
seule) avec le tableau de résultats. Toute demande de modification (« supprime… », « modifie… ») est refusée.

Le traitement peut prendre quelques dizaines de secondes : le modèle de langage fonctionne sur l'ordinateur, sans
service en ligne.

## 2. Recherche — trouver des passages

Saisissez des mots-clés ou une question, puis choisissez le **mode** :

- **Lexicale** : les passages contenant **tous** les mots saisis (guillemets pour une expression exacte,
  `-mot` pour exclure un mot) ;
- **Sémantique** : les passages de **même sens**, même avec d'autres mots, et dans l'autre langue ;
- **Hybride** (recommandé) : combinaison des deux, puis reclassement par pertinence.

Les **filtres** limitent la recherche à un type de texte, un domaine, une langue ou une période.

## 3. Corpus — parcourir les textes

- Recherchez un texte par son **titre** ou son **numéro** (ex. `66-27`, `2019-15`), filtrez par type, domaine,
  langue et années. **Texte intégral disponible** n'affiche que les textes dont les articles sont consultables
  (codes et Constitution) ; les autres textes sont décrits par leurs métadonnées.
- Ouvrez un texte pour lire ses articles ; le champ **N° d'article** retrouve un article précis (ex. `14`,
  `5 bis`, `6-4`).
- La rubrique **Liens avec d'autres textes** indique les textes qui le modifient, l'abrogent, l'appliquent, etc.

## 4. Administration

Réservée aux administrateurs. L'espace n'apparaît pas sur le site public : il s'ouvre à l'adresse
`http://localhost:5173/#/admin`, avec un identifiant et un mot de passe (premier compte : `ADMIN_USERNAME` /
`ADMIN_PASSWORD` de `infra/.env`). Il permet :

- **État du corpus** : nombre de documents, d'articles, de passages indexés, par type et par langue ;
- **Indexation** : indexer les articles en attente ou tout réindexer, avec suivi de la progression ;
- **Importer un document** au format JSON (titre, type, référence, date, langue, domaine, adresse source,
  articles) ; il est indexé automatiquement ;
- **Journal des requêtes** : questions posées, moteur, temps de réponse, erreurs et requêtes bloquées ;
- **Modèles** : modèles utilisés et état du serveur Ollama.

Exemple de document à importer :

```json
{
  "document_title": "Loi n° 2024-01 relative à ...",
  "document_type": "loi",
  "reference_number": "Loi n° 2024-01",
  "publication_date": "2024-01-15",
  "language": "fr",
  "domain": "social",
  "source_url": "https://lois.tn/doc/123456",
  "articles": [
    {"article_number": "Article premier", "content": "..."},
    {"article_number": "Article 2", "content": "..."}
  ]
}
```
