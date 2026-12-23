// Navigation par l'adresse : #/textes/12?q=... — chaque page a sa propre adresse,
// le bouton « Retour » du navigateur et les favoris fonctionnent.
import { useEffect, useState } from "react";

export function parseHash(hash = window.location.hash) {
  const [path, queryString = ""] = hash.replace(/^#\/?/, "").split("?");
  const parts = path.split("/").filter(Boolean).map(decodeURIComponent);
  return { parts, query: Object.fromEntries(new URLSearchParams(queryString)) };
}

export function useRoute() {
  const [route, setRoute] = useState(() => parseHash());
  useEffect(() => {
    const onChange = () => {
      setRoute(parseHash());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export function href(path, query) {
  const search = query ? new URLSearchParams(Object.entries(query).filter(([, v]) => v)).toString() : "";
  return `#/${path}${search ? `?${search}` : ""}`;
}

export function navigate(path, query) {
  window.location.hash = href(path, query);
}
