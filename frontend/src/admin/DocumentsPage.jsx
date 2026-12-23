import { useCallback, useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate, label } from "../i18n.js";
import Icon from "../components/Icon.jsx";

function IndexingPanel() {
  const { t } = useLang();
  const a = t.admin;
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => api.admin.indexStatus().then(setStatus).catch(() => setError(t.serverDown)), [t]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (status?.state !== "running") return undefined;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [status?.state, load]);

  async function start(reset) {
    if (reset && !window.confirm(a.reindexConfirm)) return;
    try {
      await api.admin.index({ reset });
      setTimeout(load, 500);
    } catch (e) {
      setError(e.message);
    }
  }

  const running = status?.state === "running";
  const progress = running && status.total ? Math.round((status.done / status.total) * 100) : null;

  return (
    <section className="panel">
      <h2><Icon name="refresh" /> {a.indexing}</h2>
      {status && <p className={`state state-${status.state}`}>{a.indexStates[status.state]}</p>}
      {progress !== null && (
        <div className="progress">
          <progress value={status.done} max={status.total} aria-label={a.indexing} />
          <em>{status.done} / {status.total} ({progress} %)</em>
        </div>
      )}
      {status?.report && <p className="muted">{status.report.chunks} · {status.report.seconds} s</p>}
      {status?.error && <p className="alert">{status.error}</p>}
      {error && <p className="alert">{error}</p>}
      <div className="button-row">
        <button className="btn btn-navy" disabled={running} onClick={() => start(false)}>{a.startIndexing}</button>
        <button className="btn btn-outline" disabled={running} onClick={() => start(true)}>{a.reindexAll}</button>
      </div>
    </section>
  );
}

function ImportPanel({ onImported }) {
  const { t } = useLang();
  const a = t.admin;
  const [json, setJson] = useState("");
  const [message, setMessage] = useState(null);

  async function readFile(e) {
    const file = e.target.files?.[0];
    if (file) setJson(await file.text());
  }

  async function submit() {
    setMessage(null);
    try {
      await api.admin.importDocument(JSON.parse(json));
      setMessage({ ok: true, text: a.imported });
      setJson("");
      onImported();
    } catch (e) {
      setMessage({ ok: false, text: e instanceof SyntaxError ? `JSON : ${e.message}` : e.message });
    }
  }

  return (
    <section className="panel">
      <h2><Icon name="upload" /> {a.import}</h2>
      <p className="muted">{a.importText}</p>
      <label className="btn btn-outline file-button">
        <Icon name="file" size={18} /> {a.importFile}
        <input type="file" accept=".json,application/json" onChange={readFile} hidden />
      </label>
      <textarea className="code-area" rows={7} dir="ltr" value={json} onChange={(e) => setJson(e.target.value)}
        placeholder='{"document_title": "...", "document_type": "loi", "language": "fr", "source_url": "...", "articles": [{"article_number": "Article 1", "content": "..."}]}' />
      {message && <p className={message.ok ? "success" : "alert"}>{message.text}</p>}
      <button className="btn btn-red" disabled={!json.trim()} onClick={submit}>{a.importButton}</button>
    </section>
  );
}

export default function DocumentsPage() {
  const { lang, t } = useLang();
  const a = t.admin;
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [message, setMessage] = useState(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => api.documents({ q, page, page_size: 10 }).then(setData).catch(() => setData(null)), 300);
    return () => clearTimeout(timer);
  }, [q, page, version]);

  async function remove(doc) {
    if (!window.confirm(a.deleteConfirm(doc.title))) return;
    try {
      await api.admin.deleteDocument(doc.id);
      setMessage(a.deleted);
      setVersion(version + 1);
    } catch (e) {
      setMessage(e.message);
    }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="admin-stack">
      <div className="dash-grid two">
        <IndexingPanel />
        <ImportPanel onImported={() => setVersion(version + 1)} />
      </div>

      <section className="panel">
        <h2><Icon name="database" /> {a.documentsList}</h2>
        <div className="input-icon">
          <Icon name="search" size={20} />
          <input dir="auto" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder={t.titleOrNumber} aria-label={t.titleOrNumber} />
        </div>
        {message && <p className="success">{message}</p>}
        {data && (
          <>
            <p className="results-count">{t.documentsCount(data.total)}</p>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>{a.type}</th><th>{a.columns.title}</th><th>{a.columns.date}</th><th>{t.articlesCount}</th><th /></tr></thead>
                <tbody>
                  {data.items.map((d) => (
                    <tr key={d.id}>
                      <td><span className="tag">{label(lang, d.document_type)}</span></td>
                      <td dir="auto"><a href={`#/textes/${d.id}`} target="_blank" rel="noreferrer">{d.title}</a></td>
                      <td>{formatDate(d.publication_date, lang)}</td>
                      <td>{d.article_count}</td>
                      <td><button className="icon-button danger" onClick={() => remove(d)} aria-label={a.delete} title={a.delete}><Icon name="trash" size={18} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <nav className="pager">
              <button className="btn btn-outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t.previous}</button>
              <span>{t.page(page, pages)}</span>
              <button className="btn btn-outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t.next}</button>
            </nav>
          </>
        )}
      </section>
    </div>
  );
}
