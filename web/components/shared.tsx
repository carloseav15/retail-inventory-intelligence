import { useRef } from "react";
import useSWR from "swr";
import {
  ArrowLeft,
  ArrowRight,
  X,
  ChevronDown,
  AlertCircle,
  LoaderCircle,
  Package,
} from "lucide-react";
import { ModalDialog } from "./ModalDialog";
export type Row = Record<string, string | number | null>;
export type Page<T = Row> = {
  records: T[];
  next_offset: number | null;
  total_matches?: number;
};
export type Store = { store_id: number; name: string };
export type View =
  | "Overview"
  | "Products"
  | "Orders"
  | "RFID sessions"
  | "Discrepancies"
  | "Search queue"
  | "Reports"
  | "Assistant"
  | "Access";
export type Context = {
  base: string;
  week: string;
  go: (v: View) => void;
  open: (sku: string) => void;
};
export type Metric =
  "new_lines" | "resolved_lines" | "short_units" | "over_units" | "gross_value";
export type Trend = { week_of: string } & Record<Metric, number>;
export type Score = Trend &
  Record<
    | "products"
    | "repeated_lines"
    | "baseline_lines"
    | "reversed_lines"
    | "search_lines"
    | "record_review_lines"
    | "recovered_units"
    | "book_change_lines"
    | "gross_units"
    | "short_value"
    | "over_value",
    number
  >;
export const fmt = (n: number) => n.toLocaleString("en-US");
export const usd = (n: number) =>
  n.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  });
export const day = (s: string, year = true) =>
  new Date(s + "T12:00:00").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    ...(year ? { year: "numeric" } : {}),
  });
export async function read<T>(path: string, options?: RequestInit): Promise<T> {
  const r = await fetch("/api/" + path, options);
  if (!r.ok) {
    const detail = await r.json().catch(() => null);
    throw Error(
      typeof detail?.detail === "string"
        ? detail.detail
        : "Request failed (" + r.status + ").",
    );
  }
  return r.json();
}
export function useData<T>(path: string | null) {
  return useSWR<T>(path, (url: string) => read<T>(url), {
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  });
}
export function State({ error, empty }: { error?: Error; empty?: string }) {
  return (
    <div className="notice" role="status">
      {error ? (
        <>
          <AlertCircle />
          {error.message}
        </>
      ) : empty ? (
        <>
          <Package />
          {empty}
        </>
      ) : (
        <>
          <LoaderCircle className="spin" />
          Loading…
        </>
      )}
    </div>
  );
}
export function Select({
  label,
  value,
  change,
  children,
  icon,
}: {
  label: string;
  value: string;
  change: (v: string) => void;
  children: React.ReactNode;
  icon?: React.ReactNode;
}) {
  return (
    <label className="select">
      {icon}
      <select
        aria-label={label}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        {children}
      </select>
      <ChevronDown size={15} />
    </label>
  );
}
export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  return (
    <ModalDialog
      dialogRef={ref}
      variant="wide"
      aria-label={title}
      onClose={close}
      closeOnBackdrop
    >
      <div className="dialog-content">
        <div className="row">
          <h2>{title}</h2>
          <button
            className="plain"
            aria-label="Close"
            onClick={() => ref.current?.close()}
          >
            <X />
          </button>
        </div>
        {children}
      </div>
    </ModalDialog>
  );
}
export function Pager({
  page,
  offset,
  set,
  limit = 10,
}: {
  page: Page;
  offset: number;
  set: (n: number) => void;
  limit?: number;
}) {
  return (
    <div className="row pager">
      <span>
        {page.records.length
          ? fmt(offset + 1) + "–" + fmt(offset + page.records.length)
          : "0"}
        {page.total_matches != null ? " of " + fmt(page.total_matches) : ""}
      </span>
      <div className="flex">
        <button
          aria-label="Previous page"
          disabled={!offset}
          onClick={() => set(Math.max(0, offset - limit))}
        >
          <ArrowLeft size={16} />
        </button>
        <button
          aria-label="Next page"
          disabled={page.next_offset == null}
          onClick={() => set(page.next_offset!)}
        >
          <ArrowRight size={16} />
        </button>
      </div>
    </div>
  );
}
export function Grid({
  headers,
  rows,
}: {
  headers: string[];
  rows: React.ReactNode[][];
}) {
  return rows.length ? (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((cell, k) => (
                <td data-label={headers[k]} key={k}>
                  {cell ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <State empty="No matching records." />
  );
}
export function SKU({ sku, open }: { sku: string; open: Context["open"] }) {
  return (
    <button className="link" onClick={() => open(sku)}>
      {sku}
    </button>
  );
}
