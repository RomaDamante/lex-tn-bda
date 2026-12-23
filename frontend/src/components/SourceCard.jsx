import { useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate, label } from "../i18n.js";
import Icon from "./Icon.jsx";
import History from "./History.jsx";
import Translation from "./Translation.jsx";

// Un article de loi présenté à l'utilisateur (F7) : référence exacte, version
// (en vigueur depuis quand, par quelle loi), extrait, article complet, historique.
export default function SourceCard({ source, index, highlighted }) {
  const { lang, t } = useLang();
  const [article, setArticle] = useState(null);
  const [open, setOpen] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState(null);

  async function toggle() {
    try {
      if (!open && !article) setArticle(await api.article(source.article_id));
      setOpen(!open);
    } catch (e) {
      setError(e.message);
    }
  }

  const recentVersion = Boolean(source.valid_from && source.amended_by_reference);
  const history = source.history || article?.history;

  return (
    <article id={index ? `source-${index}` : undefined} className={highlighted ? "source-card highlighted" : "source-card"}>
      <header className="source-head">
        {index && <span className="source-number" aria-hidden="true">{index}</span>}
        <div>
          <h3 className="source-title" dir="auto">
            <span className="source-article">{source.article_number}</span>
            <span className="source-doc">{source.document_title}</span>
          </h3>
          <p className="source-meta">
            {label(lang, source.document_type)}
            {source.reference_number && <> · <bdi>{source.reference_number}</bdi></>}
          </p>
        </div>
      </header>

      <p className={recentVersion ? "version-tag version-new" : "version-tag"}>
        <Icon name={recentVersion ? "check" : "book"} size={16} />
        {recentVersion
          ? t.versionCurrent(formatDate(source.valid_from, lang), source.amended_by_reference)
          : t.versionConsolidated}
        {source.language === "ar" && lang === "fr" && <span className="version-lang"> · {t.officialArabic}</span>}
      </p>

      <p className="source-text" dir="auto">{open && article ? article.content : source.content}</p>
      <Translation text={source.translation_fr} language={source.language} />

      <div className="source-actions">
        <button className="link-button" onClick={() => void toggle()} aria-expanded={open}>
          {open ? t.hideArticle : t.readArticle}
        </button>
        {history?.length > 1 && (
          <button className="link-button" onClick={() => setShowHistory(!showHistory)} aria-expanded={showHistory}>
            <Icon name="clock" size={15} /> {showHistory ? t.historyHide : t.historyShow}
          </button>
        )}
        {source.source_url && (
          <a href={source.source_url} target="_blank" rel="noreferrer">{t.officialSource} ↗</a>
        )}
      </div>
      {showHistory && (
        <div className="history-box">
          <h4>{t.historyTitle}</h4>
          <History events={history} />
        </div>
      )}
      {error && <p className="alert small">{t.error}</p>}
    </article>
  );
}
