import { useEffect, useState } from "react";
import { Boxes, CircleDollarSign, ShoppingBag, TrendingUp } from "lucide-react";
import { fetchDashboard, type DashboardData, type Filters, type FilterOptions } from "../api";
import { BranchChart, CategoryChart, MonthlyTrend, PaymentChart } from "../components/Charts";
import { FilterBar } from "../components/Filters";

type Props = {
  token: string;
  filters: Filters;
  options: FilterOptions;
  onFilters: (filters: Filters) => void;
};

const currency = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);

export function Overview({ token, filters, options, onFilters }: Props) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchDashboard(token, filters)
      .then((value) => { if (active) { setData(value); setError(""); } })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "Unable to load dashboard"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, filters]);

  return (
    <>
      <FilterBar filters={filters} options={options} onChange={onFilters} />
      {error && <div className="message error">{error}</div>}
      {loading && !data ? <div className="loading">Loading dashboard…</div> : data && (
        <>
          <div className="kpis">
            <article><span><CircleDollarSign size={18} /> Total revenue</span><b>{currency(data.kpis.total_revenue)}</b><small>Filtered sales revenue</small></article>
            <article><span><ShoppingBag size={18} /> Transactions</span><b>{data.kpis.total_transactions.toLocaleString()}</b><small>Unique invoices</small></article>
            <article><span><Boxes size={18} /> Units sold</span><b>{data.kpis.total_quantity.toLocaleString()}</b><small>Filtered quantity</small></article>
            <article><span><TrendingUp size={18} /> Average sale</span><b>{currency(data.kpis.average_sale)}</b><small>Revenue per transaction</small></article>
          </div>
          {!data.kpis.total_transactions ? <div className="empty-panel"><h2>No sales records found</h2><p>Upload a supermarket CSV or clear your filters to see real dashboard data.</p></div> : (
            <>
              <div className="chart-grid">
                <section className="chart-card"><div className="chart-title"><h2>Monthly sales trend</h2><p>Revenue by month</p></div><MonthlyTrend data={data.monthly} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Sales by category</h2><p>Revenue by product line</p></div><CategoryChart data={data.category} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Branch-wise sales</h2><p>Revenue by branch</p></div><BranchChart data={data.branch} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Payment methods</h2><p>Transaction distribution</p></div><PaymentChart data={data.payment_method} /></section>
              </div>
              <section className="table-card">
                <div className="table-title"><div><h2>Recent sales</h2><p>Latest records in the filtered data</p></div><span>{data.kpis.total_transactions} records</span></div>
                <div className="table-scroll"><table><thead><tr><th>Invoice</th><th>Date</th><th>Branch</th><th>Product</th><th>Payment</th><th>Total</th></tr></thead><tbody>
                  {data.recent.map((row, index) => <tr key={String(row["Invoice ID"] || index)}><td>{String(row["Invoice ID"] ?? "—")}</td><td>{String(row.Date ?? "—")}</td><td>{String(row.Branch ?? "—")}</td><td>{String(row["Product Line"] ?? "—")}</td><td>{String(row["Payment Method"] ?? "—")}</td><td>{currency(Number(row.Total || 0))}</td></tr>)}
                </tbody></table></div>
              </section>
            </>
          )}
        </>
      )}
    </>
  );
}
