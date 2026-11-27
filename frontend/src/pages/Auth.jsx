import { useState } from "react";
import { api } from "../api";
import { Icon, DocScene, BRAND } from "../ui.jsx";

const rules = [[/.{8,}/, "8+ characters"], [/[A-Z]/, "uppercase letter"], [/[a-z]/, "lowercase letter"], [/\d/, "number"], [/[^A-Za-z0-9]/, "special character"]];

export default function Auth({ onAuth }) {
  const [mode, setMode] = useState("login");
  const [f, setF] = useState({ name: "", email: "", password: "", confirm: "" });
  const [show, setShow] = useState(false), [busy, setBusy] = useState(false), [err, setErr] = useState(
    new URLSearchParams(location.search).get("error") ? "Google sign-in failed. Please try again." : "");
  const [info, setInfo] = useState("");
  const set = k => e => setF({ ...f, [k]: e.target.value });
  const score = rules.filter(([r]) => r.test(f.password)).length;
  const reg = mode === "register";

  async function submit(e) {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      if (reg && f.password !== f.confirm) throw new Error("Passwords do not match");
      onAuth(await api(reg ? "/auth/register" : "/auth/login", { method: "POST",
        body: reg ? { name: f.name, email: f.email, password: f.password, confirm_password: f.confirm } : { email: f.email, password: f.password } }));
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  return (
    <main className="auth-wrap">
      <section className="auth-hero">
        <div className="brand"><span className="brand-mark"><Icon n="doc" /></span>{BRAND}</div>
        <div className="hero-copy">
          <DocScene />
          <h1>Ask your documents.<br />Get answers you can verify.</h1>
          <p>Upload contracts, reports and study material, then chat with them. Every answer points back to the exact page it came from.</p>
        </div>
        <ul className="feats">
          <li><Icon n="quote" />Cited answers with page-level sources</li>
          <li><Icon n="shield" />Private by design: your files stay in your own workspace</li>
          <li><Icon n="layers" />PDF, DOCX, PPTX, CSV and TXT supported</li>
        </ul>
      </section>
      <section className="auth-side">
        <form className="auth-card" onSubmit={submit}>
          <div className="brand"><span className="brand-mark"><Icon n="doc" /></span>{BRAND}</div>
          <h2>{reg ? "Create your account" : "Welcome back"}</h2>
          <p className="muted" style={{ margin: 0 }}>{reg ? "Start chatting with your documents in minutes." : "Log in to continue to your workspace."}</p>
          {reg && <label>Name<input required value={f.name} onChange={set("name")} autoComplete="name" /></label>}
          <label>Email<input type="email" required value={f.email} onChange={set("email")} autoComplete="email" /></label>
          <label>Password
            <div className="pw"><input type={show ? "text" : "password"} required value={f.password} onChange={set("password")} autoComplete={reg ? "new-password" : "current-password"} />
              <button type="button" className="ghost" onClick={() => setShow(!show)} aria-label="Show or hide password">{show ? "Hide" : "Show"}</button></div>
          </label>
          {reg && <>
            <div className="meter"><span style={{ width: score * 20 + "%", background: score < 3 ? "#dc2626" : score < 5 ? "#d97706" : "#16a34a" }} /></div>
            <ul className="rules">{rules.map(([r, t]) => <li key={t} className={r.test(f.password) ? "ok" : ""}>{r.test(f.password) ? "✓" : "○"} {t}</li>)}</ul>
            <label>Confirm password<input type={show ? "text" : "password"} required value={f.confirm} onChange={set("confirm")} autoComplete="new-password" /></label>
          </>}
          {err && <div className="error" role="alert">{err}</div>}
          {info && <div className="muted">{info}</div>}
          <button className="primary" disabled={busy}>{busy ? (reg ? "Creating account…" : "Signing in…") : reg ? "Create account" : "Log in"}</button>
          <div className="or"><span>OR</span></div>
          <a className="google" href="/api/auth/google/login">Continue with Google</a>
          {!reg && <button type="button" className="link" onClick={() => setInfo("Password reset by email isn't enabled yet. Sign in with Google or contact the admin.")}>Forgot password?</button>}
          <p className="muted center-t" style={{ margin: 0 }}>{reg ? "Already have an account?" : "Don't have an account?"}{" "}
            <button type="button" className="link" onClick={() => { setMode(reg ? "login" : "register"); setErr(""); }}>{reg ? "Log in" : "Create account"}</button></p>
        </form>
      </section>
    </main>
  );
}


