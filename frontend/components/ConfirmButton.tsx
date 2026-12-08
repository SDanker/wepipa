"use client";

import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { errorKey, type Key } from "@/lib/i18n";
import { useApp } from "./AppProvider";
import { btn, btn2, card } from "./Shell";

export default function ConfirmButton({ label, title, description, confirmLabel = label, destructive = true, children, onClose, onConfirm }: {
  label: string;
  title: string;
  description?: string;
  confirmLabel?: string;
  destructive?: boolean;
  children?: ReactNode;
  onClose?: () => void;
  onConfirm: () => Promise<void>;
}) {
  const { t } = useApp();
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const running = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key>();

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await onConfirm();
      dialog.current?.close();
    } catch (cause) {
      setError(errorKey(cause));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className={btn2} onClick={() => { setError(undefined); dialog.current?.showModal(); }}>{label}</button>
      <dialog
        ref={dialog}
        className={`action-dialog ${card}`}
        aria-labelledby={`${id}-title`}
        aria-describedby={description ? `${id}-description` : undefined}
        onCancel={(event) => { if (running.current) event.preventDefault(); }}
        onClose={onClose}
      >
        <h2 id={`${id}-title`} className="text-xl font-semibold tracking-tight">{title}</h2>
        {description && <p id={`${id}-description`} className="muted mt-2 text-sm">{description}</p>}
        <form onSubmit={confirm}>
          {children}
          {error && <p role="alert" className="mt-3 text-sm text-red-700 dark:text-red-300">{t(error)}</p>}
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <button type="button" className={btn2} disabled={busy} onClick={() => dialog.current?.close()}>{t("cancel")}</button>
            <button type="submit" className={destructive ? "button button-danger" : btn} disabled={busy}>{busy ? t("loading") : confirmLabel}</button>
          </div>
        </form>
      </dialog>
    </>
  );
}
