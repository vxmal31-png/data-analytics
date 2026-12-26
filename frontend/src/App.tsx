import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ArrowRight,
  BarChart3,
  Boxes,
  CircleDollarSign,
  LogOut,
  ShieldCheck,
  ShoppingBag,
  TrendingUp,
  UserRound,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { clearToken, fetchSales, getToken, login, logout, me, register, type User } from "./api";

type AuthState = {
  token: string;
  user: User;
};

const currency = (value: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);

function AuthPage({ onAuthenticated }: { onAuthenticated: (state: AuthState) => void }) {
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
        setNotice("Account created. Sign in to continue.");
      } else {
        const result = await login(email.trim(), password);
        onAuthenticated({ token: result.access_token, user: result.user });
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-brand">
        <div className="brand"><span><ShoppingBag size={20} /></span> marketpulse</div>
        <div className="brand-copy">
          <p>RETAIL INTELLIGENCE</p>
          <h1>Every sale tells<br />a bigger story.</h1>
          <span>Understand performance, spot trends, and make confident decisions from one secure workspace.</span>
        </div>
        <div className="brand-footer"><ShieldCheck size={16} /> MongoDB-backed · JWT-secured</div>
      </section>
      <section className="auth-panel">
        <form className="auth-form" onSubmit={submit}>
          <div className="mobile-brand"><ShoppingBag size={19} /> marketpulse</div>
          <p className="eyebrow">WELCOME TO MARKETPULSE</p>
          <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
          <p>{mode === "login" ? "Sign in to your sales workspace." : "Create a staff account to get started."}</p>
          <label>
            Email address
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@company.com"
            />
          </label>
          <label>
            Password
            <input
              type="password"
              required
              minLength={12}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="At least 12 characters"
            />
          </label>
          {error && <div className="message error">{error}</div>}
          {notice && <div className="message success">{notice}</div>}
          <button className="primary" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            <ArrowRight size={17} />
          </button>
          <button className="switch-mode" type="button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); setNotice(""); }}>
            {mode === "login" ? "New here? Create a staff account" : "Already have an account? Sign in"}
          </button>
        </form>
      </section>
    </main>
  );
}

function Dashboard({ auth, onLogout }: { auth: AuthState; onLogout: () => void }) {
  const [sales, setSales] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetchSales(auth.token)
      .then((rows) => { if (active) setSales(rows); })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "Unable to load sales"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [auth.token]);

  const metrics = useMemo(() => {
    const total = sales.reduce((sum, row) => sum + Number(row.Total || row.total || 0), 0);
    const quantity = sales.reduce((sum, row) => sum + Number(row.Quantity || row.quantity || 0), 0);
    return {
      total,
      transactions: sales.length,
      quantity,
      average: sales.length ? total / sales.length : 0,
    };
  }, [sales]);

  const chartData = useMemo(() => {
    const categories = new Map<string, number>();
    for (const row of sales) {
      const category = String(row["Product line"] || row.product_line || "Unknown");
      const total = Number(row.Total || row.total || 0);
      categories.set(category, (categories.get(category) || 0) + total);
    }
    return [...categories.entries()]
      .map(([name, revenue]) => ({ name, revenue }))
      .sort((a, b) => b.revenue - a.revenue)
      .slice(0, 8);
  }, [sales]);

  async function signOut() {
    try {
      await logout(auth.token);
    } finally {
      clearToken();
      onLogout();
    }
  }

  return (
    <main className="dashboard">
      <aside>
        <div className="brand sidebar-brand"><span><ShoppingBag size={19} /></span> marketpulse</div>
        <nav>
          <span className="active"><BarChart3 size={17} /> Overview</span>
          <span><Boxes size={17} /> Sales data</span>
        </nav>
        <div className="profile">
          <div><UserRound size={18} /></div>
          <span><b>{auth.user.email}</b><small>{auth.user.role}</small></span>
          <button title="Sign out" onClick={signOut}><LogOut size={16} /></button>
        </div>
      </aside>
      <section className="dashboard-content">
        <header>
          <div><p>LIVE WORKSPACE</p><h1>Business overview</h1><span>Sales data from your connected MongoDB database.</span></div>
          <div className="status"><i /> Database connected</div>
        </header>
        {error && <div className="message error">{error}</div>}
        {loading ? <div className="loading">Loading sales analytics…</div> : (
          <>
            <div className="kpis">
              <article><span><CircleDollarSign size={18} /> Total revenue</span><b>{currency(metrics.total)}</b><small>Across stored transactions</small></article>
              <article><span><ShoppingBag size={18} /> Transactions</span><b>{metrics.transactions.toLocaleString()}</b><small>Stored sales records</small></article>
              <article><span><Boxes size={18} /> Units sold</span><b>{metrics.quantity.toLocaleString()}</b><small>Total quantity</small></article>
              <article><span><TrendingUp size={18} /> Average sale</span><b>{currency(metrics.average)}</b><small>Revenue per transaction</small></article>
            </div>
            <section className="chart-card">
              <div className="table-title"><div><h2>Revenue by product category</h2><p>Top categories from MongoDB sales records</p></div></div>
              {chartData.length ? (
                <div className="chart-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 12, right: 12, bottom: 8, left: 0 }}>
                      <CartesianGrid stroke="#233249" vertical={false} />
                      <XAxis dataKey="name" tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} />
                      <YAxis tickFormatter={(value: number) => `$${Math.round(value / 1000)}k`} tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} width={48} />
                      <Tooltip formatter={(value) => [currency(Number(value ?? 0)), "Revenue"]} contentStyle={{ background: "#0d1728", border: "1px solid #233249", borderRadius: 10 }} />
                      <Bar dataKey="revenue" fill="#8b5cf6" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <div className="empty">Upload sales data to display category revenue.</div>}
            </section>
            <section className="table-card">
              <div className="table-title"><div><h2>Recent sales</h2><p>Live records from MongoDB Atlas</p></div><span>{sales.length} records</span></div>
              {sales.length ? (
                <div className="table-scroll">
                  <table>
                    <thead><tr><th>Invoice</th><th>Branch</th><th>Product</th><th>Quantity</th><th>Total</th></tr></thead>
                    <tbody>{sales.slice(0, 20).map((row, index) => (
                      <tr key={String(row.Invoice_ID || row.invoice_id || index)}>
                        <td>{String(row.Invoice_ID || row.invoice_id || "—")}</td>
                        <td>{String(row.Branch || row.branch || "—")}</td>
                        <td>{String(row["Product line"] || row.product_line || "—")}</td>
                        <td>{String(row.Quantity || row.quantity || "—")}</td>
                        <td>{currency(Number(row.Total || row.total || 0))}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <div className="empty">No sales records yet. An admin can upload a CSV through the API.</div>}
            </section>
          </>
        )}
      </section>
    </main>
  );
}

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setChecking(false);
      return;
    }
    me(token)
      .then((user) => setAuth({ token, user }))
      .catch(() => clearToken())
      .finally(() => setChecking(false));
  }, []);

  if (checking) return <div className="boot">Loading MarketPulse…</div>;
  return auth ? <Dashboard auth={auth} onLogout={() => setAuth(null)} /> : <AuthPage onAuthenticated={setAuth} />;
}
