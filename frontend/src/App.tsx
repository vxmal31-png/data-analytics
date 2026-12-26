import { useEffect, useState } from "react";
import {
  BarChart3,
  Boxes,
  FileText,
  LogOut,
  Menu,
  Settings as SettingsIcon,
  ShoppingBag,
  UploadCloud,
  X,
} from "lucide-react";
import {
  clearToken,
  fetchFilterOptions,
  getToken,
  logout,
  me,
  type FilterOptions,
  type Filters,
  type User,
} from "./api";
import { Auth } from "./pages/Auth";
import { Overview } from "./pages/Overview";
import { SalesData } from "./pages/SalesData";
import { Upload } from "./pages/Upload";
import { Analysis } from "./pages/Analysis";
import { Reports } from "./pages/Reports";
import { Settings as SettingsPage } from "./pages/Settings";

type Page = "overview" | "sales" | "upload" | "analysis" | "reports" | "settings";
type AuthState = { token: string; user: User };

const defaultFilters: Filters = {
  startDate: "",
  endDate: "",
  branch: "",
  category: "",
  paymentMethod: "",
};
const defaultOptions: FilterOptions = { branches: [], categories: [], payment_methods: [] };

const navItems: { id: Page; label: string; icon: typeof BarChart3 }[] = [
  { id: "overview", label: "Overview", icon: BarChart3 },
  { id: "sales", label: "Sales data", icon: Boxes },
  { id: "upload", label: "Dataset upload", icon: UploadCloud },
  { id: "analysis", label: "Sales analysis", icon: BarChart3 },
  { id: "reports", label: "Reports", icon: FileText },
  { id: "settings", label: "Settings", icon: SettingsIcon },
];

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [checking, setChecking] = useState(true);
  const [page, setPage] = useState<Page>("overview");
  const [filters, setFilters] = useState<Filters>(defaultFilters);
  const [options, setOptions] = useState<FilterOptions>(defaultOptions);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [error, setError] = useState("");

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

  useEffect(() => {
    if (!auth) return;
    fetchFilterOptions(auth.token)
      .then(setOptions)
      .catch((reason) => setError(reason instanceof Error ? reason.message : "Unable to load filter options"));
  }, [auth]);

  async function signOut() {
    if (auth) {
      try {
        await logout(auth.token);
      } catch {
        clearToken();
      }
    }
    setAuth(null);
    setPage("overview");
  }

  if (checking) return <div className="boot">Loading MarketPulse…</div>;
  if (!auth) return <Auth onAuthenticated={(token, user) => setAuth({ token, user })} />;

  const current = navItems.find((item) => item.id === page)!;
  const common = { token: auth.token, filters, options, onFilters: setFilters };

  let content;
  switch (page) {
    case "overview": content = <Overview {...common} />; break;
    case "sales": content = <SalesData {...common} />; break;
    case "upload": content = <Upload token={auth.token} role={auth.user.role} onImported={() => fetchFilterOptions(auth.token).then(setOptions)} />; break;
    case "analysis": content = <Analysis {...common} />; break;
    case "reports": content = <Reports {...common} />; break;
    case "settings": content = <SettingsPage token={auth.token} user={auth.user} onLogout={signOut} />; break;
  }

  return (
    <main className="dashboard">
      {mobileOpen && <button className="sidebar-backdrop" aria-label="Close menu" onClick={() => setMobileOpen(false)} />}
      <aside className={mobileOpen ? "sidebar-open" : ""}>
        <div className="brand sidebar-brand"><span><ShoppingBag size={19} /></span> marketpulse<button className="mobile-close" aria-label="Close menu" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
        <nav>{navItems.map(({ id, label, icon: Icon }) => <button key={id} className={page === id ? "active" : ""} onClick={() => { setPage(id); setMobileOpen(false); }}><Icon size={17} />{label}</button>)}</nav>
        <div className="profile"><div><ShoppingBag size={18} /></div><span><b>{auth.user.email}</b><small>{auth.user.role}</small></span><button title="Sign out" onClick={signOut}><LogOut size={16} /></button></div>
      </aside>
      <section className="dashboard-content">
        <header><div><p>LIVE WORKSPACE</p><h1>{current.label}</h1><span>{page === "overview" ? "Real-time MongoDB sales overview." : "MarketPulse business intelligence workspace."}</span></div><button className="mobile-menu" aria-label="Open menu" onClick={() => setMobileOpen(true)}><Menu size={19} /></button></header>
        {error && <div className="message error">{error}</div>}
        {content}
      </section>
    </main>
  );
}
