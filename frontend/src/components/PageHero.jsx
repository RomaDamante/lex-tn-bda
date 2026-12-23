import Icon from "./Icon.jsx";

// Bandeau de titre en haut de chaque page intérieure.
export default function PageHero({ icon, title, text, children }) {
  return (
    <section className="page-hero">
      <div className="wrap">
        <div className="page-hero-title">
          {icon && <span className="page-hero-icon"><Icon name={icon} size={28} /></span>}
          <h1>{title}</h1>
        </div>
        {text && <p className="page-hero-text">{text}</p>}
        {children}
      </div>
    </section>
  );
}
