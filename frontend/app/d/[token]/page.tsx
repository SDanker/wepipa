"use client";
import { use, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useApp } from "@/components/AppProvider";
import { btn, btn2, card, input } from "@/components/Shell";
import { bytes, dateTime, duration } from "@/lib/format";
import { errorKey, reportReasons, type Key } from "@/lib/i18n";

export default function DownloadPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const { t, lang, config } = useApp();
  const [info, setInfo] = useState<any>(null); const [err, setErr] = useState<Key>(); const [pw, setPw] = useState(""); const [dl, setDl] = useState(""); const [left, setLeft] = useState(0);
  const [perr, setPerr] = useState<Key>(); const [rep, setRep] = useState<any>(null); const [repMsg, setRepMsg] = useState<Key>();

  const load = async (d = dl) => {
    try { const j = await api(`/d/${token}`, { headers: d ? { "X-Download-Token": d } : {} }); setInfo(j); setLeft(j.seconds_remaining); setErr(undefined); }
    catch (e) { setErr(errorKey(e, "notFound")); }
  };
  useEffect(() => { load(); }, [token]);
  useEffect(() => { const i = setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000); return () => clearInterval(i); }, []);

  async function unlock(e: React.FormEvent) {
    e.preventDefault(); setPerr(undefined);
    try { const j = await api(`/d/${token}/unlock`, { method: "POST", body: { password: pw } }); setDl(j.download_token); await load(j.download_token); }
    catch (x) { setPerr(errorKey(x, "notFound")); }
  }
  const q = dl ? `?dl=${encodeURIComponent(dl)}` : "";
  const tz = config?.timezone ?? "UTC";
  return (
    <>
      {err ? <div className={`${card} text-center`}><p className="text-lg">{t(err)}</p></div> : !info ? <p role="status">{t("loading")}</p> : info.password_required ? (
        <form onSubmit={unlock} className={`${card} panel-enter mx-auto max-w-sm space-y-3`}>
          <h1 className="text-lg font-semibold">{t("passwordRequired")}</h1>
          <input className={input} type="password" autoFocus placeholder={t("password")} value={pw} onChange={(e) => setPw(e.target.value)} />
          {perr && <p className="text-sm text-red-600" role="alert">{t(perr)}</p>}
          <button className={`${btn} w-full`}>{t("unlock")}</button>
        </form>
      ) : (
        <div className={`${card} panel-enter space-y-4`}>
          <div><h1 className="page-title">{info.title || t("transfers")}</h1>
            {info.sender_name && <p className="text-sm text-slate-500">{t("from")}: {info.sender_name}</p>}
            {info.message && <p className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-100 p-3 text-sm dark:bg-slate-800">{info.message}</p>}</div>
          <p className="text-sm text-slate-500">{t("timeLeft")}: <b>{duration(left, lang)}</b> · {t("expiresAt")}: {dateTime(info.expires_at, tz, lang)}
            {info.downloads_remaining !== null && ` · ${info.downloads_remaining} ${t("downloadsLeft")}`}</p>
          <ul className="divide-y divide-slate-200 dark:divide-slate-800">
            {info.files.map((f: any) => <li key={f.id} className="flex items-center justify-between gap-3 py-2 text-sm">
              <span className="truncate">{f.relative_path}</span>
              <span className="flex shrink-0 items-center gap-3"><span className="text-slate-500">{bytes(f.size)}</span>
                <a className={btn2} href={`/api/v1/d/${token}/files/${f.id}${q}`} download>{t("download")}</a></span></li>)}
          </ul>
          <div className="flex items-center justify-between"><span className="text-sm text-slate-500">{t("total")}: {bytes(info.total_bytes)}</span>
            {info.files.length > 1 && <a className={btn} href={`/api/v1/d/${token}/zip${q}`}>{t("downloadAll")}</a>}</div>
          <a className="block text-center text-sm text-slate-500 underline sm:hidden" href={`transferapp://d?server=${encodeURIComponent(typeof window !== "undefined" ? window.location.origin : "")}&token=${encodeURIComponent(token)}`}>{t("openInApp")}</a>
          <div className="border-t border-slate-200 pt-3 text-sm dark:border-slate-800">
            {!rep ? <button className="text-slate-500 underline" onClick={() => setRep({ reason: "illegal", details: "" })}>{t("report")}</button> : repMsg === "reportSent" ? <p className="text-green-600">{t(repMsg)}</p> : (
              <form className="panel-enter space-y-2" onSubmit={async (e) => { e.preventDefault(); try { await api(`/d/${token}/report`, { method: "POST", body: rep }); setRepMsg("reportSent"); } catch (x) { setRepMsg(errorKey(x, "notFound")); } }}>
                <select className={input} aria-label={t("reason")} value={rep.reason} onChange={(e) => setRep({ ...rep, reason: e.target.value })}>{reportReasons.map((r) => <option key={r} value={r}>{t(r)}</option>)}</select>
                <textarea className={input} rows={2} placeholder={t("details")} value={rep.details} onChange={(e) => setRep({ ...rep, details: e.target.value })} />
                {repMsg && <p className="text-red-600" role="alert">{t(repMsg)}</p>}
                <button className={btn2}>{t("sendReport")}</button></form>)}</div>
        </div>
      )}
    </>
  );
}
