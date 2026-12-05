"use client";
import Link from "next/link";
import { useApp } from "./AppProvider";

export default function Shell({ children, wide }: { children: React.ReactNode; wide?: boolean }) {
  const { config, user, t, lang, setLang, dark, toggleDark, logout } = useApp();
  const b = config?.branding;
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100"
         style={b?.background_url ? { backgroundImage: `linear-gradient(rgb(0 0 0 / .35), rgb(0 0 0 / .35)), url(${b.background_url})`, backgroundSize: "cover", backgroundAttachment: "fixed" } : undefined}>
      <header className="sticky top-0 z-10 border-b border-slate-200/70 bg-white/80 backdrop-blur dark:border-slate-800 dark:bg-slate-900/80">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-3">
          <Link href="/" className="flex items-center gap-2 font-semibold">
            {b?.logo_url ? (
              <img src={b.logo_url} alt="" className="h-7 w-auto" />
            ) : (
              <img src="/transfer-logo.svg" alt="" width={36} height={36} className="shrink-0" />
            )}
            <span>{b?.name ?? "Transfer"}</span>
          </Link>
          <nav className="ml-4 hidden gap-1 text-sm sm:flex">
            <Link className="rounded-md px-3 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800" href="/">{t("send")}</Link>
            {user && <Link className="rounded-md px-3 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800" href="/transfers">{t("transfers")}</Link>}
            {user?.role === "admin" && <Link className="rounded-md px-3 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800" href="/admin">{t("admin")}</Link>}
          </nav>
          <div className="ml-auto flex items-center gap-2 text-sm">
            <button aria-label="language" onClick={() => setLang(lang === "es" ? "en" : "es")} className="rounded-md px-2 py-1 hover:bg-slate-100 dark:hover:bg-slate-800">{lang.toUpperCase()}</button>
            <button aria-label="theme" onClick={toggleDark} className="rounded-md px-2 py-1 hover:bg-slate-100 dark:hover:bg-slate-800">{dark ? "☀" : "☾"}</button>
            {user ? (<>
              <Link href="/account" className="hidden max-w-[10rem] truncate rounded-md px-2 py-1 hover:bg-slate-100 sm:block dark:hover:bg-slate-800">{user.email}</Link>
              <button onClick={logout} className="rounded-md border border-slate-300 px-3 py-1 dark:border-slate-700">{t("logout")}</button>
            </>) : <Link href="/login" className="rounded-md bg-brand px-3 py-1.5 text-white">{t("login")}</Link>}
          </div>
        </div>
        {user && <nav className="flex gap-1 overflow-x-auto px-4 pb-2 text-sm sm:hidden">
          <Link className="rounded-md px-3 py-1" href="/">{t("send")}</Link><Link className="rounded-md px-3 py-1" href="/transfers">{t("transfers")}</Link>
          <Link className="rounded-md px-3 py-1" href="/account">{t("account")}</Link>{user.role === "admin" && <Link className="rounded-md px-3 py-1" href="/admin">{t("admin")}</Link>}
        </nav>}
      </header>
      <main className={`mx-auto px-4 py-8 ${wide ? "max-w-5xl" : "max-w-2xl"}`}>{children}</main>
    </div>
  );
}

export const card = "rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900";
export const input = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-brand focus:ring-2 focus:ring-brand/30 dark:border-slate-700 dark:bg-slate-950";
export const btn = "rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:opacity-90 disabled:opacity-50";
export const btn2 = "rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium transition hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800";
