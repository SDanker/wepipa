"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { errorKey, type Key } from "@/lib/i18n";
import { useApp } from "./AppProvider";
import { btn, card, input } from "./Shell";

function Inner({ mode }: { mode: "login" | "register" | "forgot" | "reset" | "verify" }) {
  const { t, setSession, config } = useApp();
  const router = useRouter(); const q = useSearchParams(); const token = q.get("token") ?? "";
  const invitation = mode === "register" ? q.get("invite") : null;
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [code, setCode] = useState("");
  const [needMfa, setNeedMfa] = useState(false); const [msg, setMsg] = useState<Key>(); const [err, setErr] = useState<Key>(); const [busy, setBusy] = useState(false);

  useEffect(() => { if (mode === "verify" && token) api("/auth/verify-email", { method: "POST", body: { token } }).then(() => setMsg("emailVerified")).catch((e) => setErr(errorKey(e))); }, [mode, token]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(undefined); setMsg(undefined); setBusy(true);
    try {
      if (mode === "login" || mode === "register") {
        const path = invitation === null ? `/auth/${mode}` : "/auth/accept-invitation";
        const j = await api(path, { method: "POST", body: {
          email, password, platform: "web", device_name: navigator.userAgent.slice(0, 80),
          totp_code: needMfa ? code : undefined, token: invitation ?? undefined,
        } });
        setSession(j);
        if (invitation === null) router.push("/");
        else router.replace("/");
      } else if (mode === "forgot") { await api("/auth/forgot-password", { method: "POST", body: { email } }); setMsg("checkMail"); }
      else if (mode === "reset") { await api("/auth/reset-password", { method: "POST", body: { token, password } }); setMsg("resetDone"); }
    } catch (x: any) { if (x?.code === "mfa_required") setNeedMfa(true); else setErr(errorKey(x)); }
    setBusy(false);
  }
  const title = { login: t("login"), register: t("register"), forgot: t("forgot"), reset: t("newPassword"), verify: t("verifyEmail") }[mode];
  return (
    <form onSubmit={submit} className={`${card} mx-auto max-w-md space-y-4`}>
      <h1 className="page-title">{invitation === null ? title : t("acceptInvitation")}</h1>
      {(mode === "login" || mode === "register" || mode === "forgot") && <input className={input} type="email" aria-label={t("email")} required autoComplete="email" placeholder={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} />}
      {(mode === "login" || mode === "register" || mode === "reset") && <input className={input} type="password" aria-label={mode === "reset" ? t("newPassword") : t("password")} required minLength={mode === "login" ? 1 : 10} autoComplete={mode === "login" ? "current-password" : "new-password"} placeholder={mode === "reset" ? t("newPassword") : t("password")} value={password} onChange={(e) => setPassword(e.target.value)} />}
      {needMfa && <input className={`${input} panel-enter`} autoFocus inputMode="numeric" autoComplete="one-time-code" aria-label={t("code")} placeholder={t("code")} value={code} onChange={(e) => setCode(e.target.value)} />}
      {err && <p className="text-sm text-red-600" role="alert">{t(err)}</p>}{msg && <p className="text-sm text-green-600">{t(msg)}</p>}
      {mode !== "verify" && <button className={`${btn} w-full`} disabled={busy}>{mode === "forgot" ? t("sendLink") : mode === "reset" ? t("save") : title}</button>}
      <div className="muted flex flex-wrap justify-between gap-2 text-sm">
        {mode === "login" && <><Link href="/forgot">{t("forgot")}</Link>{config?.features?.registration && <Link href="/register">{t("register")}</Link>}</>}
        {mode === "register" && <Link href="/login">{t("haveAccount")} {t("login")}</Link>}
        {(mode === "forgot" || mode === "reset" || mode === "verify") && <Link href="/login">{t("login")}</Link>}
      </div>
    </form>
  );
}
export default function AuthForm({ mode }: { mode: "login" | "register" | "forgot" | "reset" | "verify" }) {
  return <Suspense><Inner mode={mode} /></Suspense>;
}
