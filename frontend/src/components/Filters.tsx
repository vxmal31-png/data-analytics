import type { Filters, FilterOptions } from "../api";

type Props = {
  filters: Filters;
  options: FilterOptions;
  onChange: (filters: Filters) => void;
};

export function FilterBar({ filters, options, onChange }: Props) {
  const update = (key: keyof Filters, value: string) => onChange({ ...filters, [key]: value });
  const active = Object.values(filters).some(Boolean);
  return (
    <div className="filter-bar">
      <label><span>From</span><input type="date" value={filters.startDate} onChange={(event) => update("startDate", event.target.value)} /></label>
      <label><span>To</span><input type="date" value={filters.endDate} onChange={(event) => update("endDate", event.target.value)} /></label>
      <label><span>Branch</span><select value={filters.branch} onChange={(event) => update("branch", event.target.value)}><option value="">All branches</option>{options.branches.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
      <label><span>Category</span><select value={filters.category} onChange={(event) => update("category", event.target.value)}><option value="">All categories</option>{options.categories.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
      <label><span>Payment</span><select value={filters.paymentMethod} onChange={(event) => update("paymentMethod", event.target.value)}><option value="">All payments</option>{options.payment_methods.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
      {active && <button type="button" className="clear-filter" onClick={() => onChange({ startDate: "", endDate: "", branch: "", category: "", paymentMethod: "" })}>Clear filters</button>}
    </div>
  );
}
