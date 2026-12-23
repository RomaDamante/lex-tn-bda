import { useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate, label, locale } from "../i18n.js";
import Icon from "../components/Icon.jsx";
import PageHero from "../components/PageHero.jsx";

const LIST_TYPES = ["loi", "loi_organique", "decret_loi", "decret", "decret_gouvernemental", "decret_presidentiel", "code", "constitution"];
const DOMAINS = ["constitutionnel", "social", "penal", "fiscal", "douane", "transport", "sante", "banque", "investissement", "foncier", "finances_publiques"];

// Bibliothèque (F2) : textes consultables en entier, puis références des lois et décrets.
export default function LibraryPage({ initial }) {
  const { lang, t } = useLang();
  const [featured, setFeatured] = useState([]);
  const [filters, setFilters] = useState({ q: "", document_type: "", domain: initial.domaine || "", year_from: "", year_to: "" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.facets().then((f) => setFeatured(f.full_text_documents)).catch(() => setFeatured([]));
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      api.documents({ ...filters, page, page_size: 12 })
        .then((d) => { setData(d); setError(null); })
        .catch((e) => setError(e.status === 0 || e.status >= 500 ? t.serverDown : t.error));
    }, 300);
    return () => clearTimeout(timer);
  }, [filters, page, t]);

  const set = (key) => (e) => { setFilters({ ...filters, [key]: e.target.value }); setPage(1); };
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHero icon="book" title={t.libraryTitle} text={t.libraryText} />

      <div className="wrap section">
        <h2 className="section-title">{t.featuredTitle}</h2>
        <div className="code-grid">
          {featured.map((d) => (
            <a key={d.id} className="code-card" href={`#/textes/${d.id}`}>
              <span className="code-icon"><Icon name={d.title.toLowerCase().includes("constitution") || d.title.includes("دستور") ? "landmark" : "book"} /></span>
              <span className="code-title" dir="auto">{d.title}</span>
              <span className="code-meta">{d.article_count.toLocaleString(locale(lang))} {t.articlesCount} · {label(lang, d.language)}</span>
            </a>
          ))}
        </div>

        <h2 className="section-title">{t.allLawsTitle}</h2>
        <div className="filter-bar">
          <div className="input-icon grow">
            <Icon name="search" size={20} />
            <input dir="auto" value={filters.q} onChange={set("q")} placeholder={t.titleOrNumber} aria-label={t.titleOrNumber} />
          </div>
          <select value={filters.document_type} onChange={set("document_type")} aria-label={t.allTexts}>
            <option value="">{t.allTexts}</option>
            {LIST_TYPES.map((v) => <option key={v} value={v}>{label(lang, v)}</option>)}
          </select>
          <select value={filters.domain} onChange={set("domain")} aria-label={t.allDomains}>
            <option value="">{t.allDomains}</option>
            {DOMAINS.map((v) => <option key={v} value={v}>{label(lang, v)}</option>)}
          </select>
          <input type="number" className="year" min="1900" max="2100" value={filters.year_from} onChange={set("year_from")} placeholder={t.yearFrom} aria-label={t.yearFrom} />
          <input type="number" className="year" min="1900" max="2100" value={filters.year_to} onChange={set("year_to")} placeholder={t.yearTo} aria-label={t.yearTo} />
        </div>

        {error && <div className="alert" role="alert"><Icon name="alert" /> {error}</div>}
        {data && (
          <>
            <p className="results-count">{t.documentsCount(data.total)}</p>
            <ul className="law-list">
              {data.items.map((d) => (
                <li key={d.id}>
                  <a className="law-row" href={`#/textes/${d.id}`}>
                    <span className="law-type">{label(lang, d.document_type)}</span>
                    <span className="law-body">
                      <span className="law-title" dir="auto">{d.title}</span>
                      <span className="law-meta">
                        {d.publication_date && <span><Icon name="clock" size={15} /> {formatDate(d.publication_date, lang)}</span>}
                        {d.domain && <span>{label(lang, d.domain)}</span>}
                        {d.article_count > 0 && <span className="tag-green">{d.article_count} {t.articlesCount}</span>}
                      </span>
                    </span>
                    <Icon name="arrow" size={20} className="law-arrow flip-rtl" />
                  </a>
                </li>
              ))}
            </ul>
            <nav className="pager" aria-label="Pagination">
              <button className="btn btn-outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t.previous}</button>
              <span>{t.page(page, pages)}</span>
              <button className="btn btn-outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t.next}</button>
            </nav>
          </>
        )}
      </div>
    </>
  );
}
