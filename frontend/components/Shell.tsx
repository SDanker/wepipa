"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { Key } from "@/lib/i18n";
import { useApp } from "./AppProvider";

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { config, user, t, dark, toggleDark, logout } = useApp();
  const branding = config?.branding;
  const home = path === "/";
  const wide = home || path === "/transfers" || path === "/admin";
  const links: { href: string; label: Key }[] = [{ href: "/", label: "send" }];
  if (user) links.push({ href: "/transfers", label: "transfers" }, { href: "/account", label: "account" });
  if (user?.role === "admin") links.push({ href: "/admin", label: "admin" });

  return (
    <div className="app-shell" style={branding?.background_url ? {
      backgroundImage: `linear-gradient(rgb(12 20 38 / .35), rgb(12 20 38 / .55)), url(${JSON.stringify(branding.background_url)})`,
      backgroundSize: "cover",
      backgroundPosition: "center",
    } : undefined}>
      <header className="app-header">
        <div className="app-header-inner">
          <Link href="/" className="brand-link">
            <img src={branding?.logo_url || "/transfer-logo.svg"} alt="" className="h-9 w-auto max-w-20 shrink-0 object-contain" />
            <span className="truncate">{branding?.name ?? "Transfer"}</span>
          </Link>
          <nav className="app-nav" aria-label={t("mainNav")}>
            {links.map(({ href, label }) => (
              <Link key={href} href={href} className="nav-link" aria-current={path === href ? "page" : undefined}>{t(label)}</Link>
            ))}
          </nav>
          <div className="app-actions">
            <button type="button" aria-label={t(dark ? "lightTheme" : "darkTheme")} onClick={toggleDark} className="header-control">
              <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                {dark ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5" /></>
                  : <path d="M20.8 15a8.7 8.7 0 0 1-11.7-11.7A9 9 0 1 0 20.8 15Z" />}
              </svg>
            </button>
            {user
              ? <button type="button" onClick={logout} className={btn2}>{t("logout")}</button>
              : <Link href="/login" aria-current={path === "/login" ? "page" : undefined} className={btn}>{t("login")}</Link>}
          </div>
        </div>
      </header>
      <main className={`app-main ${wide ? "app-main-wide" : ""} ${home ? "app-main-home" : ""}`}>{children}</main>
    </div>
  );
}

export const card = "surface";
export const input = "field";
export const btn = "button button-primary";
export const btn2 = "button button-secondary";
