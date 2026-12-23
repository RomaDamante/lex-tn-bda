import { useEffect, useState } from "react";
import { useLang } from "../lang.js";
import Flag from "./Flag.jsx";
import Icon from "./Icon.jsx";

const NAV = [
  ["home", "#/"],
  ["ask", "#/question"],
  ["search", "#/recherche"],
  ["library", "#/textes"],
  ["about", "#/a-propos"],
];

function LangToggle({ dark = false }) {
  const { lang, setLang } = useLang();
  return (
    <div className={dark ? "lang-toggle dark" : "lang-toggle"} role="group" aria-label="Langue / اللغة">
      <button className={lang === "fr" ? "active" : ""} onClick={() => setLang("fr")} lang="fr">Français</button>
      <button className={lang === "ar" ? "active" : ""} onClick={() => setLang("ar")} lang="ar">العربية</button>
    </div>
  );
}

// Mise en page du site public : bandeau officiel, en-tête, menu, pied de page.
// Aucun lien vers l'administration : elle n'est accessible que par son adresse (#/admin).
export default function PublicLayout({ active, children }) {
  const { t } = useLang();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => setMenuOpen(false), [active]);

  return (
    <div className="public">
      <a className="skip-link" href="#contenu">{t.skip}</a>

      <div className="topbar">
        <div className="wrap topbar-inner">
          <span className="republic"><Flag width={22} /> {t.republic}</span>
          <LangToggle dark />
        </div>
      </div>
      <div className="flag-line" aria-hidden="true" />

      <header className="site-header">
        <div className="wrap header-inner">
          <a className="logo" href="#/">
            <Flag width={54} className="logo-flag" />
            <span>
              <span className="logo-name">Lex<span className="logo-dot">·</span>TN</span>
              <span className="logo-sub">{t.brandSubtitle}</span>
            </span>
          </a>

          <button
            className="menu-button"
            aria-expanded={menuOpen}
            aria-controls="main-nav"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Icon name={menuOpen ? "close" : "menu"} /> <span>{t.menu}</span>
          </button>

          <nav id="main-nav" className={menuOpen ? "main-nav open" : "main-nav"} aria-label={t.menu}>
            {NAV.map(([key, link]) => (
              <a key={key} href={link} className={active === key ? "active" : ""} aria-current={active === key ? "page" : undefined}>
                {t.nav[key]}
              </a>
            ))}
            <div className="mobile-only"><LangToggle /></div>
          </nav>
        </div>
      </header>

      <main id="contenu">{children}</main>

      <footer className="site-footer">
        <div className="wrap">
          <div className="footer-cols">
            <div>
              <div className="footer-logo"><Flag width={34} /> <span>Lex·TN</span></div>
              <p>{t.footerAbout}</p>
            </div>
            <div>
              <h2>{t.footerNav}</h2>
              <ul>{NAV.map(([key, link]) => <li key={key}><a href={link}>{t.nav[key]}</a></li>)}</ul>
            </div>
            <div>
              <h2>{t.footerSources}</h2>
              <ul>
                <li><a href="https://lois.tn" target="_blank" rel="noreferrer">lois.tn</a></li>
                <li>{t.jort}</li>
              </ul>
            </div>
          </div>
          <p className="footer-notice">{t.notice}</p>
          <div className="footer-bottom">{t.footerProject}</div>
        </div>
      </footer>
    </div>
  );
}
