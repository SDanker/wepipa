"use client";
import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import ConfirmButton from "@/components/ConfirmButton";
import { useApp } from "@/components/AppProvider";
import { btn, btn2, card, input } from "@/components/Shell";
import { bytes, dateTime, duration, expLabel } from "@/lib/format";
import { errorKey, reportReasons, transferStatusKey, type Key } from "@/lib/i18n";

const GB = 1024 ** 3;

/** Convierte el texto en GB a bytes: "" = sin cuota (null), undefined = valor inválido. */
function quotaBytes(text: string): number | null | undefined {
  const v = text.trim();
  if (!v) return null;
  const n = Number(v.replace(",", "."));
  return Number.isFinite(n) && n >= 0 ? Math.round(n * GB) : undefined;
}
const quotaGB = (b: number | null | undefined) => (b == null ? "" : String(Math.round((b / GB) * 100) / 100));
const LEVEL: Record<string, string> = { ok: "bg-green-500", warning: "bg-yellow-500", high: "bg-orange-500", critical: "bg-red-500", full: "bg-red-700" };

function Dashboard() {
  const { t, lang, config } = useApp();
  const [s, setS] = useState<any>(null); const [st, setSt] = useState<any>(null); const [out, setOut] = useState("");
  const load = useCallback(async () => { const [a, b] = await Promise.all([api("/admin/storage"), api("/admin/stats")]); setS(a); setSt(b); }, []);
  useEffect(() => { load(); const i = setInterval(load, 15000); return () => clearInterval(i); }, [load]);
  if (!s || !st) return <p>{t("loading")}</p>;
  const pct = s.max_bytes ? Math.min(100, (s.usage_ratio * 100)) : 100;
  const days = [...st.daily].reverse().slice(-30); const max = Math.max(1, ...days.map((d: any) => Math.max(d.bytes_uploaded, d.bytes_freed)));
  return (
    <div className="space-y-4">
      <div className={`${card} space-y-3`}>
        <div className="flex justify-between"><h2 className="font-semibold">{t("capacity")}</h2><span className="text-sm">{(s.usage_ratio * 100).toFixed(2)}% · {s.level}</span></div>
        <div className="flex h-4 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" role="img" aria-label={`${pct.toFixed(1)}%`}>
          <div className={LEVEL[s.level]} style={{ width: `${(s.used_bytes / s.max_bytes) * 100}%` }} /><div className="bg-slate-400" style={{ width: `${(s.reserved_bytes / s.max_bytes) * 100}%` }} /></div>
        <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4"><div>{t("capacity")}<br /><b>{bytes(s.max_bytes)}</b></div><div>{t("used")}<br /><b>{bytes(s.used_bytes)}</b></div>
          <div>{t("reserved")}<br /><b>{bytes(s.reserved_bytes)}</b></div><div>{t("available")}<br /><b>{bytes(s.available_bytes)}</b></div></div>
        {!s.storage_available && <p className="rounded bg-red-100 p-2 text-sm text-red-800">⚠ {t("storageUnavailable")}</p>}
      </div>
      <div className="grid gap-3 sm:grid-cols-4">{[[t("users"), st.users], [t("transfers") + " (" + t("active") + ")", st.transfers_by_status.active ?? 0], [t("uploadingS"), st.transfers_by_status.uploading ?? 0], [t("downloads"), st.daily.reduce((a: number, d: any) => a + d.downloads, 0)]].map(([k, v]: any) =>
        <div key={k} className={card}><div className="text-sm text-slate-500">{k}</div><div className="text-2xl font-semibold">{v}</div></div>)}</div>
      <div className={card}><h2 className="mb-2 font-semibold">{t("daily")}</h2>
        <svg viewBox={`0 0 ${days.length * 14} 80`} className="h-32 w-full" role="img" aria-label={t("daily")}>
          {days.map((d: any, i: number) => <g key={d.day}><title>{`${d.day}: ↑${bytes(d.bytes_uploaded)} ↓${bytes(d.bytes_freed)}`}</title>
            <rect x={i * 14 + 1} y={80 - (d.bytes_uploaded / max) * 78} width="5" height={(d.bytes_uploaded / max) * 78} className="fill-brand" />
            <rect x={i * 14 + 7} y={80 - (d.bytes_freed / max) * 78} width="5" height={(d.bytes_freed / max) * 78} className="fill-slate-400" /></g>)}</svg></div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className={card}><h2 className="mb-2 font-semibold">{t("worker")}</h2>{st.worker ? <p className="text-sm">{st.worker.ok === "1" ? "✓ OK" : "✗ " + (st.worker.last_error ?? "")} · {dateTime(new Date(Number(st.worker.last_run_ts) * 1000).toISOString(), config?.timezone ?? "UTC", lang)}</p> : <p className="text-sm text-red-600">—</p>}
          <button className={`${btn2} mt-2`} onClick={async () => { setOut(JSON.stringify(await api("/admin/cleanup/run", { method: "POST" }))); load(); }}>{t("runCleanup")}</button>{out && <pre className="mt-2 overflow-auto text-xs">{out}</pre>}</div>
        <div className={card}><h2 className="mb-2 font-semibold">{t("sources")}</h2>{Object.entries(st.transfers_by_source).map(([k, v]: any) => <div key={k} className="flex justify-between text-sm"><span>{k}</span><b>{v}</b></div>)}<div className="flex justify-between text-sm"><span>{t("activeSessions")}</span><b>{st.active_sessions}</b></div></div></div>
      <div className={card}><h2 className="mb-2 font-semibold">{t("expiresAt")}</h2>{st.upcoming_expirations.map((x: any) => <div key={x.id} className="flex justify-between text-sm"><span className="truncate">{x.title ?? x.id.slice(0, 8)}</span><span>{duration(x.seconds_remaining, lang)} · {bytes(x.total_bytes)}</span></div>)}</div>
    </div>
  );
}

function Invitations() {
  const { t, lang, config } = useApp();
  const [invitation, setInvitation] = useState<{ url: string; expires_at: string; quota_bytes: number | null }>();
  const [quota, setQuota] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<Key>();

  async function create() {
    const quota_bytes = quotaBytes(quota);
    if (quota_bytes === undefined) { setError("invalidQuota"); return; }
    setBusy(true);
    setCopied(false);
    setError(undefined);
    try {
      setInvitation(await api("/admin/invitations", { method: "POST", body: { quota_bytes } }));
    } catch (e) {
      setError(errorKey(e));
    } finally {
      setBusy(false);
    }
  }

  async function copy(url: string) {
    setError(undefined);
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setError("copyInvitationFailed");
    }
  }

  return (
    <section className={`${card} space-y-3`} aria-labelledby="invitations-heading">
      <h2 id="invitations-heading" className="font-semibold">{t("invitations")}</h2>
      <p className="text-sm text-slate-500">{t("invitationHelp")}</p>
      <div className="flex flex-wrap items-end gap-2">
        <div className="space-y-1">
          <label className="block text-sm" htmlFor="invitation-quota">{t("invitationQuota")}</label>
          <input id="invitation-quota" className={`${input} w-48`} type="number" min={0} step="any" inputMode="decimal"
            placeholder={t("unlimited")} aria-describedby="invitation-quota-help" value={quota} onChange={(e) => setQuota(e.target.value)} />
        </div>
        <button type="button" className={btn} disabled={busy} onClick={create}>{t("createInvitation")}</button>
      </div>
      <p id="invitation-quota-help" className="text-xs text-slate-500">{t("quotaEmptyHelp")}</p>
      {invitation && <div className="space-y-2">
        <label className="block text-sm" htmlFor="invitation-url">{t("invitationLink")}</label>
        <div className="flex flex-wrap items-center gap-2">
          <input id="invitation-url" className={`${input} min-w-0 flex-1`} value={invitation.url} readOnly onFocus={(e) => e.target.select()} />
          <button type="button" className={btn2} onClick={() => copy(invitation.url)}>{t("copy")}</button>
          {copied && <span role="status" className="text-sm">{t("copied")}</span>}
        </div>
        <p className="text-sm text-slate-500">{t("expiresAt")} {dateTime(invitation.expires_at, config?.timezone ?? "UTC", lang)}</p>
        <p className="text-sm text-slate-500">{t("accountQuota")}: {invitation.quota_bytes == null ? t("unlimited") : bytes(invitation.quota_bytes)}</p>
      </div>}
      {error && <p role="alert" className="text-sm text-red-600">{t(error)}</p>}
    </section>
  );
}

function QuotaCell({ user, onSaved, onError }: { user: any; onSaved: () => void; onError: (k: Key | undefined) => void }) {
  const { t } = useApp();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const limit: number | null = user.quota_bytes ?? null;
  const used: number = user.used_bytes ?? 0;

  async function save() {
    const quota_bytes = quotaBytes(value);
    if (quota_bytes === undefined) { onError("invalidQuota"); return; }
    setBusy(true); onError(undefined);
    try {
      await api(`/admin/users/${user.id}`, { method: "PATCH", body: { quota_bytes } });
      setEditing(false); onSaved();
    } catch (x) { onError(errorKey(x)); } finally { setBusy(false); }
  }

  if (editing) return (
    <form className="flex items-center gap-1 py-1" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <input className={`${input} w-24`} type="number" min={0} step="any" inputMode="decimal" autoFocus aria-label={`${t("quota")} ${user.email}`}
        placeholder={t("unlimited")} title={t("quotaEmptyHelp")} value={value} onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") setEditing(false); }} />
      <button className={btn2} disabled={busy}>{t("save")}</button>
      <button type="button" className={btn2} onClick={() => setEditing(false)}>{t("cancel")}</button>
    </form>);
  return (
    <div className="flex flex-wrap items-center gap-2 py-1">
      <span className={limit != null && used > limit ? "text-red-600" : undefined}>
        {limit == null ? t("unlimited") : bytes(limit)}
        <span className="text-xs text-slate-500"> · {t("used")} {bytes(used)}</span>
      </span>
      <button type="button" className="text-xs underline text-slate-500 hover:text-current" aria-label={`${t("editQuota")} ${user.email}`}
        onClick={() => { setValue(quotaGB(limit)); setEditing(true); }}>{t("editQuota")}</button>
    </div>);
}

function UserAccountActions({ id, email, onPasswordChanged, onDeleted }: {
  id: string;
  email: string;
  onPasswordChanged: () => void;
  onDeleted?: () => void;
}) {
  const { t } = useApp();
  const [password, setPassword] = useState("");
  const path = `/admin/users/${id}`;
  return (
    <>
      <ConfirmButton label={t("changePassword")} title={`${t("changePassword")} · ${email}`}
        description={t("adminChangePasswordHelp")} confirmLabel={t("save")} destructive={false}
        onClose={() => setPassword("")} onConfirm={async () => {
          await api(path, { method: "PATCH", body: { password } });
          onPasswordChanged();
        }}>
        <label className="mt-4 block space-y-1 text-sm">
          <span>{t("newPassword")}</span>
          <input className={input} type="password" autoComplete="new-password" required minLength={10} maxLength={256}
            value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
      </ConfirmButton>
      {onDeleted && <ConfirmButton label={t("deleteUser")} title={`${t("deleteUser")} · ${email}`}
        description={t("deleteUserHelp")} confirmLabel={t("delete")} onConfirm={async () => {
          await api(path, { method: "DELETE" });
          onDeleted();
        }} />}
    </>
  );
}

function Users() {
  const { t, user } = useApp(); const [list, setList] = useState<any[]>([]); const [f, setF] = useState({ email: "", password: "", role: "user", quota: "" }); const [err, setErr] = useState<Key>();
  const [notice, setNotice] = useState<{ email: string; key: Key }>();
  const load = useCallback(async () => setList(await api("/admin/users")), []); useEffect(() => { load(); }, [load]);
  return (<div className="space-y-4">
    <Invitations />
    <form className={`${card} grid gap-2 sm:grid-cols-5`} onSubmit={async (e) => { e.preventDefault(); setErr(undefined); try { await api("/admin/users", { method: "POST", body: { email: f.email, password: f.password, role: f.role, quota_bytes: quotaBytes(f.quota) ?? null } }); setF({ email: "", password: "", role: "user", quota: "" }); load(); } catch (x) { setErr(errorKey(x)); } }}>
      <input className={input} type="email" required placeholder={t("email")} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
      <input className={input} type="password" required minLength={10} placeholder={t("password")} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
      <select className={input} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="user">{t("userRole")}</option><option value="admin">{t("adminRole")}</option></select>
      <input className={input} type="number" min={0} step="any" placeholder={t("quota")} value={f.quota} onChange={(e) => setF({ ...f, quota: e.target.value })} /><button className={btn}>{t("newUser")}</button>
      {err && <p role="alert" className="text-sm text-red-600 sm:col-span-5">{t(err)}</p>}</form>
    {notice && <p role="status" className="text-sm">{t(notice.key)} ({notice.email})</p>}
    <div className={`${card} overflow-x-auto`}><table className="w-full text-sm"><thead><tr className="text-left text-slate-500"><th>{t("email")}</th><th>{t("role")}</th><th>{t("quota")}</th><th>{t("active2")}</th><th /></tr></thead><tbody>
      {list.map((u) => <tr key={u.id} className="border-t border-slate-200 dark:border-slate-800"><td className="py-2">{u.email}</td><td>{t(u.role === "admin" ? "adminRole" : "userRole")}</td><td><QuotaCell user={u} onSaved={load} onError={setErr} /></td><td>{u.is_active ? "✓" : "✗"}</td>
        <td><div className="flex flex-wrap justify-end gap-2 py-1">
          <button className={btn2} onClick={async () => { try { await api(`/admin/users/${u.id}`, { method: "PATCH", body: { is_active: !u.is_active } }); load(); } catch (x) { setErr(errorKey(x)); } }}>{u.is_active ? t("disable") : t("enable")}</button>
          {u.id !== user?.id && <UserAccountActions id={u.id} email={u.email}
            onPasswordChanged={() => setNotice({ key: "adminPasswordChanged", email: u.email })}
            onDeleted={u.role === "user" ? () => {
              setList((current) => current.filter((account) => account.id !== u.id));
              setNotice({ key: "userDeleted", email: u.email });
            } : undefined} />}
        </div></td></tr>)}</tbody></table></div></div>);
}

function AllTransfers() {
  const { t, lang, config } = useApp(); const [items, setItems] = useState<any[]>([]);
  const load = useCallback(async () => setItems((await api("/admin/transfers?limit=100")).items), []); useEffect(() => { load(); }, [load]);
  return <div className={`${card} overflow-x-auto`}><table className="w-full text-sm"><thead><tr className="text-left text-slate-500"><th>{t("title")}</th><th>{t("status")}</th><th>{t("total")}</th><th>{t("downloads")}</th><th>{t("expiresAt")}</th><th /></tr></thead><tbody>
    {items.map((x) => {
      const status = transferStatusKey(x.status);
      return <tr key={x.id} className="border-t border-slate-200 dark:border-slate-800"><td className="py-2">{x.title ?? x.id.slice(0, 8)}</td><td>{status ? t(status) : x.status}{x.status !== "active" && x.status !== "uploading" && !x.physical_deleted ? ` (${t("pendingPurge")})` : ""}</td><td>{bytes(x.total_bytes)}</td><td>{x.download_count}</td><td>{dateTime(x.expires_at, config?.timezone ?? "UTC", lang)}</td>
        <td>{(x.status === "active" || x.status === "uploading") && <ConfirmButton label={t("delete")} title={t("deleteTransfer")} description={t("deleteTransferHelp")} onConfirm={async () => { await api(`/transfers/${x.id}`, { method: "DELETE" }); await load(); }} />}</td></tr>;
    })}</tbody></table></div>;
}

function AppQr() {
  const { t } = useApp(); const [img, setImg] = useState("");
  useEffect(() => { QRCode.toDataURL(`transferapp://configure?server=${encodeURIComponent(window.location.origin)}`, { width: 180, margin: 1 }).then(setImg); }, []);
  return <div className="flex items-center gap-4 border-t border-slate-200 pt-4 dark:border-slate-800">{img && <img src={img} alt="QR" className="h-32 w-32 rounded bg-white p-1" />}<div><h3 className="font-semibold">{t("appQrTitle")}</h3><p className="text-sm text-slate-500">{t("appQrHelp")}</p></div></div>;
}

function Settings() {
  const { t, lang, reloadConfig } = useApp(); const [s, setS] = useState<any>(null); const [msg, setMsg] = useState<Key>(); const [err, setErr] = useState<Key>();
  useEffect(() => { api("/admin/settings").then(setS); }, []);
  if (!s) return <p>{t("loading")}</p>;
  const all = [3600, 21600, 43200, 86400, 259200, 604800, 1209600, 1814400, 2592000];
  const set = (k: string, v: any) => setS({ ...s, [k]: v }); const br = (k: string, v: any) => setS({ ...s, branding: { ...s.branding, [k]: v } });
  async function save() { setErr(undefined); setMsg(undefined); try { const r = await api("/admin/settings", { method: "PUT", body: s }); setS(r); setMsg("saved"); reloadConfig(); } catch (x) { setErr(errorKey(x)); } }
  const row = "grid gap-3 sm:grid-cols-2";
  return (<div className={`${card} space-y-5`}>
    <div className={row}>
      <label className="text-sm">{t("registration")}<select className={input} value={s.registration_mode} onChange={(e) => set("registration_mode", e.target.value)}><option value="closed">{t("closed")}</option><option value="open">{t("open")}</option></select></label>
      <div className="space-y-2 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={s.allow_guest_uploads} onChange={(e) => set("allow_guest_uploads", e.target.checked)} />{t("guests")}</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={s.require_email_verification} onChange={(e) => set("require_email_verification", e.target.checked)} />{t("requireEmailVerification")}</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={s.show_sender} onChange={(e) => set("show_sender", e.target.checked)} />{t("showSender")}</label></div>
      <label className="text-sm">{t("maxFile")}<input className={input} type="number" step="any" value={+(s.max_file_bytes / GB).toFixed(3)} onChange={(e) => set("max_file_bytes", Math.round(Number(e.target.value) * GB))} /></label>
      <label className="text-sm">{t("maxTransfer")}<input className={input} type="number" step="any" value={+(s.max_transfer_bytes / GB).toFixed(3)} onChange={(e) => set("max_transfer_bytes", Math.round(Number(e.target.value) * GB))} /></label>
      <label className="text-sm">{t("maxStorage")}<input className={input} type="number" step="any" value={+(s.max_storage_bytes / 1e9).toFixed(1)} onChange={(e) => set("max_storage_bytes", Math.round(Number(e.target.value) * 1e9))} /></label>
      <label className="text-sm">{t("minAppVersion")}<input className={input} value={s.min_app_version} onChange={(e) => set("min_app_version", e.target.value)} /></label></div>
    <div><p className="mb-1 text-sm font-medium">{t("allowedExp")}</p><div className="flex flex-wrap gap-2">{all.map((v) => { const on = s.allowed_expirations.includes(v); return <button key={v} onClick={() => set("allowed_expirations", on ? s.allowed_expirations.filter((x: number) => x !== v) : [...s.allowed_expirations, v].sort((a: number, b: number) => a - b))} className={`rounded-full border px-3 py-1 text-sm ${on ? "border-brand bg-brand text-white" : "border-slate-300 dark:border-slate-700"}`}>{expLabel(v, lang)}</button>; })}</div></div>
    <div className={row}><h3 className="font-semibold sm:col-span-2">{t("branding")}</h3>
      <label className="text-sm">{t("appName")}<input className={input} value={s.branding.name} onChange={(e) => br("name", e.target.value)} /></label>
      <label className="text-sm">{t("logoUrl")}<input className={input} value={s.branding.logo_url ?? ""} onChange={(e) => br("logo_url", e.target.value || null)} /></label>
      <label className="text-sm">{t("bgUrl")}<input className={input} value={s.branding.background_url ?? ""} onChange={(e) => br("background_url", e.target.value || null)} /></label>
      <div className="flex gap-3 text-sm"><label>{t("primary")}<input type="color" className="ml-2 align-middle" value={s.branding.primary_color} onChange={(e) => br("primary_color", e.target.value)} /></label>
        <label>{t("accentC")}<input type="color" className="ml-2 align-middle" value={s.branding.accent_color} onChange={(e) => br("accent_color", e.target.value)} /></label></div></div>
    {err && <p className="text-sm text-red-600" role="alert">{t(err)}</p>}{msg && <p className="text-sm text-green-600">{t(msg)}</p>}
    <button className={btn} onClick={save}>{t("save")}</button>
    <AppQr /></div>);
}

function Integrations() {
  const { t } = useApp(); const [st, setSt] = useState<any>(null); const [hooks, setHooks] = useState<any[]>([]); const [dl, setDl] = useState<any[]>([]);
  const [f, setF] = useState({ name: "", url: "", events: "*" }); const [secret, setSecret] = useState(""); const [err, setErr] = useState<Key>(); const [to, setTo] = useState(""); const [info, setInfo] = useState("");
  const load = useCallback(async () => { const [a, b, c] = await Promise.all([api("/admin/integrations"), api("/admin/webhooks"), api("/admin/deliveries?limit=30")]); setSt(a); setHooks(b); setDl(c); }, []);
  useEffect(() => { load(); }, [load]);
  if (!st) return <p>{t("loading")}</p>;
  const badge = (ok: boolean) => <span className={`rounded-full px-2 py-0.5 text-xs ${ok ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300" : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"}`}>{ok ? t("configured") : t("notConfigured")}</span>;
  return (<div className="space-y-4">
    <div className={`${card} grid gap-2 sm:grid-cols-4`}>{[["SMTP", st.smtp], ["APNs", st.apns], ["Telegram", st.telegram], ["ClamAV", st.clamav]].map(([k, v]: any) => <div key={k} className="flex items-center justify-between text-sm"><b>{k}</b>{badge(v)}</div>)}
      <div className="flex gap-2 sm:col-span-4"><input className={input} placeholder={t("email")} value={to} onChange={(e) => setTo(e.target.value)} />
        <button className={btn2} onClick={async () => { setInfo(""); setErr(undefined); try { await api("/admin/smtp/test", { method: "POST", body: { to } }); setInfo("OK"); } catch (x) { setErr(errorKey(x)); } }}>SMTP {t("test")}</button></div>
      {info && <p className="text-sm text-green-600 sm:col-span-4">{info}</p>}</div>
    <div className={`${card} space-y-3`}><h2 className="font-semibold">{t("webhooks")}</h2>
      <form className="grid gap-2 sm:grid-cols-4" onSubmit={async (e) => { e.preventDefault(); setErr(undefined); try { const w = await api("/admin/webhooks", { method: "POST", body: { name: f.name, url: f.url, events: f.events.split(",").map((x) => x.trim()).filter(Boolean) } }); setSecret(w.secret); setF({ name: "", url: "", events: "*" }); load(); } catch (x) { setErr(errorKey(x)); } }}>
        <input className={input} required placeholder={t("appName")} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /><input className={`${input} sm:col-span-2`} required placeholder={t("url")} value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        <input className={input} placeholder={t("events")} value={f.events} onChange={(e) => setF({ ...f, events: e.target.value })} /><button className={`${btn} sm:col-span-4`}>{t("newWebhook")}</button></form>
      {err && <p className="text-sm text-red-600" role="alert">{t(err)}</p>}
      {secret && <div className="rounded-lg bg-amber-50 p-3 text-sm dark:bg-amber-950"><b>{t("secretOnce")}</b><pre className="mt-1 select-all break-all whitespace-pre-wrap">{secret}</pre></div>}
      {hooks.map((w) => <div key={w.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-2 text-sm dark:border-slate-800"><span className="truncate"><b>{w.name}</b> · {w.url} · {w.events.join(",")}</span>
        <span className="flex gap-2"><button className={btn2} onClick={async () => { await api(`/admin/webhooks/${w.id}/test`, { method: "POST" }); load(); }}>{t("test")}</button>
          <button className={btn2} onClick={async () => { await api(`/admin/webhooks/${w.id}`, { method: "PATCH", body: { active: !w.active } }); load(); }}>{w.active ? t("disable") : t("enable")}</button>
          <ConfirmButton label={t("delete")} title={t("deleteWebhook")} onConfirm={async () => { await api(`/admin/webhooks/${w.id}`, { method: "DELETE" }); await load(); }} /></span></div>)}</div>
    <div className={`${card} overflow-x-auto`}><h2 className="mb-2 font-semibold">{t("deliveries")}</h2><table className="w-full text-xs"><tbody>
      {dl.map((d) => <tr key={d.id} className="border-t border-slate-200 dark:border-slate-800"><td className="py-1 pr-3">{d.created_at.slice(0, 19).replace("T", " ")}</td><td className="pr-3">{d.channel}</td><td className="pr-3">{d.event}</td><td className={`pr-3 ${d.status === "failed" ? "text-red-600" : ""}`}>{d.status} ({d.attempts})</td><td className="truncate">{d.last_error}</td></tr>)}</tbody></table></div>
  </div>);
}

function Reports() {
  const { t } = useApp(); const [rows, setRows] = useState<any[]>([]);
  const load = useCallback(async () => setRows(await api("/admin/reports")), []); useEffect(() => { load(); }, [load]);
  const act = async (id: number, action: string) => { await api(`/admin/reports/${id}/resolve`, { method: "POST", body: { action } }); await load(); };
  return <div className="space-y-3">{rows.length === 0 && <p className="text-slate-500">{t("none")}</p>}{rows.map((r) => <div key={r.id} className={`${card} space-y-2 text-sm`}>
    <div className="flex justify-between"><b>{reportReasons.includes(r.reason) ? t(r.reason) : r.reason}</b><span className="text-slate-500">{r.created_at.slice(0, 16).replace("T", " ")}</span></div>
    {r.details && <p>{r.details}</p>}<p className="text-xs text-slate-500">{r.transfer_id}{r.contact ? ` · ${r.contact}` : ""}</p>
    <div className="flex gap-2"><ConfirmButton label={t("deleteTransfer")} title={t("deleteTransfer")} description={t("deleteTransferHelp")} onConfirm={() => act(r.id, "delete_transfer")} /><button className={btn2} onClick={() => act(r.id, "dismiss")}>{t("dismiss")}</button></div></div>)}</div>;
}

function Audit() {
  const [rows, setRows] = useState<any[]>([]); useEffect(() => { api("/admin/audit?limit=200").then(setRows); }, []);
  return <div className={`${card} overflow-x-auto`}><table className="w-full text-xs"><tbody>{rows.map((r) => <tr key={r.id} className="border-t border-slate-200 dark:border-slate-800"><td className="py-1 pr-3 whitespace-nowrap">{r.ts.slice(0, 19).replace("T", " ")}</td><td className="pr-3">{r.action}</td><td className="pr-3">{r.actor?.slice(0, 8)}</td><td className="truncate">{r.detail ? JSON.stringify(r.detail) : ""}</td></tr>)}</tbody></table></div>;
}

export default function Admin() {
  const { t, user, ready } = useApp(); const [tab, setTab] = useState("dashboard");
  if (!ready) return <p role="status">{t("loading")}</p>;
  if (user?.role !== "admin") return <p className={card}>{t("forbidden")}</p>;
  const tabs: [string, string][] = [["dashboard", t("dashboard")], ["users", t("users")], ["transfers", t("transfers")], ["settings", t("settings")], ["integrations", t("integrations")], ["reports", t("reports")], ["audit", t("audit")]];
  return (<>
    <h1 className="page-title mb-5">{t("admin")}</h1>
    <div className="segmented mb-6">{tabs.map(([k, v]) => <button key={k} type="button" className="segment" aria-pressed={tab === k} onClick={() => setTab(k)}>{v}</button>)}</div>
    <div key={tab} className="panel-enter">{tab === "dashboard" ? <Dashboard /> : tab === "users" ? <Users /> : tab === "transfers" ? <AllTransfers /> : tab === "settings" ? <Settings /> : tab === "integrations" ? <Integrations /> : tab === "reports" ? <Reports /> : <Audit />}</div>
  </>);
}
