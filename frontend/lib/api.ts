export type ApiError = { status: number; code: string; message: string; details?: any };
let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
export const setToken = (t: string | null) => { accessToken = t; };
export const hasToken = () => accessToken !== null;

async function toError(r: Response): Promise<ApiError> {
  try { const j = await r.json(); return { status: r.status, code: j.error?.code ?? "error", message: j.error?.message ?? r.statusText, details: j.error?.details }; }
  catch { return { status: r.status, code: "error", message: r.statusText }; }
}

/** Renueva el access token con la cookie httpOnly de refresh (JavaScript nunca la ve). */
export async function refreshSession(): Promise<any | null> {
  if (!refreshing) {
    refreshing = fetch("/api/v1/auth/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}", credentials: "same-origin" })
      .then(async (r) => { if (!r.ok) { accessToken = null; return null; } const j = await r.json(); accessToken = j.access_token; return j; })
      .catch(() => null)
      .finally(() => { setTimeout(() => (refreshing = null), 0); }) as any;
  }
  return (refreshing as any).then((j: any) => j);
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; headers?: Record<string, string>; retry?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers ?? {}) };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  const r = await fetch(`/api/v1${path}`, { method: opts.method ?? "GET", headers, credentials: "same-origin", body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (r.status === 401 && accessToken && opts.retry !== false) {
    const ok = await refreshSession();
    if (ok) return api<T>(path, { ...opts, retry: false });
  }
  if (!r.ok) throw await toError(r);
  if (r.status === 204) return undefined as T;
  return r.json();
}
