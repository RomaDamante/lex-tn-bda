import { useCallback, useEffect, useState } from "react";
import { useLang } from "../lang.js";
import { api } from "../api.js";
import { formatDate } from "../i18n.js";
import Icon from "../components/Icon.jsx";

// Gestion des comptes administrateurs (section 5.2 du cahier des charges).
export default function UsersPage({ currentUser }) {
  const { lang, t } = useLang();
  const a = t.admin;
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState({ username: "", full_name: "", password: "" });
  const [message, setMessage] = useState(null);

  const load = useCallback(() => api.admin.users().then(setUsers).catch(() => setMessage({ ok: false, text: t.serverDown })), [t]);
  useEffect(() => { load(); }, [load]);

  async function run(action) {
    try {
      await action();
      setMessage({ ok: true, text: a.saved });
      load();
    } catch (e) {
      setMessage({ ok: false, text: e.message });
    }
  }

  async function create(e) {
    e.preventDefault();
    await run(() => api.admin.createUser({ ...form, username: form.username.trim().toLowerCase(), full_name: form.full_name || null }));
    setForm({ username: "", full_name: "", password: "" });
  }

  function resetPassword(user) {
    const password = window.prompt(a.newPasswordPrompt);
    if (password) void run(() => api.admin.updateUser(user.id, { password }));
  }

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  return (
    <div className="dash-grid two">
      <section className="panel span-2-lg">
        <h2><Icon name="users" /> {a.usersTitle}</h2>
        {message && <p className={message.ok ? "success" : "alert"}>{message.text}</p>}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>{a.username}</th><th>{a.fullName}</th><th>{a.columns.status}</th><th>{a.lastLogin}</th><th /></tr></thead>
            <tbody>
              {users.map((u) => {
                const self = u.username === currentUser.username;
                return (
                  <tr key={u.id}>
                    <td><strong dir="ltr">{u.username}</strong>{self && <span className="tag">{a.you}</span>}</td>
                    <td dir="auto">{u.full_name || "—"}</td>
                    <td>{u.is_active ? <span className="tag tag-green">{a.active}</span> : <span className="tag tag-red">{a.inactive}</span>}</td>
                    <td>{u.last_login_at ? formatDate(u.last_login_at, lang, true) : a.never}</td>
                    <td className="actions">
                      <button className="link-button" onClick={() => resetPassword(u)}>{a.resetPassword}</button>
                      {!self && (
                        <button className="link-button" onClick={() => run(() => api.admin.updateUser(u.id, { is_active: !u.is_active }))}>
                          {u.is_active ? a.deactivate : a.activate}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <h2><Icon name="users" /> {a.addUser}</h2>
        <form onSubmit={create}>
          <label className="field">
            <span>{a.username} <small>({a.usernameHint})</small></span>
            <input dir="ltr" value={form.username} onChange={set("username")} required pattern="[a-z0-9._-]{3,40}" />
          </label>
          <label className="field">
            <span>{a.fullName}</span>
            <input dir="auto" value={form.full_name} onChange={set("full_name")} />
          </label>
          <label className="field">
            <span>{a.password} <small>({a.passwordHint})</small></span>
            <input dir="ltr" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} required minLength={8} />
          </label>
          <button className="btn btn-navy btn-block" type="submit">{a.create}</button>
        </form>
      </section>
    </div>
  );
}
