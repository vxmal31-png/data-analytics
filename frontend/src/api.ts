export type User = {
  id: string;
  email: string;
  role: "admin" | "staff";
  is_active: boolean;
};

export type Sale = Record<string, unknown>;
export type Filters = {
  startDate: string;
  endDate: string;
  branch: string;
  category: string;
  paymentMethod: string;
};
export type FilterOptions = {
  branches: string[];
  categories: string[];
  payment_methods: string[];
};
export type DashboardData = {
  kpis: {
    total_revenue: number;
    total_transactions: number;
    total_quantity: number;
    average_sale: number;
  };
  monthly: { Month: string; Revenue: number; "Quantity Sold": number }[];
  category: { "Product Line": string; Revenue: number; "Quantity Sold": number; Transactions: number }[];
  branch: { Branch: string; Revenue: number; "Quantity Sold": number; Transactions: number }[];
  payment_method: { "Payment Method": string; Revenue: number; "Quantity Sold": number; Transactions: number }[];
  yearly: { Year: number; Revenue: number; "Quantity Sold": number; Transactions: number }[];
  recent: Sale[];
  options: FilterOptions;
};
export type SalesPage = {
  sales: Sale[];
  total: number;
  page: number;
  page_size: number;
};
export type UploadPreview = {
  source_rows: number;
  valid_rows: number;
  importable_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  existing_duplicates: number;
  columns: string[];
  preview: Sale[];
  invalid_details: { row: number; invoice_id: string; reasons: string[] }[];
  missing_values: Record<string, number>;
};
export type UploadResult = {
  source_rows: number;
  valid_rows: number;
  skipped_rows: number;
  newly_imported_details: number;
  invalid_rows: number;
  duplicate_rows: number;
  existing_duplicates: number;
  invalid_details: { row: number; invoice_id: string; reasons: string[] }[];
};
export type ReportHistory = {
  id: string;
  report_type: string;
  filters: Record<string, unknown>;
  created_at: string;
};

type AuthResponse = {
  access_token: string;
  token_type: string;
  user: User;
};

const configuredApiUrl = import.meta.env.VITE_API_URL?.trim();
const API_URL = configuredApiUrl?.replace(/\/$/, "") || "";
if (!API_URL) {
  throw new Error("VITE_API_URL is required in the Vercel production environment.");
}
const TOKEN_KEY = "marketpulse.access_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

async function request<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  let body: { detail?: string; error?: string; [key: string]: unknown } = {};
  try {
    body = await response.json();
  } catch {
    body = {};
  }
  if (!response.ok) {
    throw new Error(body.detail || body.error || `Request failed (${response.status})`);
  }
  return body as T;
}

async function requestBlob(path: string, token: string): Promise<Blob> {
  const response = await fetch(`${API_URL}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new Error(`Report download failed (${response.status})`);
  }
  return response.blob();
}

function queryString(filters: Filters): string {
  const params = new URLSearchParams();
  if (filters.startDate) params.set("start_date", filters.startDate);
  if (filters.endDate) params.set("end_date", filters.endDate);
  if (filters.branch) params.set("branch", filters.branch);
  if (filters.category) params.set("category", filters.category);
  if (filters.paymentMethod) params.set("payment_method", filters.paymentMethod);
  const value = params.toString();
  return value ? `?${value}` : "";
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  const result = await request<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  localStorage.setItem(TOKEN_KEY, result.access_token);
  return result;
}

export async function register(email: string, password: string): Promise<void> {
  await request("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function me(token: string): Promise<User> {
  const result = await request<{ user: User }>("/auth/me", {}, token);
  return result.user;
}

export async function logout(token: string): Promise<void> {
  await request("/auth/logout", { method: "POST" }, token);
  clearToken();
}

export async function changePassword(token: string, currentPassword: string, newPassword: string): Promise<void> {
  await request("/auth/password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  }, token);
}

export async function fetchDashboard(token: string, filters: Filters): Promise<DashboardData> {
  return request<DashboardData>(`/dashboard/overview${queryString(filters)}`, {}, token);
}

export async function fetchAnalysis(token: string, filters: Filters): Promise<DashboardData> {
  return request<DashboardData>(`/analysis${queryString(filters)}`, {}, token);
}

export async function fetchSalesPage(
  token: string,
  filters: Filters,
  page: number,
  pageSize: number,
  search: string,
  sortBy: string,
  sortDirection: "asc" | "desc",
): Promise<SalesPage> {
  const params = new URLSearchParams(queryString(filters).slice(1));
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (search) params.set("search", search);
  params.set("sort_by", sortBy);
  params.set("sort_direction", sortDirection);
  return request<SalesPage>(`/sales?${params.toString()}`, {}, token);
}

export async function fetchSale(token: string, invoiceId: string): Promise<Sale> {
  const result = await request<{ sale: Sale }>(`/sales/${encodeURIComponent(invoiceId)}`, {}, token);
  return result.sale;
}

export async function fetchFilterOptions(token: string): Promise<FilterOptions> {
  return request<FilterOptions>("/sales/options", {}, token);
}

export async function previewCsv(token: string, file: File): Promise<UploadPreview> {
  const form = new FormData();
  form.append("file", file);
  return request<UploadPreview>("/sales/import/preview", {
    method: "POST",
    body: form,
  }, token);
}

export async function importCsv(token: string, file: File): Promise<UploadResult> {
  const form = new FormData();
  form.append("file", file);
  return request<UploadResult>("/sales/import", {
    method: "POST",
    body: form,
  }, token);
}

export async function saveReport(token: string, reportType: string, filters: Filters, payload: unknown): Promise<void> {
  await request("/reports", {
    method: "POST",
    body: JSON.stringify({ report_type: reportType, filters, payload }),
  }, token);
}

export async function fetchReportHistory(token: string): Promise<ReportHistory[]> {
  const result = await request<{ reports: ReportHistory[] }>("/reports", {}, token);
  return result.reports;
}

export async function exportReport(token: string, filters: Filters, format: "csv" | "pdf"): Promise<Blob> {
  const params = new URLSearchParams(queryString(filters).slice(1));
  params.set("format", format);
  return requestBlob(`/reports/export?${params.toString()}`, token);
}
