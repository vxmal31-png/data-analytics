import { useState, type FormEvent } from "react";
import { ArrowRight, ShieldCheck, ShoppingBag } from "lucide-react";
import { login, register, type User } from "../api";

type Props = {
  onAuthenticated: (token: string, user: User) => void;
};

export function Auth({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (mode === "register") {
        await register(email.trim(), password);
        setMode("login");
        setPassword("");
        setNotice("Staff account created. Sign in to continue.");
      } else {
        const result = await login(email.trim(), password);
        onAuthenticated(result.access_token, result.user);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-brand"><div className="brand"><span><ShoppingBag size={20} /></span> marketpulse</div><div className="brand-copy"><p>RETAIL INTELLIGENCE</p><h1>Every sale tells<br />a bigger story.</h1><span>Understand performance, spot trends, and make confident decisions from one secure workspace.</span></div><div className="brand-footer"><ShieldCheck size={16} /> MongoDB-backed · JWT-secured</div></section>
      <section className="auth-panel"><form className="auth-form" onSubmit={submit}><div className="mobile-brand"><ShoppingBag size={19} /> marketpulse</div><p className="eyebrow">WELCOME TO MARKETPULSE</p><h2>{mode === "login" ? "Welcome back" : "Create a staff account"}</h2><p>{mode === "login" ? "Sign in to your sales workspace." : "Register for dashboard and reporting access."}</p><label>Email address<input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" /></label><label>Password<input type="password" required minLength={12} autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 12 characters" /></label>{error && <div className="message error">{error}</div>}{notice && <div className="message success">{notice}</div>}<button className="primary" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}<ArrowRight size={17} /></button><button className="switch-mode" type="button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); setNotice(""); }}>{mode === "login" ? "New here? Create a staff account" : "Already have an account? Sign in"}</button></form></section>
    </main>
  );
}
