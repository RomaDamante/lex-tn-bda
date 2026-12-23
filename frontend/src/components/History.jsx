import { useLang } from "../lang.js";
import { formatDate } from "../i18n.js";

// Frise chronologique d'un article : texte d'origine, modifications, version actuelle.
export default function History({ events }) {
  const { lang, t } = useLang();
  if (!events?.length) return null;
  return (
    <ol className="history">
      {events.map((event, i) => {
        const current = event.current || (i === events.length - 1 && event.action !== "note");
        return (
          <li key={`${event.reference}-${event.action}-${i}`} className={current ? "history-item current" : "history-item"}>
            <span className="history-year">{event.date ? formatDate(event.date, lang) : event.year || ""}</span>
            <span className="history-body">
              <strong>{t.historyActions[event.action] || event.action}</strong>
              <span dir="auto"> · {event.reference}</span>
              {current && <span className="history-badge">{t.historyCurrent}</span>}
              {event.detail && <small dir="auto">{event.detail}</small>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
