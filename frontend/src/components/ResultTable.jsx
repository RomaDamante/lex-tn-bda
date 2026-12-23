import { useLang } from "../lang.js";
import { label, locale } from "../i18n.js";

// Résultat chiffré d'une question statistique : un nombre mis en valeur,
// ou un tableau lisible (sans nom de colonne technique).
export default function ResultTable({ columns, rows }) {
  const { lang, t } = useLang();
  if (!rows?.length) return <p className="muted">{t.noRows}</p>;

  if (rows.length === 1 && columns.length === 1) {
    const value = rows[0][0];
    return <p className="big-number">{typeof value === "number" ? value.toLocaleString(locale(lang)) : String(value)}</p>;
  }

  const show = (value) => (value === null ? "—" : label(lang, String(value)) || String(value));
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>{columns.map((c) => <th key={c} scope="col">{c.replaceAll("_", " ")}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.join("|")}>
              {row.map((value, j) => <td key={columns[j]} dir="auto">{show(value)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
