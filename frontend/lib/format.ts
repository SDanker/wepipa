export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const u = ["KB", "MB", "GB", "TB"];
  let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
  return `${n.toFixed(n >= 100 ? 0 : 1)} ${u[i]}`;
}
export function duration(sec: number, lang = "es"): string {
  if (!isFinite(sec) || sec < 0) return "–";
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
  const u = lang === "es" ? { d: "d", h: "h", m: "min", s: "s" } : { d: "d", h: "h", m: "min", s: "s" };
  if (d > 0) return `${d}${u.d} ${h}${u.h}`;
  if (h > 0) return `${h}${u.h} ${m}${u.m}`;
  if (m > 0) return `${m}${u.m} ${s}${u.s}`;
  return `${s}${u.s}`;
}
export function expLabel(sec: number, lang: string): string {
  const es = lang === "es";
  if (sec < 86400) { const h = sec / 3600; return es ? `${h} hora${h > 1 ? "s" : ""}` : `${h} hour${h > 1 ? "s" : ""}`; }
  const d = sec / 86400; return es ? `${d} día${d > 1 ? "s" : ""}` : `${d} day${d > 1 ? "s" : ""}`;
}
export function dateTime(iso: string | null, tz: string, lang: string): string {
  if (!iso) return "–";
  return new Intl.DateTimeFormat(lang === "es" ? "es-CL" : "en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: tz }).format(new Date(iso));
}
