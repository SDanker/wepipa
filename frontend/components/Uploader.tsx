"use client";
import Link from "next/link";
import QRCode from "qrcode";
import { useEffect, useRef, useState } from "react";
import { useApp } from "./AppProvider";
import { btn, btn2, card, input } from "./Shell";
import { bytes, duration, expLabel } from "@/lib/format";
import { Item, JobState, Snapshot, UploadJob, fromInput, readDrop } from "@/lib/uploader";

function ShareResult({ r, onAgain }: { r: any; onAgain: () => void }) {
  const { t } = useApp();
  const [qr, setQr] = useState(""); const [copied, setCopied] = useState(false);
  useEffect(() => { QRCode.toDataURL(r.public_url, { margin: 1, width: 220 }).then(setQr); }, [r.public_url]);
  const text = encodeURIComponent(r.public_url);
  return (
    <div className={`${card} panel-enter space-y-4`}>
      <h2 className="text-lg font-semibold">✓ {t("done")}</h2>
      <div className="flex gap-2"><input readOnly value={r.public_url} className={input} onFocus={(e) => e.currentTarget.select()} />
        <button className={btn} onClick={async () => { await navigator.clipboard.writeText(r.public_url); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? t("copied") : t("copy")}</button></div>
      <div className="flex flex-wrap items-center gap-3">
        {qr && <img src={qr} alt={t("qr")} className="h-32 w-32 rounded-lg border border-slate-200 bg-white p-1" />}
        <div className="flex flex-wrap gap-2">
          <a className={btn2} target="_blank" rel="noreferrer" href={`https://wa.me/?text=${text}`}>{t("shareWhatsapp")}</a>
          <a className={btn2} target="_blank" rel="noreferrer" href={`https://t.me/share/url?url=${text}`}>{t("shareTelegram")}</a>
          <a className={btn2} href={`mailto:?subject=${encodeURIComponent(r.title ?? "")}&body=${text}`}>{t("shareEmail")}</a>
        </div>
      </div>
      <button className={btn2} onClick={onAgain}>{t("another")}</button>
    </div>
  );
}

export default function Uploader() {
  const { config, user, t, lang } = useApp();
  const [items, setItems] = useState<Item[]>([]);
  const [drag, setDrag] = useState(false);
  const [job, setJob] = useState<UploadJob | null>(null);
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>({ title: "", message: "", sender_name: "", recipient_email: "", password: "", max_downloads: "", notify: false, exp: 0 });
  const [pending, setPending] = useState<any[]>([]);
  const [resumeTarget, setResumeTarget] = useState<any>(null);
  const fileRef = useRef<HTMLInputElement>(null); const dirRef = useRef<HTMLInputElement>(null); const resumeRef = useRef<HTMLInputElement>(null);

  const canSend = !!user || config?.features?.guest_uploads;
  const limits = config?.limits; const exps: number[] = config?.expiration?.allowed_seconds ?? [];
  useEffect(() => { if (config && !f.exp) setF((x: any) => ({ ...x, exp: config.expiration.default_seconds })); }, [config]);
  useEffect(() => {
    try { setPending(Object.keys(localStorage).filter((k) => k.startsWith("upload:")).map((k) => JSON.parse(localStorage.getItem(k)!))); } catch {}
  }, [snap?.state]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (snap && ["uploading", "preparing", "paused"].includes(snap.state)) e.preventDefault(); };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [snap]);

  const total = items.reduce((a, i) => a + i.file.size, 0);
  const tooBig = limits && (total > limits.max_transfer_bytes || items.some((i) => i.file.size > limits.max_file_bytes));
  const add = (more: Item[]) => setItems((cur) => { const seen = new Set(cur.map((i) => i.path + i.file.size)); return [...cur, ...more.filter((m) => !seen.has(m.path + m.file.size))]; });

  function launch(its: Item[], resume?: { id: string; token: string }) {
    setErr("");
    const chunk = Math.min(limits.chunk_max_bytes, 32 * 1024 * 1024);
    const j = new UploadJob(its, resume ? {} : {
      title: f.title || undefined, message: f.message || undefined, sender_name: f.sender_name || undefined,
      sender_email: user?.email, recipient_email: f.recipient_email || undefined, expires_in_seconds: f.exp,
      password: f.password || undefined, max_downloads: f.max_downloads ? Number(f.max_downloads) : undefined, notify_on_download: f.notify,
    }, "web", chunk, setSnap, resume);
    setJob(j); setSnap(j.snap); j.start();
  }
  const reset = () => { setJob(null); setSnap(null); setItems([]); setErr(""); };

  if (!config) return <div className={card}><p role="status" className="muted">{t("loading")}</p></div>;
  if (snap?.state === "done") return <ShareResult r={snap.result} onAgain={reset} />;
  const busy = snap && !["error", "cancelled"].includes(snap.state);

  if (busy || snap?.state === "error") {
    const pct = snap!.total ? Math.round((snap!.sent / snap!.total) * 100) : 0;
    const label: Record<JobState, string> = { preparing: t("preparing"), uploading: t("uploading"), paused: t("paused"), completing: t("completing"), done: "", error: t("error"), cancelled: "" };
    return (
      <div key="progress" className={`${card} panel-enter space-y-4`}>
        <div className="flex items-center justify-between"><h2 className="font-semibold">{label[snap!.state]}{snap!.state === "uploading" && ` ${pct}%`}</h2>
          <span className="text-sm text-slate-500">{bytes(snap!.sent)} / {bytes(snap!.total)}</span></div>
        <div className="h-3 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" role="progressbar" aria-label={label[snap!.state]} aria-valuenow={pct}>
          <div className="h-full rounded-full bg-brand transition-[width] duration-300" style={{ width: `${snap!.state === "preparing" ? (snap!.hashing ?? 0) * 100 : pct}%` }} /></div>
        {snap!.state === "uploading" && <p className="text-sm text-slate-500">{t("speed")}: {bytes(snap!.speed)}/s · {duration(snap!.eta, lang)} {t("remaining")}</p>}
        {snap!.error && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">
          {t(snap!.error.key)}{snap!.error.path && <> <b>{snap!.error.path}</b></>}
        </p>}
        <ul className="max-h-48 space-y-1 overflow-auto text-sm">{items.map((i, n) => <li key={n} className="flex justify-between gap-2"><span className="truncate">{i.path}</span><span className="text-slate-500">{Math.round((snap!.fileProgress[n] ?? 0) * 100)}%</span></li>)}</ul>
        <div className="flex gap-2">
          {snap!.state === "uploading" && <button className={btn2} onClick={() => job!.pause()}>{t("pause")}</button>}
          {snap!.state === "paused" && <button className={btn} onClick={() => job!.resumeUpload()}>{t("resume")}</button>}
          {snap!.state === "error" && job?.ids && <button className={btn} onClick={() => launch(items, job.ids!)}>{t("resume")}</button>}
          <button className={btn2} onClick={async () => { if (await job?.cancel()) reset(); }}>{t("cancel")}</button>
        </div>
      </div>
    );
  }

  if (!canSend) return <div className={`${card} panel-enter text-center`}><p className="mb-4">{config.accepting_uploads ? t("loginRequired") : t("platformClosed")}</p><Link className={btn} href="/login">{t("login")}</Link></div>;
  if (!config.accepting_uploads) return <div className={card}>{t("platformClosed")}</div>;

  return (
    <div key="compose" className="panel-enter space-y-4">
      {pending.length > 0 && <div className={`${card} text-sm`}><b>{t("pendingUploads")}</b> — {t("resumeHint")}
        {pending.map((p) => <div key={p.id} className="mt-2 flex items-center justify-between gap-2"><span className="truncate">{p.title ?? p.id.slice(0, 8)} · {bytes(p.total)}</span>
          <span className="flex gap-2"><button className={btn2} onClick={() => { setResumeTarget(p); resumeRef.current?.click(); }}>{t("resume")}</button>
            <button className={btn2} onClick={() => { localStorage.removeItem(`upload:${p.id}`); setPending((x) => x.filter((y) => y.id !== p.id)); }}>{t("delete")}</button></span></div>)}
        <input ref={resumeRef} type="file" multiple hidden onChange={(e) => { if (e.target.files && resumeTarget) { const its = fromInput(e.target.files); setItems(its); launch(its, { id: resumeTarget.id, token: resumeTarget.token }); } e.target.value = ""; }} /></div>}
      <div className={card}>
        <div
          className="drop-zone text-center"
          data-dragging={drag}
          onDragOver={(event) => { event.preventDefault(); setDrag(true); }}
          onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDrag(false); }}
          onDrop={async (event) => { event.preventDefault(); setDrag(false); add(await readDrop(event.dataTransfer)); }}
        >
          <div className="upload-mark" aria-hidden="true">
            <svg width="27" height="27" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 16V4m-4 4 4-4 4 4M5 15v4a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-4" />
            </svg>
          </div>
          <h2 className="text-lg font-semibold tracking-tight">{t("dropHere")}</h2>
          <div className="mt-2 flex flex-wrap justify-center gap-2">
            <button type="button" className={btn} onClick={() => fileRef.current?.click()}>{t("chooseFiles")}</button>
            <button type="button" className={btn2} onClick={() => dirRef.current?.click()}>{t("chooseFolder")}</button>
          </div>
          <input ref={fileRef} type="file" multiple hidden onChange={(e) => { if (e.target.files) add(fromInput(e.target.files)); e.target.value = ""; }} />
          <input ref={dirRef} type="file" hidden {...({ webkitdirectory: "" } as any)} onChange={(e) => { if (e.target.files) add(fromInput(e.target.files)); e.target.value = ""; }} />
        </div>
        {limits && <p className="muted mt-4 text-center text-sm">{t("maxPerTransfer")} · {bytes(limits.max_transfer_bytes)}</p>}
      </div>
      {items.length > 0 && <div className={`${card} panel-enter space-y-4`}>
        <ul className="max-h-48 space-y-1 overflow-auto text-sm">{items.map((i, n) => <li key={n} className="flex justify-between gap-2"><span className="truncate">{i.path}</span>
          <span className="flex shrink-0 gap-2 text-slate-500">{bytes(i.file.size)}<button aria-label={t("remove")} onClick={() => setItems(items.filter((_, k) => k !== n))}>✕</button></span></li>)}</ul>
        <p className="text-sm text-slate-500">{items.length} {t("files")} · {t("total")}: {bytes(total)}{tooBig && <span className="ml-2 text-red-600">{t("tooBig")}</span>}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <input className={input} aria-label={t("title")} placeholder={t("title")} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <input className={input} aria-label={t("yourName")} placeholder={t("yourName")} value={f.sender_name} onChange={(e) => setF({ ...f, sender_name: e.target.value })} />
          <input className={`${input} sm:col-span-2`} type="email" aria-label={t("recipientEmail")} placeholder={t("recipientEmail")} value={f.recipient_email} onChange={(e) => setF({ ...f, recipient_email: e.target.value })} />
          <textarea className={`${input} sm:col-span-2`} rows={2} aria-label={t("message")} placeholder={t("message")} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} />
          <label className="text-sm">{t("expiresIn")}<select className={input} value={f.exp} onChange={(e) => setF({ ...f, exp: Number(e.target.value) })}>{exps.map((s) => <option key={s} value={s}>{expLabel(s, lang)}</option>)}</select></label>
          <label className="text-sm">{t("maxDownloads")}<input className={input} type="number" min={1} value={f.max_downloads} onChange={(e) => setF({ ...f, max_downloads: e.target.value })} /></label>
          <input className={input} type="password" autoComplete="new-password" aria-label={t("passwordOpt")} placeholder={t("passwordOpt")} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          {user && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.notify} onChange={(e) => setF({ ...f, notify: e.target.checked })} />{t("notifyDownload")}</label>}
        </div>
        {err && <p className="text-sm text-red-600">{err}</p>}
        <button className={`${btn} w-full py-3`} disabled={tooBig} onClick={() => launch(items)}>{t("transfer")}</button>
      </div>}
    </div>
  );
}
