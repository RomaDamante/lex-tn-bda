import { useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate, label, linkLabel } from "../i18n.js";
import Icon from "../components/Icon.jsx";
import History from "../components/History.jsx";
import Translation from "../components/Translation.jsx";

// Un article du texte : version (date, loi), contenu, historique à la demande.
function LawArticle({ article }) {
  const { lang, t } = useLang();
  const [history, setHistory] = useState(null);
  const [open, setOpen] = useState(false);
  const recent = Boolean(article.valid_from && article.amended_by_reference);

  async function toggleHistory() {
    if (!history) setHistory((await api.article(article.id)).history);
    setOpen(!open);
  }

  return (
    <article className={recent ? "law-article law-article-new" : "law-article"}>
      <div className="law-article-head">
        <h2 dir="auto">{article.article_number}</h2>
        {recent && (
          <span className="version-tag version-new">
            <Icon name="check" size={15} /> {t.versionCurrent(formatDate(article.valid_from, lang), article.amended_by_reference)}
          </span>
        )}
      </div>
      <p dir="auto">{article.content}</p>
      <Translation text={article.translation_fr} language={article.language} />
      {article.note && <p className="notice small" dir="auto">{article.note}</p>}
      {(article.has_previous_versions || article.note || /(Modifié|Ajouté|Abrogé)/i.test(article.content.slice(0, 200))) && (
        <button className="link-button" onClick={() => void toggleHistory()} aria-expanded={open}>
          <Icon name="clock" size={15} /> {open ? t.historyHide : t.historyShow}
        </button>
      )}
      {open && history && <div className="history-box"><History events={history} /></div>}
    </article>
  );
}

// Lecture d'un texte : articles en vigueur (accès direct par numéro, F2),
// historique des modifications, textes liés.
export default function DocumentPage({ id }) {
  const { lang, t } = useLang();
  const [doc, setDoc] = useState(null);
  const [article, setArticle] = useState("");
  const [tab, setTab] = useState("articles");
  const [error, setError] = useState(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      api.document(id, article)
        .then((d) => { setDoc(d); setError(null); })
        .catch((e) => setError(e.status === 404 ? t.notFoundTitle : e.status === 0 || e.status >= 500 ? t.serverDown : t.error));
    }, 250);
    return () => clearTimeout(timer);
  }, [id, article, t]);

  if (error) return <div className="wrap section"><div className="alert" role="alert"><Icon name="alert" /> {error}</div></div>;
  if (!doc) return <div className="wrap section"><div className="loading-card"><span className="spinner" /></div></div>;

  const amendments = doc.latest_amendments || [];
  // Lois intégrées APRÈS la date du texte consolidé (nouvelles versions d'articles, ex. loi n° 2025-9)
  const laterIntegrated = amendments.filter(
    (a) => a.integrated && doc.updated_until && a.publication_date > doc.updated_until,
  );

  return (
    <>
      <section className="doc-hero">
        <div className="wrap">
          <a className="breadcrumb" href="#/textes"><Icon name="arrow" size={16} className="flip-ltr" /> {t.nav.library}</a>
          <span className="doc-type">{label(lang, doc.document_type)}</span>
          <h1 dir="auto">{doc.title}</h1>
          <div className="doc-facts">
            {doc.reference_number && <span dir="auto"><Icon name="file" size={16} /> {doc.reference_number}</span>}
            {doc.publication_date && <span><Icon name="clock" size={16} /> {t.publishedOn} {formatDate(doc.publication_date, lang)}</span>}
            {doc.domain && <span><Icon name="scale" size={16} /> {label(lang, doc.domain)}</span>}
            {doc.source_url && (
              <a href={doc.source_url} target="_blank" rel="noreferrer"><Icon name="external" size={16} /> {t.officialSource}</a>
            )}
          </div>
          {doc.updated_until && (
            <p className="updated-until"><Icon name="refresh" size={16} /> {t.updatedUntil(formatDate(doc.updated_until, lang))}
              {laterIntegrated.length > 0 && <> + <bdi>{laterIntegrated.map((a) => a.reference_number).join(", ")}</bdi></>}
            </p>
          )}
          {amendments.length > 0 && (
            <div className="tabs" role="tablist">
              <button role="tab" aria-selected={tab === "articles"} className={tab === "articles" ? "active" : ""} onClick={() => setTab("articles")}>
                {t.tabArticles}
              </button>
              <button role="tab" aria-selected={tab === "history"} className={tab === "history" ? "active" : ""} onClick={() => setTab("history")}>
                {t.tabHistory} ({amendments.length})
              </button>
            </div>
          )}
        </div>
      </section>

      <div className="wrap page-grid">
        <div className="page-main">
          {tab === "history" ? (
            <section>
              <h2 className="section-title">{t.amendmentsTitle}</h2>
              <p className="muted">{t.amendmentsText}</p>
              <ul className="amendment-list">
                {amendments.map((a) => (
                  <li key={a.id}>
                    <span className="amendment-date">{formatDate(a.publication_date, lang)}</span>
                    <a href={`#/textes/${a.id}`} dir="auto">{a.title}</a>
                    <span className={a.integrated ? "tag tag-green" : "tag tag-gold"}>{a.integrated ? t.integrated : t.notIntegrated}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <>
              {(doc.articles.length > 0 || article) && (
                <div className="input-icon article-finder">
                  <Icon name="search" size={20} />
                  <input dir="auto" value={article} onChange={(e) => setArticle(e.target.value)} placeholder={t.findArticle} aria-label={t.findArticle} />
                </div>
              )}
              {doc.articles.length === 0 && !article && (
                <div className="card empty-doc">
                  <Icon name="file" size={36} />
                  <p>{t.metadataOnly}</p>
                  {doc.source_url && <a className="btn btn-outline" href={doc.source_url} target="_blank" rel="noreferrer">{t.officialSource}</a>}
                </div>
              )}
              <div className="article-list">
                {doc.articles.map((a) => <LawArticle key={a.id} article={a} />)}
              </div>
            </>
          )}
        </div>

        {doc.references.length > 0 && (
          <aside className="page-side">
            <div className="side-card">
              <h2>{t.linkedTexts}</h2>
              <ul className="linked-list">
                {doc.references.slice(0, 30).map((r) => (
                  <li key={`${r.direction}-${r.reference_type}-${r.id}`}>
                    <span className="linked-type">{linkLabel(lang, r.direction, r.reference_type)}</span>
                    <a href={`#/textes/${r.id}`} dir="auto">{r.title}</a>
                  </li>
                ))}
              </ul>
            </div>
          </aside>
        )}
      </div>
    </>
  );
}
