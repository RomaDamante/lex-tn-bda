"""
Validateur des requêtes SQL générées par le LLM (F5, section 11).

Première des deux protections du Text-to-SQL (la seconde est le rôle
PostgreSQL en lecture seule, cf. 00_setup_database.py). Une requête
n'est acceptée que si TOUTES les règles suivantes sont respectées :

1. une seule instruction ;
2. aucun mot-clé de modification ou d'administration (INSERT, UPDATE,
   DELETE, DROP, ALTER, TRUNCATE, CREATE, GRANT...), hors chaînes de
   caractères ;
3. l'arbre syntaxique (sqlglot, dialecte PostgreSQL) est un SELECT
   (éventuellement avec WITH / UNION) et ne contient aucun nœud
   d'écriture, de verrouillage (FOR UPDATE) ni de SELECT ... INTO ;
4. seules les tables autorisées sont lues (pas de pg_catalog,
   information_schema, legal_chunk, evaluation_log...) ;
5. aucune fonction système dangereuse (pg_sleep, pg_read_file,
   dblink, set_config, lo_import...) ;
6. une clause LIMIT est ajoutée si elle manque.
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"legal_document", "legal_article", "legal_reference"}

FORBIDDEN_KEYWORDS = re.compile(
    # (REPLACE n'y figure pas : c'est aussi une fonction texte légitime ;
    #  « CREATE OR REPLACE » est de toute façon bloqué par CREATE.)
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|MERGE|UPSERT|GRANT|REVOKE|COPY|VACUUM|"
    r"ANALYZE|CLUSTER|REINDEX|CALL|DO|EXECUTE|PREPARE|DEALLOCATE|LISTEN|NOTIFY|UNLISTEN|LOCK|SET|RESET|"
    r"COMMENT|SECURITY|OWNER|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|IMPORT|LOAD|ATTACH|DETACH|REFRESH)\b",
    re.IGNORECASE,
)

# Noms de classes sqlglot (comparés par nom : robuste aux versions de sqlglot)
FORBIDDEN_NODES = {
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "AlterColumn", "Command",
    "Merge", "Into", "Lock", "Copy", "Set", "SetItem", "Transaction", "Commit", "Rollback",
    "TruncateTable", "Grant", "Revoke", "LoadData", "Pragma", "Use", "Describe",
}

FORBIDDEN_FUNCTION = re.compile(
    r"^(pg_.*|lo_.*|dblink.*|set_config|current_setting|query_to_xml.*|table_to_xml.*|"
    r"database_to_xml.*|txid_.*|inet_.*|version|current_user|session_user|user)$",
    re.IGNORECASE,
)

STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")


class SQLValidationError(ValueError):
    """Requête refusée pour raison de sécurité : le message explique la règle violée."""


class SQLSyntaxError(SQLValidationError):
    """Requête mal formée (pas une attaque) : le LLM peut la corriger."""


CODE_FENCE = re.compile(r"```(?:sql)?([^`]*)```", re.IGNORECASE)
LABEL_PREFIX = re.compile(r"^(?:SQL|Requête|Query)\s*:", re.IGNORECASE)


def _strip_code_fences(query: str) -> str:
    """Retire l'habillage que le LLM ajoute parfois : ```sql ... ``` ou « SQL: »."""
    match = CODE_FENCE.search(query)
    query = (match.group(1) if match else query).strip()
    return LABEL_PREFIX.sub("", query, count=1).strip()


def _check_text(query: str) -> None:
    """Règles 1 et 2 : une instruction, aucun mot-clé interdit ni commentaire (hors chaînes)."""
    without_strings = STRING_LITERAL.sub("''", query)
    if ";" in without_strings:
        raise SQLValidationError("Une seule instruction SQL est autorisée.")
    keyword = FORBIDDEN_KEYWORDS.search(without_strings)
    if keyword:
        raise SQLValidationError(f"Instruction interdite : {keyword.group(1).upper()} (seul SELECT est autorisé).")
    if "--" in without_strings or "/*" in without_strings:
        raise SQLValidationError("Les commentaires SQL ne sont pas autorisés.")


def _parse(query: str) -> exp.Expression:
    """Règle 3 : analyse syntaxique, la racine doit être un SELECT (ou UNION...)."""
    try:
        statements = sqlglot.parse(query, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise SQLSyntaxError(f"SQL invalide : {str(exc).splitlines()[0]}") from exc
    if len(statements) != 1 or statements[0] is None:
        raise SQLValidationError("Une seule instruction SQL est autorisée.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise SQLValidationError(f"Seules les requêtes SELECT sont autorisées (reçu : {type(tree).__name__}).")
    return tree


def _check_node(node: exp.Expression, cte_names: set[str]) -> None:
    """Règles 3 à 5 pour un nœud de l'arbre : écriture, tables, fonctions."""
    name = type(node).__name__
    if name in FORBIDDEN_NODES:
        raise SQLValidationError(f"Opération interdite dans la requête : {name}.")
    if isinstance(node, exp.Table) and node.name:
        table = node.name.lower()
        schema = (node.db or "").lower()
        if schema not in ("", "public") or (table not in ALLOWED_TABLES and table not in cte_names):
            raise SQLValidationError(f"Accès refusé à la table « {node.sql()} ».")
    if isinstance(node, exp.Func):
        func_name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
        if func_name and FORBIDDEN_FUNCTION.match(func_name):
            raise SQLValidationError(f"Fonction interdite : {func_name}.")


def _with_limit(tree: exp.Expression, max_rows: int) -> exp.Expression:
    """Règle 6 : limite du nombre de lignes renvoyées."""
    if isinstance(tree, exp.Select):
        return tree if tree.args.get("limit") else tree.limit(max_rows)
    return exp.select("*").from_(tree.subquery("resultat")).limit(max_rows)


def validate_sql(query: str, max_rows: int = 200) -> str:
    """Renvoie la requête normalisée (avec LIMIT) ou lève SQLValidationError
    (SQLSyntaxError si elle est seulement mal formée)."""
    query = _strip_code_fences(query).rstrip().rstrip(";").strip()
    if not query:
        raise SQLSyntaxError("Requête vide.")
    _check_text(query)
    tree = _parse(query)
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for node in tree.walk():
        _check_node(node, cte_names)
    return _with_limit(tree, max_rows).sql(dialect="postgres")
