import { useEffect, useState } from "react";
import { Download, FileText, RefreshCw } from "lucide-react";
import { exportReport, fetchDashboard, fetchReportHistory, saveReport, type DashboardData, type Filters, type FilterOptions, type ReportHistory } from "../api";
import { FilterBar } from "../components/Filters";

type Props = {
  token: string;
  filters: Filters;
  options: FilterOptions;
  onFilters: (filters: Filters) => void;
};

const currency = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function Reports({ token, filters, options, onFilters }: Props) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [history, setHistory] = useState<ReportHistory[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    setError("");
    try {
      setData(await fetchDashboard(token, filters));
      setHistory(await fetchReportHistory(token));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load reports");
    }
  }

  useEffect(() => { load(); }, [token, filters]);

  async function generate() {
    if (!data) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await saveReport(token, "Filtered sales summary", filters, data);
      setHistory(await fetchReportHistory(token));
      setNotice("Report summary saved to MongoDB.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to generate report");
    } finally {
      setBusy(false);
    }
  }

  async function download(format: "csv" | "pdf") {
    setBusy(true);
    setError("");
    try {
      const blob = await exportReport(token, filters, format);
      downloadBlob(blob, `marketpulse-${format === "pdf" ? "report" : "sales"}.${format}`);
      setNotice(`${format.toUpperCase()} report downloaded.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to download report");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <FilterBar filters={filters} options={options} onChange={onFilters} />
      {error && <div className="message error">{error}</div>}
      {notice && <div className="message success">{notice}</div>}
      {data && (
        <>
          <section className="panel report-summary"><div><h2>Filtered sales summary</h2><p>Current filters and live MongoDB records.</p></div><div className="report-metrics"><span><b>{currency(data.kpis.total_revenue)}</b>Revenue</span><span><b>{data.kpis.total_transactions.toLocaleString()}</b>Transactions</span><span><b>{data.kpis.total_quantity.toLocaleString()}</b>Units sold</span><span><b>{currency(data.kpis.average_sale)}</b>Average sale</span></div></section>
          <div className="report-actions"><button type="button" className="primary" disabled={busy} onClick={generate}><FileText size={16} /> Generate and save report</button><button type="button" className="secondary" disabled={busy} onClick={() => download("csv")}><Download size={16} /> Export filtered CSV</button><button type="button" className="secondary" disabled={busy} onClick={() => download("pdf")}><Download size={16} /> Export PDF</button></div>
        </>
      )}
      <section className="panel"><div className="section-heading"><div><h2>Report history</h2><p>Saved reports for this account.</p></div><button type="button" className="icon-button" title="Refresh history" onClick={load}><RefreshCw size={16} /></button></div>{history.length ? <div className="history-list">{history.map((item) => <div key={item.id}><span><b>{item.report_type}</b><small>{new Date(item.created_at).toLocaleString()}</small></span><FileText size={16} /></div>)}</div> : <div className="empty">No reports have been generated yet.</div>}</section>
    </>
  );
}
