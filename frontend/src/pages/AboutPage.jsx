import { useLang } from "../lang.js";
import Icon from "../components/Icon.jsx";
import PageHero from "../components/PageHero.jsx";

// À propos : nom du site, objectif, fonctionnement, contenu, limites, sources.
export default function AboutPage() {
  const { t } = useLang();
  return (
    <>
      <PageHero icon="info" title={t.aboutTitle} />
      <div className="wrap section about">
        <div className="about-grid">
          <article className="card">
            <h2><Icon name="scale" /> {t.aboutName}</h2>
            <p>{t.aboutNameText}</p>
          </article>
          <article className="card">
            <h2><Icon name="globe" /> {t.aboutMission}</h2>
            <p>{t.aboutMissionText}</p>
          </article>
        </div>

        <h2 className="section-title">{t.aboutHow}</h2>
        <ol className="steps">
          {t.aboutSteps.map(([title, text], i) => (
            <li key={title} className="step">
              <span className="step-number">{i + 1}</span>
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>

        <div className="about-grid">
          <article className="card">
            <h2><Icon name="book" /> {t.aboutContent}</h2>
            <p>{t.aboutContentText}</p>
          </article>
          <article className="card">
            <h2><Icon name="file" /> {t.aboutSources}</h2>
            <p>{t.aboutSourcesText}</p>
            <p className="muted">{t.aboutProject}</p>
          </article>
        </div>

        <aside className="notice-box">
          <Icon name="alert" size={24} />
          <div><strong>{t.aboutLimits}</strong><p>{t.aboutLimitsText}</p></div>
        </aside>
      </div>
    </>
  );
}
