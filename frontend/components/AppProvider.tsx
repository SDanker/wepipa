"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, refreshSession, setToken } from "@/lib/api";
import { defaultLanguage, dict, preferredLanguage, type Key, type Lang } from "@/lib/i18n";

export type User = { id: string; email: string; display_name: string | null; role: string; email_verified: boolean; totp_enabled: boolean };
type Ctx = {
  config: any; user: User | null; ready: boolean; lang: Lang; t: (k: Key) => string;
  dark: boolean; toggleDark: () => void; setSession: (j: { access_token?: string; user: User } | null) => void; logout: () => Promise<void>; reloadConfig: () => Promise<void>;
};
const C = createContext<Ctx>(null as any);
export const useApp = () => useContext(C);

function hexToRgb(hex: string): string {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return "37 99 235";
  const n = parseInt(m[1], 16); return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
}

export default function AppProvider({ children, initialLang }: { children: React.ReactNode; initialLang: Lang }) {
  const [config, setConfig] = useState<any>(null);
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [lang, setLang] = useState(initialLang);
  const [dark, setDark] = useState(false);

  const reloadConfig = useCallback(async () => { try { setConfig(await api("/config")); } catch {} }, []);
  useEffect(() => {
    const syncLanguage = () => {
      const locales = navigator.languages?.length ? navigator.languages : [navigator.language];
      setLang(preferredLanguage(locales) ?? defaultLanguage);
    };
    syncLanguage();
    window.addEventListener("languagechange", syncLanguage);
    return () => window.removeEventListener("languagechange", syncLanguage);
  }, []);
  useEffect(() => {
    try {
      const th = localStorage.getItem("theme");
      setDark(th ? th === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches);
    } catch {}
    (async () => {
      await reloadConfig();
      const j = await refreshSession();
      if (j?.user) setUser(j.user);
      setReady(true);
    })();
  }, [reloadConfig]);
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => {
    const b = config?.branding; if (!b) return;
    document.documentElement.style.setProperty("--brand", hexToRgb(b.primary_color));
    document.documentElement.style.setProperty("--accent", hexToRgb(b.accent_color));
    document.title = b.name;
  }, [config]);

  const value = useMemo<Ctx>(() => ({
    config, user, ready, lang, dark,
    t: (k) => dict[lang][k] ?? k,
    toggleDark: () => setDark((d) => { try { localStorage.setItem("theme", d ? "light" : "dark"); } catch {} return !d; }),
    setSession: (j) => {
      if (j === null) setToken(null);
      else if (j.access_token !== undefined) setToken(j.access_token);
      setUser(j?.user ?? null);
    },
    logout: async () => { try { await api("/auth/logout", { method: "POST" }); } catch {} setToken(null); setUser(null); },
    reloadConfig,
  }), [config, user, ready, lang, dark, reloadConfig]);
  return <C.Provider value={value}>{children}</C.Provider>;
}
