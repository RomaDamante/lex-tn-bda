import { useState } from "react";
import { useLang } from "../lang.js";
import { api, session } from "../api.js";
import Flag from "../components/Flag.jsx";
import Icon from "../components/Icon.jsx";

// Connexion administrateur : page séparée, sans lien depuis le site public.
export default function LoginPage({ onLogin }) {
  const { lang, t, setLang } = useLang();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const result = await api.login(username, password);
      session.set(result);
      onLogin(result);
    } catch (err) {
      setError(err.status === 401 ? t.admin.badLogin : t.serverDown);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="login-brand">
          <Flag width={56} />
          <div><strong>Lex·TN</strong><span>{t.admin.area}</span></div>
        </div>
        <h1>{t.admin.loginTitle}</h1>
        <p className="muted">{t.admin.loginText}</p>

        <form onSubmit={submit}>
          <label className="field">
            <span>{t.admin.username}</span>
            <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required autoFocus dir="ltr" />
          </label>
          <label className="field">
            <span>{t.admin.password}</span>
            <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required dir="ltr" />
          </label>
          {error && <div className="alert" role="alert"><Icon name="alert" /> {error}</div>}
          <button className="btn btn-navy btn-block" type="submit" disabled={loading}>
            <Icon name="lock" size={18} /> {t.admin.login}
          </button>
        </form>

        <div className="login-footer">
          <a href="#/">← {t.admin.backToSite}</a>
          <button className="link-button" onClick={() => setLang(lang === "fr" ? "ar" : "fr")}>{lang === "fr" ? "العربية" : "Français"}</button>
        </div>
      </div>
    </div>
  );
}
