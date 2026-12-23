import { useEffect, useRef, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { href } from "../router.js";
import { formatDate, label } from "../i18n.js";
import Icon from "../components/Icon.jsx";
import PageHero from "../components/PageHero.jsx";
import SourceCard from "../components/SourceCard.jsx";
import ResultTable from "../components/ResultTable.jsx";

// Renvois [1], [1, 2] de la réponse -> liens vers les articles cités (F7).
const CITATION_GROUP = /(\[\s*\d{1,2}(?:\s*[,،]\s*\d{1,2})*\s*\])/g;

function AnswerText({ text, onCite, lang }) {
  return (
    <div className="answer-text" dir="auto" lang={lang}>
      {text.split(CITATION_GROUP).map((part, i) => {
        if (!/^\[[\s\d,،]+\]$/.test(part)) return <span key={`t${i}`}>{part}</span>;
        return part.match(/\d{1,2}/g).map((n) => (
          <button key={`c${i}-${n}`} className="cite" onClick={() => onCite(Number(n))} aria-label={`Article ${n}`}>{n}</button>
        ));
      })}
    </div>
  );
}

function StatisticAnswer({ result }) {
  const { t } = useLang();
  if (result.blocked || result.error) {
    return <div className="answer-card"><p className="notice">{t.cannotProcess}</p></div>;
  }
  const single = result.rows.length === 1 && result.columns.length === 1;
  return (
    <div className="answer-card">
      <h2 className="answer-heading"><Icon name="dashboard" /> {t.resultTitle}</h2>
      <ResultTable columns={result.columns} rows={result.rows} />
      {!single && <AnswerText text={result.answer} onCite={() => {}} />}
    </div>
  );
}

function DocumentaryAnswer({ result, highlight, onCite }) {
  const { lang, t } = useLang();
  if (!result.found) {
    return (
      <div className="answer-card answer-empty">
        <Icon name="search" size={36} />
        <h2>{t.notFoundTitle}</h2>
        <p>{t.notFoundText}</p>
        <a className="btn btn-outline" href="#/textes">{t.nav.library}</a>
      </div>
    );
  }
  const cited = result.sources.filter((s) => s.cited);
  const others = result.sources.filter((s) => !s.cited);
  const main = cited.length ? cited : result.sources;
  // La réponse s'appuie-t-elle sur une version récente d'un article ?
  const recent = main.find((s) => s.valid_from && s.amended_by_reference);
  // Règle modifiée : la réponse donne la règle actuelle, l'ancienne reste consultable (historique).
  const changed = main.filter((s) => s.previous_version);

  return (
    <>
      <div className="answer-card">
        <h2 className="answer-heading"><Icon name="check" /> {t.answerTitle}</h2>
        {recent && (
          <p className="up-to-date">
            <Icon name="clock" size={18} />
            {t.upToDate(recent.amended_by_reference, formatDate(recent.valid_from, lang))}
          </p>
        )}
        {result.streaming && (
          <p className="writing" role="status">
            <span className="spinner small" aria-hidden="true" />
            {result.answer ? t.writingAnswer : t.readingArticles}
          </p>
        )}
        {result.french_only && <p className="notice notice-info" dir="auto">{t.frenchOnly}</p>}
        <AnswerText text={result.answer} onCite={onCite} lang={result.answer_language} />
        {!result.streaming && !result.supported && <p className="notice">{t.toVerify}</p>}
        {result.supported && result.unverified_figures?.length > 0 && (
          <p className="notice">{t.figuresToVerify(result.unverified_figures.join(", "))}</p>
        )}
      </div>

      {changed.length > 0 && (
        <aside className="rule-changed">
          <h2><Icon name="clock" size={20} /> {t.ruleChangedTitle}</h2>
          <p>{t.ruleChangedText(changed[0].amended_by_reference, formatDate(changed[0].valid_from, lang))}</p>
          {changed.map((s) => (
            <details key={s.previous_version.article_id}>
              <summary>{t.previousRule(s.previous_version.article_number, formatDate(s.previous_version.replaced_on, lang))}</summary>
              <div className="previous-text" dir="auto" lang={s.previous_version.language}>{s.previous_version.content}</div>
            </details>
          ))}
          <p className="transitional">{t.transitionalNote}</p>
        </aside>
      )}

      {result.recent_texts?.length > 0 && (
        <aside className="recent-box">
          <h2><Icon name="alert" size={20} /> {t.recentTitle}</h2>
          <p>{t.recentText(formatDate(result.recent_texts[0].code_updated_until, lang))}</p>
          <ul>
            {result.recent_texts.map((text) => (
              <li key={text.id}>
                <a href={`#/textes/${text.id}`} dir="auto">{text.title}</a>
                <small>{label(lang, text.document_type)} · {formatDate(text.publication_date, lang)}</small>
              </li>
            ))}
          </ul>
        </aside>
      )}
      <h2 className="section-title">{t.referencesTitle}</h2>
      <div className="source-list">
        {main.map((s) => <SourceCard key={s.chunk_id} source={s} index={s.index} highlighted={highlight === s.index} />)}
      </div>
      {cited.length > 0 && others.length > 0 && (
        <details className="related">
          <summary>{t.relatedTitle} ({others.length})</summary>
          <div className="source-list">
            {others.map((s) => <SourceCard key={s.chunk_id} source={s} index={s.index} highlighted={highlight === s.index} />)}
          </div>
        </details>
      )}
    </>
  );
}

export default function AskPage({ initialQuestion }) {
  const { t } = useLang();
  const [question, setQuestion] = useState(initialQuestion || "");
  const [answerLanguage, setAnswerLanguage] = useState("");
  const [loading, setLoading] = useState(false);   // recherche des articles
  const [writing, setWriting] = useState(false);   // rédaction de la réponse (affichage progressif)
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const [asked, setAsked] = useState("");
  const [highlight, setHighlight] = useState(null);
  const resultRef = useRef(null);

  async function submit(text = question) {
    const clean = text.trim();
    if (!clean || loading || writing) return;
    setQuestion(clean);
    setAsked(clean);
    setLoading(true);
    setError(null);
    setResult(null);
    setHighlight(null);
    setTimeout(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    // Affichage progressif : les articles trouvés s'affichent tout de suite, puis la
    // réponse s'écrit au fur et à mesure ; la réponse vérifiée remplace ensuite le brouillon.
    let draft = null;
    try {
      await api.askStream({ question: clean, answer_language: answerLanguage || null }, (event) => {
        if (event.type === "sources") {
          draft = { engine: "rag", found: true, supported: true, streaming: true, answer: "",
                    sources: event.sources, recent_texts: [], unverified_figures: [],
                    french_only: event.french_only, answer_language: event.answer_language };
          setResult(draft);
          setLoading(false);
          setWriting(true);
        } else if (event.type === "reset" && draft) {
          draft = { ...draft, answer: "" };     // nouvelle rédaction : le premier essai est effacé
          setResult(draft);
        } else if (event.type === "token" && draft) {
          draft = { ...draft, answer: draft.answer + event.text };
          setResult(draft);
        } else if (event.type === "final") {
          setResult(event.result);
        } else if (event.type === "error") {
          setResult(null);
          setError(t.serverDown);
        }
      });
    } catch (e) {
      setResult(null);
      setError(e.status === 0 || e.status >= 500 ? t.serverDown : t.error);
    } finally {
      setLoading(false);
      setWriting(false);
    }
  }

  // Question venue de l'accueil (#/question?q=...) : envoyée automatiquement.
  useEffect(() => {
    if (initialQuestion) void submit(initialQuestion);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function cite(n) {
    setHighlight(n);
    document.getElementById(`source-${n}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  return (
    <>
      <PageHero icon="question" title={t.askTitle} text={t.askText} />

      <div className="wrap page-grid">
        <div className="page-main">
          <form className="card ask-form" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
            <label htmlFor="question" className="field-label">{t.askLabel}</label>
            <textarea
              id="question"
              dir="auto"
              rows={4}
              value={question}
              maxLength={1000}
              placeholder={t.askPlaceholder}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void submit(); } }}
            />
            <div className="ask-actions">
              <label className="inline-field">
                {t.answerIn}
                <select value={answerLanguage} onChange={(e) => setAnswerLanguage(e.target.value)}>
                  <option value="">{t.answerSame}</option>
                  <option value="fr">Français</option>
                  <option value="ar">العربية</option>
                </select>
              </label>
              <button className="btn btn-red btn-large" type="submit" disabled={loading || writing || !question.trim()}>
                <Icon name="search" size={20} /> {t.askButton}
              </button>
            </div>
          </form>

          <div ref={resultRef} className="result-zone" aria-live="polite">
            {loading && (
              <div className="loading-card" role="status">
                <span className="spinner" aria-hidden="true" />
                <div><p className="loading-title">{t.searching}</p><p className="muted">{t.searchingHint}</p></div>
              </div>
            )}
            {error && <div className="alert" role="alert"><Icon name="alert" /> {error}</div>}
            {result && (
              <>
                <p className="asked"><span>{t.yourQuestion}</span><q dir="auto">{asked}</q></p>
                {result.engine === "text_to_sql"
                  ? <StatisticAnswer result={result} />
                  : <DocumentaryAnswer result={result} highlight={highlight} onCite={cite} />}
                <aside className="notice-box small">
                  <Icon name="alert" size={20} />
                  <div><strong>{t.noticeTitle}</strong><p>{t.notice}</p></div>
                </aside>
              </>
            )}
          </div>
        </div>

        <aside className="page-side">
          <div className="side-card">
            <h2>{t.examplesTitle}</h2>
            <ul className="example-list">
              {t.examples.map((q) => (
                <li key={q}><a href={href("question", { q })} dir="auto">{q}</a></li>
              ))}
            </ul>
          </div>
          <div className="side-card">
            <h2>{t.tipsTitle}</h2>
            <ul className="tip-list">{t.tips.map((tip) => <li key={tip}>{tip}</li>)}</ul>
          </div>
        </aside>
      </div>
    </>
  );
}
