import { useEffect, useMemo, useState } from "react";
import { STRINGS } from "./i18n.js";
import { LangContext } from "./lang.js";
import { parseHash, useRoute } from "./router.js";
import PublicLayout from "./components/PublicLayout.jsx";
import AdminApp from "./admin/AdminApp.jsx";
import HomePage from "./pages/HomePage.jsx";
import AskPage from "./pages/AskPage.jsx";
import SearchPage from "./pages/SearchPage.jsx";
import LibraryPage from "./pages/LibraryPage.jsx";
import DocumentPage from "./pages/DocumentPage.jsx";
import AboutPage from "./pages/AboutPage.jsx";

// Langue : ?lang=ar dans l'adresse (lien partagé), sinon la dernière choisie.
function readLang() {
  const fromUrl = parseHash().query.lang;
  if (fromUrl === "fr" || fromUrl === "ar") return fromUrl;
  try {
    return localStorage.getItem("lang") || "fr";
  } catch {
    return "fr";
  }
}

// Page publique correspondant à l'adresse ; la partie administrateur a sa propre mise en page.
function publicPage({ parts, query }) {
  const routeKey = JSON.stringify(query);
  switch (parts[0]) {
    case "question":
      return { active: "ask", page: <AskPage key={routeKey} initialQuestion={query.q} /> };
    case "recherche":
      return { active: "search", page: <SearchPage key={routeKey} initial={query} /> };
    case "textes":
      return parts[1]
        ? { active: "library", page: <DocumentPage key={parts[1]} id={Number(parts[1])} /> }
        : { active: "library", page: <LibraryPage key={routeKey} initial={query} /> };
    case "a-propos":
      return { active: "about", page: <AboutPage /> };
    default:
      return { active: "home", page: <HomePage /> };
  }
}

export default function App() {
  const [lang, setLang] = useState(readLang);
  const route = useRoute();
  const t = STRINGS[lang];

  useEffect(() => {
    // Arabe : tout le site s'affiche de droite à gauche
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    try { localStorage.setItem("lang", lang); } catch { /* préférence non mémorisée */ }
    // L'adresse suit la langue choisie : sinon un « ?lang=fr » resté dans l'adresse
    // ramenait le site en français à l'actualisation de la page ou dans un lien partagé.
    const [path, search = ""] = window.location.hash.split("?");
    const params = new URLSearchParams(search);
    if (params.has("lang") && params.get("lang") !== lang) {
      params.set("lang", lang);
      window.history.replaceState(null, "", `${path}?${params.toString()}`);
    }
  }, [lang]);

  // Lien ouvert alors que le site est déjà affiché (#/...?lang=ar) : la langue de l'adresse s'applique.
  useEffect(() => {
    const fromUrl = route.query.lang;
    if ((fromUrl === "fr" || fromUrl === "ar") && fromUrl !== lang) setLang(fromUrl);
  }, [route.query.lang]); // eslint-disable-line react-hooks/exhaustive-deps

  const context = useMemo(() => ({ lang, t, setLang }), [lang, t]);

  if (route.parts[0] === "admin") {
    document.title = `${t.admin.area} — ${t.brand}`;
    return (
      <LangContext.Provider value={context}>
        <AdminApp section={route.parts[1]} />
      </LangContext.Provider>
    );
  }

  const { active, page } = publicPage(route);
  const siteTitle = `${t.brand} · ${t.brandSubtitle}`;
  document.title = active === "home" ? siteTitle : `${t.nav[active]} — ${siteTitle}`;
  return (
    <LangContext.Provider value={context}>
      <PublicLayout active={active}>{page}</PublicLayout>
    </LangContext.Provider>
  );
}
