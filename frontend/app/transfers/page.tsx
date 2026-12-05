"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import ConfirmButton from "@/components/ConfirmButton";
import { useApp } from "@/components/AppProvider";
import { btn2, card, input } from "@/components/Shell";
import { bytes, dateTime, duration, expLabel } from "@/lib/format";
import { errorKey, transferStatusKey, type Key } from "@/lib/i18n";

export default function Transfers() {
  const { t, user, ready, lang, config } = useApp();
  const [items, setItems] = useState<any[] | null>(null); const [msg, setMsg] = useState<Key>(); const [role, setRole] = useState<"sent" | "received">("sent");
  const load = useCallback(async () => { const j = await api(`/transfers?limit=100&role=${role}`); setItems(j.items); }, [role]);
  useEffect(() => { if (ready && user) load().catch(() => {}); }, [ready, user, load]);
  const tz = config?.timezone ?? "UTC"; const exps: number[] = config?.expiration?.allowed_seconds ?? [];
  if (!ready) return <p role="status">{t("loading")}</p>;
  if (!user) return <p className={card}>{t("loginRequired")}</p>;
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="page-title">{t("transfers")}</h1>
        <div className="segmented">{(["sent", "received"] as const).map((r) => (
          <button key={r} type="button" className="segment" aria-pressed={role === r} onClick={() => { if (role !== r) { setItems(null); setRole(r); } }}>{t(r)}</button>
        ))}</div>
      </div>
      {msg && <p className="mb-3 text-sm text-amber-600">{t(msg)}</p>}
      {items === null && <p role="status" className="muted">{t("loading")}</p>}
      {items?.length === 0 && <p className={`${card} muted panel-enter`}>{t(role === "sent" ? "noTransfers" : "none")}</p>}
      <div className="space-y-3">{items?.map((x) => {
        const status = transferStatusKey(x.status);
        return (
        <div key={x.id} className={`${card} panel-enter space-y-2`}>
          <div className="flex flex-wrap items-center justify-between gap-2"><b>{x.title || x.id.slice(0, 8)}</b>
            <span className={`rounded-full px-2 py-0.5 text-xs ${x.status === "active" ? "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300" : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"}`}>{status ? t(status) : x.status}</span></div>
          <p className="text-sm text-slate-500">{x.file_count} {t("files")} · {bytes(x.total_bytes)} · {t("downloads")}: {x.download_count}{x.max_downloads ? `/${x.max_downloads}` : ""} · {t("created")}: {dateTime(x.created_at, tz, lang)}
            {x.status === "active" && <> · {t("timeLeft")}: {duration(x.seconds_remaining, lang)}</>}</p>
          {role === "received" && x.public_url && <Link className={btn2} href={x.public_url} prefetch={false}>{t("download")}</Link>}
          {role === "sent" && x.status === "active" && <div className="flex flex-wrap gap-2">
            <button className={btn2} onClick={() => navigator.clipboard.writeText(x.public_url)}>{t("copy")}</button>
            <select className={`${input} !w-auto`} defaultValue="" onChange={async (e) => { if (!e.target.value) return; setMsg(undefined); try { const r = await api(`/transfers/${x.id}`, { method: "PATCH", body: { expires_in_seconds: Number(e.target.value) } }); if (r.expiration_clamped) setMsg("expirationClamped"); await load(); } catch (z) { setMsg(errorKey(z, "notFound")); } e.target.value = ""; }}>
              <option value="">{t("extend")}…</option>{exps.map((s) => <option key={s} value={s}>{expLabel(s, lang)}</option>)}</select>
            <ConfirmButton label={t("delete")} title={t("deleteTransfer")} description={t("deleteTransferHelp")} onConfirm={async () => { await api(`/transfers/${x.id}`, { method: "DELETE" }); await load(); }} /></div>}
        </div>);
      })}</div>
    </>
  );
}
