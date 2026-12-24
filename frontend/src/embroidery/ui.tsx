import type { ReactNode } from "react";
import { ApiError } from "./api";
import type { Dict } from "./i18n";

/** The product name is deliberately not translated. */
export const APP_NAME = "Stitch Studio";

/** Errors are stored untranslated so switching language re-translates them. */
export interface AppError {
  code: string;
  message: string;
}

export function toAppError(e: unknown): AppError {
  if (e instanceof ApiError) return { code: e.code, message: e.message };
  return { code: "unknown", message: (e as Error)?.message ?? String(e) };
}

export function errorText(t: Dict, err: AppError): string {
  return t.errors[err.code] ?? t.img.errors[err.code] ?? err.message;
}

export function Button({
  children,
  onClick,
  disabled,
  variant = "plain",
  title,
  className = "",
}: {
  children: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  variant?: "plain" | "primary" | "danger";
  title?: string;
  className?: string;
}) {
  const styles = {
    plain: "bg-white border border-stone-300 hover:bg-stone-50 text-stone-700",
    primary: "bg-rose-700 hover:bg-rose-800 text-white border border-rose-700",
    danger: "bg-white border border-stone-300 hover:bg-red-50 hover:text-red-700 text-stone-500",
  }[variant];
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      onClick={onClick}
      disabled={disabled}
      className={`rounded-lg px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${styles} ${className}`}
    >
      {children}
    </button>
  );
}

export function Section({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-stone-500">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

export function ErrorBar({ text, onClose, closeLabel }: { text: string; onClose: () => void; closeLabel: string }) {
  return (
    <div className="flex items-center justify-between bg-red-50 px-4 py-2 text-sm text-red-700">
      <span>{text}</span>
      <button onClick={onClose} className="font-bold" title={closeLabel} aria-label={closeLabel}>
        ×
      </button>
    </div>
  );
}
