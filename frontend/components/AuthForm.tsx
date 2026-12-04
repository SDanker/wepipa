"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "./AppProvider";
import Shell, { btn, card, input } from "./Shell";

function Inner({ mode }: { mode: "login" | "register" | "forgot" | "reset" | "verify" }) {
  const { t, setSession, config } = useApp();
  const router = useRouter(); const q = useSearchParams(); const token = q.get("token") ?? "";
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [code, setCode] = useState("");
  const [needMfa, setNeedMfa] = useState(false); const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);

  useEffect(() => { if (mode === "verify" && token) api("/auth/verify-email", { method: "POST", body: { token } }).then(() => setMsg(t("emailVerified"))).catch((e) => setErr(e.message)); }, [mode, token]);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(""); setMsg(""); setBusy(true);
    try {
      if (mode === "login" || mode === "register") {
        const j = await api(`/auth/${mode}`, { method: "POST", body: { email, password, platform: "web", device_name: navigator.userAgent.slice(0, 80), totp_code: needMfa ? code : undefined } });
        setSession(j); router.push("/");
      } else if (mode === "forgot") { await api("/auth/forgot-password", { method: "POST", body: { email } }); setMsg(t("checkMail")); }
      else if (mode === "reset") { await api("/auth/reset-password", { method: "POST", body: { token, password } }); setMsg(t("resetDone")); }
    } catch (x: any) { if (x.code === "mfa_required") setNeedMfa(true); else setErr(x.message); }
    setBusy(false);
  }
  const title = { login: t("login"), register: t("register"), forgot: t("forgot"), reset: t("newPassword"), verify: t("verifyEmail") }[mode];
  return (
    <form onSubmit={submit} className={`${card} mx-auto max-w-sm space-y-3`}>
      <h1 className="text-xl font-semibold">{title}</h1>
      {(mode === "login" || mode === "register" || mode === "forgot") && <input className={input} type="email" required autoComplete="email" placeholder={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} />}
      {(mode === "login" || mode === "register" || mode === "reset") && <input className={input} type="password" required minLength={mode === "login" ? 1 : 10} autoComplete={mode === "login" ? "current-password" : "new-password"} placeholder={mode === "reset" ? t("newPassword") : t("password")} value={password} onChange={(e) => setPassword(e.target.value)} />}
      {needMfa && <input className={input} autoFocus inputMode="numeric" autoComplete="one-time-code" placeholder={t("code")} value={code} onChange={(e) => setCode(e.target.value)} />}
      {err && <p className="text-sm text-red-600" role="alert">{err}</p>}{msg && <p className="text-sm text-green-600">{msg}</p>}
      {mode !== "verify" && <button className={`${btn} w-full`} disabled={busy}>{mode === "forgot" ? t("sendLink") : mode === "reset" ? t("save") : title}</button>}
      <div className="flex justify-between text-sm text-slate-500">
        {mode === "login" && <><Link href="/forgot">{t("forgot")}</Link>{config?.features?.registration && <Link href="/register">{t("register")}</Link>}</>}
        {mode === "register" && <Link href="/login">{t("haveAccount")} {t("login")}</Link>}
        {(mode === "forgot" || mode === "reset" || mode === "verify") && <Link href="/login">{t("login")}</Link>}
      </div>
    </form>
  );
}
export default function AuthForm({ mode }: { mode: "login" | "register" | "forgot" | "reset" | "verify" }) {
  return <Shell><Suspense><Inner mode={mode} /></Suspense></Shell>;
}
