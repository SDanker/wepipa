import { createSHA256 } from "hash-wasm";
import { api } from "./api";
import { errorKey, type Key } from "./i18n";

export type Item = { file: File; path: string };
export type JobState = "preparing" | "uploading" | "paused" | "completing" | "done" | "error" | "cancelled";
export type Snapshot = {
  state: JobState; sent: number; total: number; speed: number; eta: number; error?: { key: Key; path?: string };
  result?: any; fileProgress: number[]; hashing?: number;
};
export type Meta = { title?: string; message?: string; sender_name?: string; sender_email?: string; recipient_email?: string;
  expires_in_seconds?: number; password?: string; max_downloads?: number; notify_on_download?: boolean };

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function sha256(file: File, signal: AbortSignal, onProgress: (f: number) => void): Promise<string> {
  const h = await createSHA256();
  h.init();
  const step = 8 * 1024 * 1024;
  for (let off = 0; off < file.size; off += step) {
    signal.throwIfAborted();
    const chunk = await file.slice(off, off + step).arrayBuffer();
    signal.throwIfAborted();
    h.update(new Uint8Array(chunk));
    onProgress(Math.min(1, (off + step) / file.size));
  }
  return h.digest("hex");
}

/** Carga fragmentada y reanudable: pausar/reanudar/cancelar, reintentos y velocidad/ETA. */
export class UploadJob {
  snap: Snapshot;
  private transfer: any = null;
  private token = "";
  private requests = new Set<XMLHttpRequest>();
  private cancellation = new AbortController();
  private preparation?: Promise<void>;
  private paused = false;
  private get cancelled() { return this.cancellation.signal.aborted; }
  private samples: { t: number; b: number }[] = [];
  private received: number[] = [];
  constructor(private items: Item[], private meta: Meta, private platform: string, private chunkSize: number,
              private onChange: (s: Snapshot) => void, private resume?: { id: string; token: string }) {
    const total = items.reduce((a, i) => a + i.file.size, 0);
    this.snap = { state: "preparing", sent: 0, total, speed: 0, eta: Infinity, fileProgress: items.map(() => 0) };
  }
  private emit(p: Partial<Snapshot> = {}) { this.snap = { ...this.snap, ...p }; this.onChange(this.snap); }
  get ids() { return this.transfer ? { id: this.transfer.id as string, token: this.token } : null; }

  async start() {
    try {
      this.preparation = this.prepare();
      await this.preparation;
      if (this.cancelled) return;
      this.received = this.transfer.files.map((f: any) => f.received_bytes);
      await this.run();
    } catch (e) { this.fail(e); }
  }

  private async prepare() {
    if (this.resume) {
      this.token = this.resume.token;
      this.transfer = await api(`/transfers/${this.resume.id}`, { headers: { "X-Manage-Token": this.token } });
      this.items = this.matchItems();
    } else {
      const files: any[] = [];
      for (let i = 0; i < this.items.length; i++) {
        const it = this.items[i];
        files.push({ name: it.file.name, size: it.file.size, relative_path: it.path, mime: it.file.type || undefined,
          sha256: await sha256(it.file, this.cancellation.signal, (f) => this.emit({ hashing: (i + f) / this.items.length })) });
      }
      this.cancellation.signal.throwIfAborted();
      this.emit({ hashing: undefined });
      const key = crypto.randomUUID();
      this.transfer = await api("/transfers", { method: "POST", headers: { "Idempotency-Key": key, "X-Client-Platform": this.platform }, body: { ...this.meta, files } });
      this.token = this.transfer.manage_token;
      try { localStorage.setItem(`upload:${this.transfer.id}`, JSON.stringify({ id: this.transfer.id, token: this.token, title: this.meta.title ?? null, total: this.snap.total, ts: Date.now() })); } catch {}
    }
  }

  private matchItems(): Item[] {
    return this.transfer.files.map((f: any) => {
      const it = this.items.find((i) => i.path === f.relative_path && i.file.size === f.size);
      if (!it) throw { code: "file_mismatch", path: f.relative_path };
      return it;
    });
  }

  private fail(cause: unknown) {
    if (this.cancelled) return;
    const key = errorKey(cause);
    const path = key === "fileMismatch" ? (cause as { path?: string }).path : undefined;
    this.emit({ state: "error", error: { key, path } });
  }

  private async run() {
    this.emit({ state: "uploading" });
    this.samples = [{ t: performance.now(), b: this.received.reduce((a, b) => a + b, 0) }];
    const files: any[] = this.transfer.files;
    // hasta 3 archivos en paralelo
    let next = 0;
    const worker = async () => {
      while (next < files.length && !this.cancelled) {
        const idx = next++;
        await this.uploadFile(idx, files[idx]);
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    while (this.paused && !this.cancelled) await sleep(200);
    if (this.cancelled) return;
    this.emit({ state: "completing" });
    const res = await api(`/transfers/${this.transfer.id}/complete`, { method: "POST", headers: { "X-Manage-Token": this.token } });
    if (this.cancelled) return;
    try { localStorage.removeItem(`upload:${this.transfer.id}`); } catch {}
    this.emit({ state: "done", result: { ...res, manage_token: this.token }, sent: this.snap.total, eta: 0 });
  }

  private async uploadFile(idx: number, f: any) {
    const file = this.items[idx].file;
    let offset = this.received[idx];
    let attempt = 0;
    while (offset < file.size && !this.cancelled) {
      while (this.paused && !this.cancelled) await sleep(200);
      if (this.cancelled) return;
      const end = Math.min(file.size, offset + this.chunkSize);
      try {
        await this.putChunk(idx, f.id, offset, file.slice(offset, end));
        offset = end; this.received[idx] = offset; attempt = 0;
      } catch (e: any) {
        if (this.cancelled) return;
        if (e?.aborted) continue;               // pausa: se reintenta el mismo fragmento
        if (e?.status === 409 && e.details?.expected_offset !== undefined) { offset = e.details.expected_offset; this.received[idx] = offset; continue; }
        if (e?.status && e.status < 500 && e.status !== 429 && e.status !== 0) throw e;   // errores definitivos
        if (++attempt > 8) throw { code: "network" };
        await sleep(Math.min(1000 * 2 ** attempt, 30000));
        try { const h = await fetch(`/api/v1/uploads/${f.id}`, { method: "HEAD", headers: { "X-Manage-Token": this.token } });
              const o = Number(h.headers.get("Upload-Offset")); if (h.ok && !isNaN(o)) { offset = o; this.received[idx] = o; } } catch {}
      }
    }
  }

  private putChunk(idx: number, fid: string, offset: number, blob: Blob): Promise<void> {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      this.requests.add(x);
      x.onloadend = () => this.requests.delete(x);
      x.open("PUT", `/api/v1/uploads/${fid}`);
      x.setRequestHeader("X-Manage-Token", this.token);
      x.setRequestHeader("Upload-Offset", String(offset));
      let last = 0;
      x.upload.onprogress = (ev) => { this.tick(idx, offset + ev.loaded, ev.loaded - last); last = ev.loaded; };
      x.onload = () => {
        if (x.status === 204) return resolve();
        let j: any = {}; try { j = JSON.parse(x.responseText); } catch {}
        reject({ status: x.status, code: j.error?.code, message: j.error?.message ?? `HTTP ${x.status}`, details: j.error?.details });
      };
      x.onerror = () => reject({ status: 0, code: "network", message: "network" });
      x.onabort = () => reject({ aborted: true });
      x.send(blob);
    });
  }

  private tick(idx: number, fileSent: number, _delta: number) {
    const fp = [...this.snap.fileProgress];
    fp[idx] = this.items[idx].file.size ? fileSent / this.items[idx].file.size : 1;
    const tmp = [...this.received]; tmp[idx] = Math.max(tmp[idx], fileSent);
    const sent = tmp.reduce((a, b) => a + b, 0);
    const now = performance.now();
    this.samples.push({ t: now, b: sent });
    this.samples = this.samples.filter((s) => now - s.t < 5000);
    const first = this.samples[0];
    const speed = now > first.t ? ((sent - first.b) / (now - first.t)) * 1000 : 0;
    this.emit({ sent, fileProgress: fp, speed, eta: speed > 0 ? (this.snap.total - sent) / speed : Infinity });
  }

  pause() {
    if (this.snap.state !== "uploading") return;
    this.paused = true;
    for (const request of this.requests) request.abort();
    this.emit({ state: "paused", speed: 0 });
  }
  resumeUpload() { if (this.snap.state !== "paused") return; this.paused = false; this.emit({ state: "uploading" }); }
  async cancel() {
    this.cancellation.abort();
    for (const request of this.requests) request.abort();
    // Si el POST ya salió, esperamos su respuesta para poder eliminar la reserva.
    try { await this.preparation; } catch {}
    if (this.transfer) {
      try { await api(`/transfers/${this.transfer.id}`, { method: "DELETE", headers: { "X-Manage-Token": this.token } }); }
      catch (error) {
        if ((error as { status?: number })?.status !== 404) {
          this.emit({ state: "error", error: { key: errorKey(error) } });
          return false;
        }
      }
      try { localStorage.removeItem(`upload:${this.transfer.id}`); } catch {}
    }
    this.emit({ state: "cancelled" });
    return true;
  }
}

/** Convierte drag&drop (incluye carpetas) en una lista de archivos con su ruta relativa. */
export async function readDrop(dt: DataTransfer): Promise<Item[]> {
  const out: Item[] = [];
  const walk = async (entry: any, prefix: string): Promise<void> => {
    if (entry.isFile) {
      const file: File = await new Promise((res, rej) => entry.file(res, rej));
      out.push({ file, path: prefix + file.name });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch: any[] = await new Promise((res, rej) => reader.readEntries(res, rej));
        if (!batch.length) break;
        for (const e of batch) await walk(e, `${prefix}${entry.name}/`);
      }
    }
  };
  const entries = Array.from(dt.items).map((i: any) => i.webkitGetAsEntry?.()).filter(Boolean);
  if (entries.length) { for (const e of entries) await walk(e, ""); }
  else for (const f of Array.from(dt.files)) out.push({ file: f, path: f.name });
  return out;
}
export const fromInput = (files: FileList): Item[] =>
  Array.from(files).map((f) => ({ file: f, path: (f as any).webkitRelativePath || f.name }));
