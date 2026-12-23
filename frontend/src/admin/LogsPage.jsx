import { Fragment, useCallback, useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate } from "../i18n.js";
import Icon from "../components/Icon.jsx";

// Journal des questions (F8, traçabilité section 11) : la seule page où les
// détails techniques (moteur, SQL généré, erreurs) sont visibles.
export default function LogsPage() {
  const { lang, t } = useLang();
  const a = t.admin;
  const [engine, setEngine] = useState("");
  const [errorsOnly, setErrorsOnly] = useState(false);
  const [rows, setRows] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    api.admin.logs({ limit: 100, engine, errors_only: errorsOnly || undefined })
      .then((r) => { setRows(r); setError(null); })
      .catch(() => setError(t.serverDown));
  }, [engine, errorsOnly, t]);
  useEffect(load, [load]);

  function status(row) {
    if (row.error?.startsWith("BLOQUÉ")) return <span className="tag tag-gold">{a.blocked}</span>;
    if (row.error) return <span className="tag tag-red">{a.failed}</span>;
    return <span className="tag tag-green">{a.ok}</span>;
  }

  return (
    <section className="panel">
      <div className="filter-bar">
        <select value={engine} onChange={(e) => setEngine(e.target.value)} aria-label={a.columns.engine}>
          <option value="">{a.logsFilter.all}</option>
          <option value="rag">{a.engineNames.rag}</option>
          <option value="text_to_sql">{a.engineNames.text_to_sql}</option>
        </select>
        <label className="checkbox"><input type="checkbox" checked={errorsOnly} onChange={(e) => setErrorsOnly(e.target.checked)} /> {a.logsFilter.errorsOnly}</label>
        <button className="btn btn-outline" onClick={load}><Icon name="refresh" size={18} /> {a.refresh}</button>
      </div>
      {error && <p className="alert">{error}</p>}
      {rows && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{a.columns.date}</th><th>{a.columns.question}</th><th>{a.columns.engine}</th>
                <th>{a.columns.time}</th><th>{a.columns.status}</th><th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <Fragment key={r.id}>
                  <tr className={open === r.id ? "row-open" : ""}>
                    <td className="nowrap">{formatDate(r.created_at, lang, true)}</td>
                    <td dir="auto">{r.question}</td>
                    <td>{a.engineNames[r.engine_used] || r.engine_used}</td>
                    <td className="nowrap">{r.response_time_ms != null ? `${(r.response_time_ms / 1000).toFixed(1)} s` : "—"}</td>
                    <td>{status(r)}</td>
                    <td><button className="link-button" onClick={() => setOpen(open === r.id ? null : r.id)}>{a.details}</button></td>
                  </tr>
                  {open === r.id && (
                    <tr className="row-details">
                      <td colSpan={6}>
                        {r.final_answer && <><h3>{a.answer}</h3><p dir="auto">{r.final_answer}</p></>}
                        {r.generated_sql && <><h3>{a.sql}</h3><pre className="code-block" dir="ltr">{r.generated_sql}</pre></>}
                        {r.error && <><h3>{a.error}</h3><p className="alert">{r.error}</p></>}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
