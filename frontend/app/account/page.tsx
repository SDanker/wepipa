"use client";
import QRCode from "qrcode";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/components/AppProvider";
import Shell, { btn, btn2, card, input } from "@/components/Shell";
import { dateTime } from "@/lib/format";

export default function Account() {
  const { t, user, ready, lang, config, setSession, logout } = useApp();
  const router = useRouter();
  const [sessions, setSessions] = useState<any[]>([]); const [setup, setSetup] = useState<any>(null); const [qr, setQr] = useState("");
  const [code, setCode] = useState(""); const [pw, setPw] = useState(""); const [recovery, setRecovery] = useState<string[]>([]); const [err, setErr] = useState(""); const [info, setInfo] = useState("");
  const load = useCallback(async () => setSessions(await api("/auth/sessions")), []);
  useEffect(() => { if (ready && user) load().catch(() => {}); }, [ready, user, load]);
  const refreshUser = async () => { const me = await api("/me"); setSession({ access_token: "", user: me }); };
  if (ready && !user) return <Shell><p>{t("loginRequired")}</p></Shell>;
  const run = async (fn: () => Promise<void>) => { setErr(""); try { await fn(); } catch (e: any) { setErr(e.message); } };
  return (
    <Shell>
      <h1 className="mb-4 text-xl font-semibold">{t("account")}</h1>
      {err && <p className="mb-3 text-sm text-red-600" role="alert">{err}</p>}{info && <p className="mb-3 text-sm text-green-600">{info}</p>}
      <div className="space-y-4">
        {user && !user.email_verified && <div className={`${card} flex items-center justify-between text-sm`}>{t("unverified")}
          <button className={btn2} onClick={() => run(async () => { await api("/auth/resend-verification", { method: "POST" }); setInfo(t("checkMail")); })}>{t("resend")}</button></div>}
        <div className={`${card} space-y-3`}>
          <div className="flex items-center justify-between"><h2 className="font-semibold">{t("twofa")}</h2><span className="text-sm">{user?.totp_enabled ? t("twofaOn") : t("twofaOff")}</span></div>
          {!user?.totp_enabled && !setup && <button className={btn} onClick={() => run(async () => { const s = await api("/auth/2fa/setup", { method: "POST" }); setSetup(s); setQr(await QRCode.toDataURL(s.otpauth_uri, { width: 200, margin: 1 })); })}>{t("enable")}</button>}
          {setup && !user?.totp_enabled && <div className="space-y-2"><p className="text-sm">{t("scanQr")}</p><img src={qr} alt="QR" className="rounded bg-white p-1" /><p className="break-all text-xs text-slate-500">{setup.secret}</p>
            <div className="flex gap-2"><input className={input} placeholder={t("code")} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className={btn} onClick={() => run(async () => { const r = await api("/auth/2fa/enable", { method: "POST", body: { code } }); setRecovery(r.recovery_codes); setSetup(null); setCode(""); await refreshUser(); })}>{t("enable")}</button></div></div>}
          {recovery.length > 0 && <div className="rounded-lg bg-amber-50 p-3 text-sm dark:bg-amber-950"><b>{t("recoveryCodes")}</b><pre className="mt-2 select-all">{recovery.join("\n")}</pre></div>}
          {user?.totp_enabled && <div className="grid gap-2 sm:grid-cols-3"><input className={input} type="password" placeholder={t("password")} value={pw} onChange={(e) => setPw(e.target.value)} />
            <input className={input} placeholder={t("code")} value={code} onChange={(e) => setCode(e.target.value)} />
            <button className={btn2} onClick={() => run(async () => { await api("/auth/2fa/disable", { method: "POST", body: { password: pw, code } }); setPw(""); setCode(""); await refreshUser(); })}>{t("disable")}</button></div>}
        </div>
        <div className={`${card} space-y-2`}><h2 className="font-semibold">{t("sessions")}</h2>
          {sessions.map((s) => <div key={s.id} className="flex items-center justify-between gap-2 text-sm"><span className="truncate">{s.platform} · {s.device_name ?? "—"} · {dateTime(s.last_used_at, config?.timezone ?? "UTC", lang)}{s.current && ` (${t("current")})`}</span>
            {!s.current && <button className={btn2} onClick={() => run(async () => { await api(`/auth/sessions/${s.id}`, { method: "DELETE" }); await load(); })}>{t("revoke")}</button>}</div>)}</div>
        <div className={`${card} space-y-2`}><h2 className="font-semibold text-red-600">{t("deleteAccount")}</h2><p className="text-sm text-slate-500">{t("deleteAccountHelp")}</p>
          <div className="flex gap-2"><input className={input} type="password" placeholder={t("password")} value={pw} onChange={(e) => setPw(e.target.value)} />
            <button className={btn2} onClick={() => run(async () => { if (!confirm(t("confirm"))) return; await api("/me/delete", { method: "POST", body: { password: pw } }); await logout(); router.push("/"); })}>{t("delete")}</button></div></div>
      </div>
    </Shell>
  );
}
