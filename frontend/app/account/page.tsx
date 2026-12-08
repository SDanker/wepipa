"use client";
import QRCode from "qrcode";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import ConfirmButton from "@/components/ConfirmButton";
import { useApp } from "@/components/AppProvider";
import { btn, btn2, card, input } from "@/components/Shell";
import { dateTime } from "@/lib/format";
import { errorKey, type Key } from "@/lib/i18n";

const PREFS: [string, string][] = [["complete", "nComplete"], ["error", "nError"], ["downloaded", "nDownloaded"], ["expiring", "nExpiring"], ["expired", "nExpired"], ["received", "nReceived"], ["admin", "nAdmin"]];

function ChangePassword({ onChanged }: { onChanged: () => void }) {
  const { t } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key>();
  const [changed, setChanged] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const newPassword = data.get("newPassword");
    setChanged(false);
    if (newPassword !== data.get("confirmation")) {
      setError("passwordMismatch");
      return;
    }
    if (typeof newPassword !== "string" || [...newPassword].length < 10 || [...newPassword].length > 256) {
      setError("passwordLength");
      return;
    }
    setError(undefined);
    setBusy(true);
    try {
      await api("/auth/change-password", {
        method: "POST",
        body: { current_password: data.get("currentPassword"), new_password: newPassword },
      });
      form.reset();
      setChanged(true);
      onChanged();
    } catch (e) {
      setError(errorKey(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className={`${card} space-y-3`} onSubmit={submit} aria-labelledby="change-password-heading">
      <h2 id="change-password-heading" className="font-semibold">{t("changePassword")}</h2>
      <fieldset disabled={busy} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="space-y-1 text-sm">
            <span>{t("currentPassword")}</span>
            <input name="currentPassword" className={input} type="password" autoComplete="current-password" required />
          </label>
          <label className="space-y-1 text-sm">
            <span>{t("newPassword")}</span>
            <input name="newPassword" className={input} type="password" autoComplete="new-password" aria-describedby="password-length" required />
          </label>
          <label className="space-y-1 text-sm">
            <span>{t("confirmPassword")}</span>
            <input name="confirmation" className={input} type="password" autoComplete="new-password" required />
          </label>
        </div>
        <p id="password-length" className="text-sm text-slate-500">{t("passwordLength")}</p>
        <button className={btn} type="submit">{t("changePassword")}</button>
      </fieldset>
      {error && <p className="text-sm text-red-600" role="alert">{t(error)}</p>}
      {changed && <p className="text-sm text-green-600" role="status">{t("passwordChanged")}</p>}
    </form>
  );
}

function Notifications() {
  const { t, user } = useApp(); const [p, setP] = useState<any>(null); const [devs, setDevs] = useState<any[]>([]);
  useEffect(() => { api("/notifications/prefs").then(setP); api("/devices").then(setDevs); }, []);
  if (!p) return null;
  return (<div className={`${card} space-y-2`}><h2 className="font-semibold">{t("notifications")}</h2>
    {PREFS.filter(([k]) => k !== "admin" || user?.role === "admin").map(([k, label]) => <label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!p[k]} onChange={async (e) => setP(await api("/notifications/prefs", { method: "PUT", body: { [k]: e.target.checked } }))} />{t(label as any)}</label>)}
    <p className="pt-2 text-sm font-medium">{t("devices")}</p>{devs.length === 0 && <p className="text-sm text-slate-500">{t("none")}</p>}
    {devs.map((d) => <div key={d.id} className="flex items-center justify-between text-sm"><span>{d.name ?? d.id.slice(0, 8)} · {d.environment}</span><button className={btn2} onClick={async () => { await api(`/devices/${d.id}`, { method: "DELETE" }); setDevs(devs.filter((x) => x.id !== d.id)); }}>{t("delete")}</button></div>)}</div>);
}

function ApiKeys() {
  const { t, user } = useApp(); const [keys, setKeys] = useState<any[]>([]); const [name, setName] = useState(""); const [sc, setSc] = useState<string[]>(["transfers:write", "transfers:read"]); const [lim, setLim] = useState("120"); const [fresh, setFresh] = useState(""); const [err, setErr] = useState<Key>();
  const load = async () => setKeys(await api("/api-keys")); useEffect(() => { load(); }, []);
  const all = ["transfers:read", "transfers:write", ...(user?.role === "admin" ? ["admin:read"] : [])];
  return (<div className={`${card} space-y-3`}><h2 className="font-semibold">{t("apiKeys")}</h2>
    <div className="grid gap-2 sm:grid-cols-4"><input className={input} placeholder={t("appName")} value={name} onChange={(e) => setName(e.target.value)} />
      <input className={input} type="number" min={1} placeholder={t("rateLimit")} value={lim} onChange={(e) => setLim(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2 text-xs sm:col-span-2">{all.map((s) => <label key={s} className="flex items-center gap-1"><input type="checkbox" checked={sc.includes(s)} onChange={(e) => setSc(e.target.checked ? [...sc, s] : sc.filter((x) => x !== s))} />{s}</label>)}</div>
      <button className={`${btn} sm:col-span-4`} onClick={async () => { setErr(undefined); try { const k = await api("/api-keys", { method: "POST", body: { name, scopes: sc, rate_limit_per_minute: Number(lim) } }); setFresh(k.key); setName(""); load(); } catch (x) { setErr(errorKey(x)); } }}>{t("newKey")}</button></div>
    {err && <p className="text-sm text-red-600">{t(err)}</p>}
    {fresh && <div className="rounded-lg bg-amber-50 p-3 text-sm dark:bg-amber-950"><b>{t("keyOnce")}</b><pre className="mt-1 select-all break-all whitespace-pre-wrap">{fresh}</pre></div>}
    {keys.map((k) => <div key={k.id} className="flex items-center justify-between gap-2 border-t border-slate-200 pt-2 text-sm dark:border-slate-800"><span className={`truncate ${k.revoked ? "line-through opacity-60" : ""}`}><b>{k.name}</b> · {k.prefix} · {k.scopes.join(",")} · {k.rate_limit_per_minute}/min</span>
      {!k.revoked && <button className={btn2} onClick={async () => { await api(`/api-keys/${k.id}`, { method: "DELETE" }); load(); }}>{t("revoke")}</button>}</div>)}</div>);
}

export default function Account() {
  const { t, user, ready, lang, config, setSession } = useApp();
  const router = useRouter();
  const [sessions, setSessions] = useState<any[]>([]); const [setup, setSetup] = useState<any>(null); const [qr, setQr] = useState("");
  const [code, setCode] = useState(""); const [pw, setPw] = useState(""); const [recovery, setRecovery] = useState<string[]>([]); const [err, setErr] = useState<Key>(); const [info, setInfo] = useState<Key>();
  const [deletePassword, setDeletePassword] = useState("");
  const load = useCallback(async () => setSessions(await api("/auth/sessions")), []);
  useEffect(() => { if (ready && user) load().catch(() => {}); }, [ready, user, load]);
  const refreshUser = async () => { const me = await api("/me"); setSession({ user: me }); };
  if (!ready) return <p role="status">{t("loading")}</p>;
  if (!user) return <p className={card}>{t("loginRequired")}</p>;
  const run = async (fn: () => Promise<void>) => { setErr(undefined); try { await fn(); } catch (e) { setErr(errorKey(e)); } };
  return (
    <>
      <h1 className="page-title mb-6">{t("account")}</h1>
      {err && <p className="mb-3 text-sm text-red-600" role="alert">{t(err)}</p>}{info && <p className="mb-3 text-sm text-green-600">{t(info)}</p>}
      <div className="space-y-4">
        {user && !user.email_verified && <div className={`${card} flex items-center justify-between text-sm`}>{t("unverified")}
          <button className={btn2} onClick={() => run(async () => { await api("/auth/resend-verification", { method: "POST" }); setInfo("checkMail"); })}>{t("resend")}</button></div>}
        <ChangePassword onChanged={() => { load().catch(() => {}); }} />
        <div className={`${card} space-y-3`}>
          <div className="flex items-center justify-between"><h2 className="font-semibold">{t("twofa")}</h2><span className="text-sm">{user?.totp_enabled ? t("twofaOn") : t("twofaOff")}</span></div>
          {!user?.totp_enabled && !setup && <button className={btn} onClick={() => run(async () => { const s = await api("/auth/2fa/setup", { method: "POST" }); setSetup(s); setQr(await QRCode.toDataURL(s.otpauth_uri, { width: 200, margin: 1 })); })}>{t("enable")}</button>}
          {setup && !user?.totp_enabled && <div className="panel-enter space-y-2"><p className="text-sm">{t("scanQr")}</p>{qr && <img src={qr} alt={t("qr")} className="rounded bg-white p-1" />}<p className="break-all text-xs text-slate-500">{setup.secret}</p>
            <div className="flex gap-2"><input className={input} placeholder={t("code")} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className={btn} onClick={() => run(async () => { const r = await api("/auth/2fa/enable", { method: "POST", body: { code } }); setRecovery(r.recovery_codes); setSetup(null); setCode(""); await refreshUser(); })}>{t("enable")}</button></div></div>}
          {recovery.length > 0 && <div className="rounded-lg bg-amber-50 p-3 text-sm dark:bg-amber-950"><b>{t("recoveryCodes")}</b><pre className="mt-2 select-all">{recovery.join("\n")}</pre></div>}
          {user?.totp_enabled && <div className="grid gap-2 sm:grid-cols-3"><input className={input} type="password" placeholder={t("password")} value={pw} onChange={(e) => setPw(e.target.value)} />
            <input className={input} placeholder={t("code")} value={code} onChange={(e) => setCode(e.target.value)} />
            <button className={btn2} onClick={() => run(async () => { await api("/auth/2fa/disable", { method: "POST", body: { password: pw, code } }); setPw(""); setCode(""); await refreshUser(); })}>{t("disable")}</button></div>}
        </div>
        {user && <Notifications />}{user && <ApiKeys />}
        <div className={`${card} space-y-2`}><h2 className="font-semibold">{t("sessions")}</h2>
          {sessions.map((s) => <div key={s.id} className="flex items-center justify-between gap-2 text-sm"><span className="truncate">{s.platform} · {s.device_name ?? "—"} · {dateTime(s.last_used_at, config?.timezone ?? "UTC", lang)}{s.current && ` (${t("current")})`}</span>
            {!s.current && <button className={btn2} onClick={() => run(async () => { await api(`/auth/sessions/${s.id}`, { method: "DELETE" }); await load(); })}>{t("revoke")}</button>}</div>)}</div>
        <div className={`${card} space-y-2`}>
          <p className="text-sm text-slate-500">{t("deleteAccountHelp")}</p>
          <ConfirmButton
            label={t("deleteAccount")}
            title={t("deleteAccount")}
            description={t("deleteAccountHelp")}
            onClose={() => setDeletePassword("")}
            onConfirm={async () => {
              await api("/me/delete", { method: "POST", body: { password: deletePassword } });
              setDeletePassword("");
              setSession(null);
              router.replace("/");
            }}
          >
            <label className="mt-4 block space-y-1 text-sm">
              <span>{t("currentPassword")}</span>
              <input className={input} type="password" autoComplete="current-password" required maxLength={256}
                value={deletePassword} onChange={(event) => setDeletePassword(event.target.value)} />
            </label>
          </ConfirmButton>
        </div>
      </div>
    </>
  );
}
