import { useState } from "react";
import { useLang } from "../lang.js";
import { href, navigate } from "../router.js";
import Icon from "../components/Icon.jsx";

const SERVICES = [
  ["ask", "question", "question"],
  ["search", "search", "recherche"],
  ["library", "book", "textes"],
];

// Accueil : présentation courte et accès aux services. Les services eux-mêmes
// sont sur leurs propres pages.
export default function HomePage() {
  const { t } = useLang();
  const [question, setQuestion] = useState("");

  function submit(e) {
    e.preventDefault();
    // Champ vide : le bouton reste actif (un bouton grisé semble cassé) et place le curseur dans le champ.
    if (question.trim()) navigate("question", { q: question.trim() });
    else document.getElementById("home-question")?.focus();
  }

  return (
    <>
      <section className="hero">
        <div className="wrap">
          <span className="hero-badge"><Icon name="scale" size={18} /> {t.homeBadge}</span>
          <h1>{t.homeTitle}</h1>
          <p className="hero-lead">{t.homeText}</p>

          <form className="hero-search" onSubmit={submit} role="search">
            <Icon name="search" size={24} className="hero-search-icon" />
            <label htmlFor="home-question" className="visually-hidden">{t.askLabel}</label>
            <input
              id="home-question"
              dir="auto"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder={t.quickPlaceholder}
              maxLength={1000}
            />
            <button type="submit" className="btn btn-red">{t.quickButton}</button>
          </form>

          <div className="popular">
            <span>{t.popular}</span>
            {t.popularQuestions.map(([text, q]) => (
              <a key={text} href={href("question", { q })} dir="auto">{text}</a>
            ))}
          </div>
        </div>
      </section>

      <section className="trust">
        <div className="wrap trust-grid">
          {t.trust.map(([icon, title, text]) => (
            <div key={title} className="trust-item">
              <span className="trust-icon"><Icon name={icon} size={24} /></span>
              <div><strong>{title}</strong><small>{text}</small></div>
            </div>
          ))}
        </div>
      </section>

      <section className="block">
        <div className="wrap">
          <h2 className="block-title">{t.whatTitle}</h2>
          <p className="block-text">{t.whatText}</p>
          <div className="service-grid">
            {SERVICES.map(([key, icon, path]) => {
              const [title, text, action] = t.services[key];
              return (
                <a key={key} className="service-card" href={`#/${path}`}>
                  <span className="service-icon"><Icon name={icon} size={28} /></span>
                  <h3>{title}</h3>
                  <p>{text}</p>
                  <span className="service-action">{action} <Icon name="arrow" size={18} className="flip-rtl" /></span>
                </a>
              );
            })}
          </div>
        </div>
      </section>

      <section className="block">
        <div className="wrap">
          <h2 className="block-title">{t.themesTitle}</h2>
          <p className="block-text">{t.themesText}</p>
          <div className="theme-grid">
            {t.themes.map(([icon, name, domain]) => (
              <a key={domain} className="theme-card" href={href("textes", { domaine: domain })}>
                <span className="theme-icon"><Icon name={icon} size={26} /></span>
                <span>{name}</span>
              </a>
            ))}
          </div>

          <aside className="notice-box">
            <Icon name="alert" size={24} />
            <div><strong>{t.noticeTitle}</strong><p>{t.notice}</p></div>
          </aside>
        </div>
      </section>
    </>
  );
}
