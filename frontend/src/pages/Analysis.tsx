import { useEffect, useState } from "react";
import { fetchAnalysis, type DashboardData, type Filters, type FilterOptions } from "../api";
import { BranchChart, CategoryChart, MonthlyTrend, PaymentChart } from "../components/Charts";
import { FilterBar } from "../components/Filters";

type Props = {
  token: string;
  filters: Filters;
  options: FilterOptions;
  onFilters: (filters: Filters) => void;
};

export function Analysis({ token, filters, options, onFilters }: Props) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchAnalysis(token, filters)
      .then((value) => { if (active) { setData(value); setError(""); } })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "Unable to load analysis"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, filters]);

  return (
    <>
      <FilterBar filters={filters} options={options} onChange={onFilters} />
      {error && <div className="message error">{error}</div>}
      {loading && !data ? <div className="loading">Loading sales analysis…</div> : data && (
        <>
          {!data.kpis.total_transactions ? <div className="empty-panel"><h2>No analysis available</h2><p>Upload sales data or clear filters to generate analysis.</p></div> : (
            <>
              <div className="chart-grid">
                <section className="chart-card"><div className="chart-title"><h2>Monthly analysis</h2><p>Revenue and quantity by month</p></div><MonthlyTrend data={data.monthly} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Category analysis</h2><p>Revenue by product category</p></div><CategoryChart data={data.category} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Branch analysis</h2><p>Revenue by branch</p></div><BranchChart data={data.branch} /></section>
                <section className="chart-card"><div className="chart-title"><h2>Payment analysis</h2><p>Transactions by payment method</p></div><PaymentChart data={data.payment_method} /></section>
              </div>
              <section className="table-card"><div className="table-title"><div><h2>Annual sales</h2><p>Revenue and transactions by year</p></div></div><div className="table-scroll"><table><thead><tr><th>Year</th><th>Revenue</th><th>Units sold</th><th>Transactions</th></tr></thead><tbody>{data.yearly.map((row) => <tr key={row.Year}><td>{row.Year}</td><td>{row.Revenue.toLocaleString()}</td><td>{row["Quantity Sold"].toLocaleString()}</td><td>{row.Transactions.toLocaleString()}</td></tr>)}</tbody></table></div></section>
            </>
          )}
        </>
      )}
    </>
  );
}
