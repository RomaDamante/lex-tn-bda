import { useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api, session } from "../api.js";
import Flag from "../components/Flag.jsx";
import Icon from "../components/Icon.jsx";
import LoginPage from "./LoginPage.jsx";
import DashboardPage from "./DashboardPage.jsx";
import DocumentsPage from "./DocumentsPage.jsx";
import LogsPage from "./LogsPage.jsx";
import UsersPage from "./UsersPage.jsx";

const SECTIONS = [
  ["dashboard", "tableau-de-bord", "dashboard", DashboardPage],
  ["documents", "documents", "database", DocumentsPage],
  ["logs", "journal", "list", LogsPage],
  ["users", "utilisateurs", "users", UsersPage],
];

// Espace administrateur (section 5.2) : séparé du site public, accessible
// uniquement par son adresse (#/admin) et après connexion.
export default function AdminApp({ section }) {
  const { lang, t, setLang } = useLang();
  const [user, setUser] = useState(() => session.get());
  const [menuOpen, setMenuOpen] = useState(false);

  // Vérifie au chargement que la session est toujours valide côté serveur.
  useEffect(() => {
    if (!user) return;
    api.me().catch(() => { session.clear(); setUser(null); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => setMenuOpen(false), [section]);

  function logout() {
    session.clear();
    setUser(null);
    window.location.hash = "#/admin";
  }

  if (!user) return <LoginPage onLogin={setUser} />;

  const current = SECTIONS.find(([, path]) => path === section) || SECTIONS[0];
  const [currentKey, , , Page] = current;

  return (
    <div className="admin">
      <aside className={menuOpen ? "admin-sidebar open" : "admin-sidebar"}>
        <a className="admin-logo" href="#/admin">
          <Flag width={34} />
          <span><strong>Lex·TN</strong><small>{t.admin.area}</small></span>
        </a>
        <nav aria-label={t.admin.area}>
          {SECTIONS.map(([key, path, icon]) => (
            <a key={key} href={`#/admin/${path}`} className={key === currentKey ? "active" : ""} aria-current={key === currentKey ? "page" : undefined}>
              <Icon name={icon} size={20} /> {t.admin.nav[key]}
            </a>
          ))}
        </nav>
        <div className="admin-sidebar-bottom">
          <a href="#/"><Icon name="home" size={20} /> {t.admin.backToSite}</a>
          <button onClick={logout}><Icon name="logout" size={20} /> {t.admin.logout}</button>
        </div>
      </aside>

      <div className="admin-main">
        <header className="admin-topbar">
          <button className="admin-menu-button" onClick={() => setMenuOpen(!menuOpen)} aria-label={t.menu}>
            <Icon name={menuOpen ? "close" : "menu"} />
          </button>
          <h1>{t.admin.nav[currentKey]}</h1>
          <div className="admin-user">
            <button className="admin-lang" onClick={() => setLang(lang === "fr" ? "ar" : "fr")}>{lang === "fr" ? "العربية" : "Français"}</button>
            <span className="admin-avatar" aria-hidden="true">{(user.full_name || user.username).slice(0, 1).toUpperCase()}</span>
            <span className="admin-username">{user.full_name || user.username}</span>
          </div>
        </header>
        <div className="admin-content">
          <Page currentUser={user} />
        </div>
      </div>
    </div>
  );
}
