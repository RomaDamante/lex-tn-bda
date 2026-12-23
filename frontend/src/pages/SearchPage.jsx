import { useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { navigate } from "../router.js";
import { label } from "../i18n.js";
import Icon from "../components/Icon.jsx";
import PageHero from "../components/PageHero.jsx";
import SourceCard from "../components/SourceCard.jsx";

const TEXT_TYPES = ["constitution", "code"];
const DOMAINS = ["constitutionnel", "social", "penal", "fiscal", "douane", "transport"];

// Recherche d'articles (F2, F3, F9). Les critères sont dans l'adresse (#/recherche?q=...),
// la page peut donc être partagée ou mise en favori.
export default function SearchPage({ initial }) {
  const { lang, t } = useLang();
  const [form, setForm] = useState({
    q: initial.q || "", document_type: initial.type || "", domain: initial.domaine || "", language: initial.langue || "",
  });
  const exact = initial.exact === "1";
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [data, setData] = useState(null);

  useEffect(() => {
    if (!initial.q) return;
    setLoading(true);
    api.search({ q: initial.q, document_type: initial.type, domain: initial.domaine, language: initial.langue,
                 mode: exact ? "lexical" : "semantic", k: 15 })
      .then(setData)
      .catch((e) => setError(e.status === 0 || e.status >= 500 ? t.serverDown : t.error))
      .finally(() => setLoading(false));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function go(next = {}) {
    const values = { ...form, ...next };
    if (!values.q.trim()) {
      document.getElementById("search-q")?.focus();
      return;
    }
    navigate("recherche", {
      q: values.q.trim(), type: values.document_type, domaine: values.domain, langue: values.language,
      exact: (next.exact ?? exact) ? "1" : "",
    });
  }

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  return (
    <>
      <PageHero icon="search" title={t.searchTitle} text={t.searchText}>
        <form className="hero-search compact" onSubmit={(e) => { e.preventDefault(); go(); }} role="search">
          <Icon name="search" size={22} className="hero-search-icon" />
          <label htmlFor="search-q" className="visually-hidden">{t.searchTitle}</label>
          <input id="search-q" dir="auto" value={form.q} onChange={set("q")} placeholder={t.searchPlaceholder} maxLength={500} />
          <button className="btn btn-red" type="submit">{t.searchButton}</button>
        </form>
      </PageHero>

      <div className="wrap section">
        <div className="filter-bar">
          <select aria-label={t.allTexts} value={form.document_type} onChange={(e) => { set("document_type")(e); go({ document_type: e.target.value }); }}>
            <option value="">{t.allTexts}</option>
            {TEXT_TYPES.map((v) => <option key={v} value={v}>{label(lang, v)}</option>)}
          </select>
          <select aria-label={t.allDomains} value={form.domain} onChange={(e) => { set("domain")(e); go({ domain: e.target.value }); }}>
            <option value="">{t.allDomains}</option>
            {DOMAINS.map((v) => <option key={v} value={v}>{label(lang, v)}</option>)}
          </select>
          <select aria-label={t.allLanguages} value={form.language} onChange={(e) => { set("language")(e); go({ language: e.target.value }); }}>
            <option value="">{t.allLanguages}</option>
            <option value="fr">{label(lang, "fr")}</option>
            <option value="ar">{label(lang, "ar")}</option>
          </select>
          <label className="checkbox">
            <input type="checkbox" checked={exact} onChange={(e) => go({ exact: e.target.checked })} />
            {t.exactWords}
          </label>
        </div>

        {!initial.q && <p className="empty-state"><Icon name="search" size={40} />{t.searchEmpty}</p>}
        {loading && <div className="loading-card" role="status"><span className="spinner" aria-hidden="true" /></div>}
        {error && <div className="alert" role="alert"><Icon name="alert" /> {error}</div>}
        {data && !loading && (
          <div aria-live="polite">
            <p className="results-count">{data.count ? t.resultsCount(data.count) : t.noResults}</p>
            <div className="source-list">{data.results.map((r) => <SourceCard key={r.chunk_id} source={r} />)}</div>
          </div>
        )}
      </div>
    </>
  );
}
