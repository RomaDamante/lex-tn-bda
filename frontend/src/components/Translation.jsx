import { useLang } from "../lang.js";
import Icon from "./Icon.jsx";

// Traduction française indicative d'un article dont le seul texte officiel est en arabe.
// Affichée sous le texte officiel, en français uniquement, avec l'avertissement.
export default function Translation({ text, language }) {
  const { lang, t } = useLang();
  if (!text || lang !== "fr" || language !== "ar") return null;
  return (
    <div className="translation" lang="fr">
      <p className="translation-label"><Icon name="globe" size={15} /> {t.translationTitle}</p>
      <p className="translation-text">{text}</p>
      <p className="translation-note">{t.translationNote}</p>
    </div>
  );
}
