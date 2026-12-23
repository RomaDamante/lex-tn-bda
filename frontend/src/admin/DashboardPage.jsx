import { useCallback, useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate, label, locale } from "../i18n.js";
import Icon from "../components/Icon.jsx";

function Kpi({ icon, value, name, tone = "" }) {
  const { lang } = useLang();
  return (
    <div className={`kpi ${tone}`}>
      <span className="kpi-icon"><Icon name={icon} size={22} /></span>
      <span className="kpi-value">{Number(value ?? 0).toLocaleString(locale(lang))}</span>
      <span className="kpi-name">{name}</span>
    </div>
  );
}

// Activité quotidienne : barres (questions) avec la part d'erreurs en rouge.
function ActivityChart({ days }) {
  const { lang, t } = useLang();
  const max = Math.max(1, ...days.map((d) => d.questions));
  return (
    <div className="chart" role="img" aria-label={t.admin.activity}>
      {days.map((d) => {
        const date = new Date(d.day);
        return (
          <div key={d.day} className="chart-col" title={`${formatDate(d.day, lang)} : ${d.questions} ${t.admin.questions}`}>
            <span className="chart-value">{d.questions || ""}</span>
            <div className="chart-bar" style={{ height: `${(d.questions / max) * 100}%` }}>
              {d.errors > 0 && <div className="chart-errors" style={{ height: `${(d.errors / d.questions) * 100}%` }} />}
            </div>
            <span className="chart-label">{date.getDate()}/{date.getMonth() + 1}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function DashboardPage() {
  const { lang, t } = useLang();
  const a = t.admin;
  const [stats, setStats] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    api.admin.stats().then((s) => { setStats(s); setError(null); }).catch(() => setError(t.serverDown));
  }, [t]);
  useEffect(load, [load]);

  if (error) return <div className="alert"><Icon name="alert" /> {error}</div>;
  if (!stats) return <div className="loading-card"><span className="spinner" /></div>;

  const { totals, models } = stats;
  const totalQuestions = stats.engines.reduce((s, e) => s + e.queries, 0) || 1;
  const services = [
    [a.modelNames.embedding, models.embedding, true],
    [a.modelNames.reranker, models.reranker, Boolean(models.reranker)],
    [a.modelNames.llm, models.model, models.ollama === "ok" && models.model_installed],
    [a.modelNames.sql, models.sql_model, models.ollama === "ok" && models.sql_model_installed],
  ];

  return (
    <div className="dashboard">
      <div className="toolbar"><button className="btn btn-outline" onClick={load}><Icon name="refresh" size={18} /> {a.refresh}</button></div>

      <div className="kpi-grid">
        <Kpi icon="book" value={totals.documents} name={a.kpi.documents} />
        <Kpi icon="file" value={totals.articles} name={a.kpi.articles} />
        <Kpi icon="database" value={totals.chunks} name={a.kpi.chunks} />
        <Kpi icon="question" value={totals.logged_queries} name={a.kpi.questions} tone="navy" />
        <Kpi icon="alert" value={totals.logged_errors} name={a.kpi.errors} tone={totals.logged_errors ? "red" : ""} />
        <Kpi icon="refresh" value={totals.articles_to_index} name={a.kpi.toIndex} tone={totals.articles_to_index ? "gold" : ""} />
      </div>

      <div className="dash-grid">
        <section className="panel span-2">
          <h2>{a.activity}</h2>
          <ActivityChart days={stats.daily} />
        </section>

        <section className="panel">
          <h2>{a.engines}</h2>
          <ul className="split-list">
            {stats.engines.map((e) => (
              <li key={e.engine_used}>
                <div className="split-head">
                  <span>{a.engineNames[e.engine_used] || e.engine_used}</span>
                  <strong>{e.queries}</strong>
                </div>
                <div className="split-bar"><span style={{ width: `${(e.queries / totalQuestions) * 100}%` }} /></div>
                <small className="muted">{a.medianTime} : {(e.median_ms / 1000).toFixed(1)} s</small>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel">
          <h2>{a.models}</h2>
          <ul className="service-status">
            {services.map(([name, model, ok]) => (
              <li key={name}>
                <span className={ok ? "dot dot-green" : "dot dot-red"} aria-hidden="true" />
                <span><strong>{name}</strong><small>{model}</small></span>
                <span className={ok ? "status-ok" : "status-ko"}>{ok ? a.online : a.offline}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel span-2">
          <h2>{a.recent}</h2>
          <ul className="recent-list">
            {stats.recent.map((r) => (
              <li key={r.id}>
                <span className={r.failed ? "dot dot-red" : "dot dot-green"} aria-hidden="true" />
                <span className="recent-question" dir="auto">{r.question}</span>
                <span className="recent-meta">{a.engineNames[r.engine_used]} · {formatDate(r.created_at, lang, true)}</span>
              </li>
            ))}
          </ul>
          <a className="panel-link" href="#/admin/journal">{a.nav.logs} →</a>
        </section>

        <section className="panel">
          <h2>{a.corpus}</h2>
          <table className="data-table compact">
            <thead><tr><th>{a.type}</th><th>{a.language}</th><th>{a.count}</th></tr></thead>
            <tbody>
              {stats.corpus.map((c) => (
                <tr key={c.document_type + c.language}>
                  <td>{label(lang, c.document_type)}</td><td>{label(lang, c.language)}</td>
                  <td>{c.documents.toLocaleString(locale(lang))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}
