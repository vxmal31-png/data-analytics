import { useEffect, useMemo, useState } from "react";
import { Eye, Search } from "lucide-react";
import { fetchSale, fetchSalesPage, type Filters, type FilterOptions, type Sale } from "../api";
import { FilterBar } from "../components/Filters";

type Props = {
  token: string;
  filters: Filters;
  options: FilterOptions;
  onFilters: (filters: Filters) => void;
};

const currency = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(value);

export function SalesData({ token, filters, options, onFilters }: Props) {
  const [rows, setRows] = useState<Sale[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState("Date");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState<Sale | null>(null);
  const [detailError, setDetailError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchSalesPage(token, filters, page, pageSize, search, sortBy, sortDirection)
      .then((result) => { if (active) { setRows(result.sales); setTotal(result.total); setError(""); } })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : "Unable to load sales"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, filters, page, pageSize, search, sortBy, sortDirection]);

  const pages = Math.max(1, Math.ceil(total / pageSize));
  const sortOptions = ["Date", "Invoice ID", "Branch", "Product Line", "Payment Method", "Total", "Quantity"];
  const headers = useMemo(() => [
    "Invoice ID", "Date", "Branch", "Product Line", "Payment Method", "Quantity", "Total",
  ], []);

  async function openDetail(invoiceId: string) {
    setDetailError("");
    try {
      setDetail(await fetchSale(token, invoiceId));
    } catch (reason) {
      setDetailError(reason instanceof Error ? reason.message : "Unable to load sale");
    }
  }

  return (
    <>
      <FilterBar filters={filters} options={options} onChange={(value) => { setPage(1); onFilters(value); }} />
      <div className="table-toolbar">
        <label className="search-box"><Search size={15} /><input value={search} onChange={(event) => { setPage(1); setSearch(event.target.value); }} placeholder="Search invoice, branch, category or payment…" /></label>
        <label>Sort
          <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>{sortOptions.map((value) => <option key={value}>{value}</option>)}</select>
        </label>
        <button type="button" className="secondary" onClick={() => setSortDirection(sortDirection === "asc" ? "desc" : "asc")}>{sortDirection === "asc" ? "Ascending" : "Descending"}</button>
      </div>
      {error && <div className="message error">{error}</div>}
      {detailError && <div className="message error">{detailError}</div>}
      <section className="table-card">
        <div className="table-title"><div><h2>Sales records</h2><p>{total.toLocaleString()} matching records</p></div><span>Page {page} of {pages}</span></div>
        {loading ? <div className="loading">Loading sales records…</div> : rows.length ? (
          <div className="table-scroll"><table><thead><tr>{headers.map((header) => <th key={header}>{header}</th>)}<th>Details</th></tr></thead><tbody>
            {rows.map((row, index) => <tr key={String(row["Invoice ID"] || index)}>
              {headers.map((header) => <td key={header}>{header === "Total" ? currency(Number(row[header] || 0)) : String(row[header] ?? "—")}</td>)}
              <td><button className="icon-button" title="View sale details" onClick={() => openDetail(String(row["Invoice ID"]))}><Eye size={15} /></button></td>
            </tr>)}
          </tbody></table></div>
        ) : <div className="empty">No sales records match this selection.</div>}
        <div className="pagination"><button type="button" className="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>{page} / {pages}</span><button type="button" className="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
      </section>
      {detail && <div className="modal-backdrop" role="presentation" onMouseDown={() => setDetail(null)}><section className="modal" role="dialog" aria-modal="true" onMouseDown={(event) => event.stopPropagation()}><div className="modal-title"><h2>Sale details</h2><button type="button" onClick={() => setDetail(null)}>×</button></div><div className="detail-grid">{Object.entries(detail).map(([key, value]) => <div key={key}><span>{key}</span><b>{String(value ?? "—")}</b></div>)}</div></section></div>}
    </>
  );
}
