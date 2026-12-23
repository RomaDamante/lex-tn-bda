// Langue courante (français / arabe), partagée par toutes les pages.
import { createContext, useContext } from "react";
import { STRINGS } from "./i18n.js";

export const LangContext = createContext({ lang: "fr", t: STRINGS.fr, setLang: () => {} });
export const useLang = () => useContext(LangContext);
