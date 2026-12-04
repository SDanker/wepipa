"use client";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/components/AppProvider";
import Shell, { btn2, card, input } from "@/components/Shell";
import { bytes, dateTime, duration, expLabel } from "@/lib/format";

export default function Transfers() {
  const { t, user, ready, lang, config } = useApp();
  const [items, setItems] = useState<any[] | null>(null); const [msg, setMsg] = useState(""); const [role, setRole] = useState<"sent" | "received">("sent");
  const load = useCallback(async () => { const j = await api(`/transfers?limit=100&role=${role}`); setItems(j.items); }, [role]);
  useEffect(() => { if (ready && user) load().catch(() => {}); }, [ready, user, load]);
  const label = (s: string) => ({ active: t("active"), uploading: t("uploadingS"), expired: t("expiredS"), deleted: t("deletedS"), cancelled: t("cancelledS"), abandoned: t("abandonedS") } as any)[s] ?? s;
  const tz = config?.timezone ?? "UTC"; const exps: number[] = config?.expiration?.allowed_seconds ?? [];
  if (ready && !user) return <Shell><p>{t("loginRequired")}</p></Shell>;
  return (
    <Shell wide>
      <div className="mb-4 flex items-center gap-3"><h1 className="text-xl font-semibold">{t("transfers")}</h1>{(["sent", "received"] as const).map((r) => <button key={r} onClick={() => { setItems(null); setRole(r); }} className={`rounded-lg px-3 py-1 text-sm ${role === r ? "bg-brand text-white" : "hover:bg-slate-200 dark:hover:bg-slate-800"}`}>{t(r)}</button>)}</div>
      {msg && <p className="mb-3 text-sm text-amber-600">{msg}</p>}
      {items && items.length === 0 && <p className="text-slate-500">{t("noTransfers")}</p>}
      <div className="space-y-3">{items?.map((x) => (
        <div key={x.id} className={`${card} space-y-2`}>
          <div className="flex flex-wrap items-center justify-between gap-2"><b>{x.title || x.id.slice(0, 8)}</b>
            <span className={`rounded-full px-2 py-0.5 text-xs ${x.status === "active" ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300" : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"}`}>{label(x.status)}</span></div>
          <p className="text-sm text-slate-500">{x.file_count} {t("files")} · {bytes(x.total_bytes)} · {t("downloads")}: {x.download_count}{x.max_downloads ? `/${x.max_downloads}` : ""} · {t("created")}: {dateTime(x.created_at, tz, lang)}
            {x.status === "active" && <> · {t("timeLeft")}: {duration(x.seconds_remaining, lang)}</>}</p>
          {role === "received" && x.public_url && <a className={btn2} href={x.public_url}>{t("download")}</a>}
          {role === "sent" && x.status === "active" && <div className="flex flex-wrap gap-2">
            <button className={btn2} onClick={() => navigator.clipboard.writeText(x.public_url)}>{t("copy")}</button>
            <select className={`${input} !w-auto`} defaultValue="" onChange={async (e) => { if (!e.target.value) return; try { const r = await api(`/transfers/${x.id}`, { method: "PATCH", body: { expires_in_seconds: Number(e.target.value) } }); if (r.expiration_clamped) setMsg("30 d máx."); await load(); } catch (z: any) { setMsg(z.message); } e.target.value = ""; }}>
              <option value="">{t("extend")}…</option>{exps.map((s) => <option key={s} value={s}>{expLabel(s, lang)}</option>)}</select>
            <button className={btn2} onClick={async () => { if (confirm(t("confirm"))) { await api(`/transfers/${x.id}`, { method: "DELETE" }); await load(); } }}>{t("delete")}</button></div>}
        </div>))}</div>
    </Shell>
  );
}
