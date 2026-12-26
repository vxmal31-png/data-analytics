import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DashboardData } from "../api";

const colors = ["#8b5cf6", "#3b82f6", "#10b981", "#f59e0b", "#ec4899", "#06b6d4"];
const currency = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);

function ChartEmpty() {
  return <div className="chart-empty">No sales records match this selection.</div>;
}

export function MonthlyTrend({ data }: { data: DashboardData["monthly"] }) {
  if (!data.length) return <ChartEmpty />;
  return (
    <div className="chart-height">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data}>
          <CartesianGrid stroke="#233249" vertical={false} />
          <XAxis dataKey="Month" tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} />
          <YAxis tickFormatter={(value: number) => `$${Math.round(value / 1000)}k`} tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} width={48} />
          <Tooltip formatter={(value) => [currency(Number(value ?? 0)), "Revenue"]} contentStyle={{ background: "#0d1728", border: "1px solid #233249", borderRadius: 10 }} />
          <Line type="monotone" dataKey="Revenue" stroke="#8b5cf6" strokeWidth={3} dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function CategoryChart({ data }: { data: DashboardData["category"] }) {
  if (!data.length) return <ChartEmpty />;
  return (
    <div className="chart-height">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ left: 45 }}>
          <CartesianGrid stroke="#233249" horizontal={false} />
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="Product Line" width={105} tick={{ fill: "#b9c4d4", fontSize: 10 }} axisLine={false} tickLine={false} />
          <Tooltip formatter={(value) => [currency(Number(value ?? 0)), "Revenue"]} contentStyle={{ background: "#0d1728", border: "1px solid #233249", borderRadius: 10 }} />
          <Bar dataKey="Revenue" fill="#3b82f6" radius={[0, 5, 5, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function BranchChart({ data }: { data: DashboardData["branch"] }) {
  if (!data.length) return <ChartEmpty />;
  return (
    <div className="chart-height">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data}>
          <CartesianGrid stroke="#233249" vertical={false} />
          <XAxis dataKey="Branch" tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} />
          <YAxis tickFormatter={(value: number) => `$${Math.round(value / 1000)}k`} tick={{ fill: "#8492a7", fontSize: 10 }} axisLine={false} tickLine={false} width={48} />
          <Tooltip formatter={(value) => [currency(Number(value ?? 0)), "Revenue"]} contentStyle={{ background: "#0d1728", border: "1px solid #233249", borderRadius: 10 }} />
          <Bar dataKey="Revenue" fill="#10b981" radius={[5, 5, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function PaymentChart({ data }: { data: DashboardData["payment_method"] }) {
  if (!data.length) return <ChartEmpty />;
  return (
    <div className="payment-chart">
      <div className="chart-height">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="Transactions" nameKey="Payment Method" innerRadius="58%" outerRadius="82%" paddingAngle={3}>
              {data.map((_, index) => <Cell key={index} fill={colors[index % colors.length]} />)}
            </Pie>
            <Tooltip contentStyle={{ background: "#0d1728", border: "1px solid #233249", borderRadius: 10 }} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="legend">{data.map((item, index) => <span key={item["Payment Method"]}><i style={{ background: colors[index % colors.length] }} />{item["Payment Method"]}<b>{item.Transactions}</b></span>)}</div>
    </div>
  );
}
