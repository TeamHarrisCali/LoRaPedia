import { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "react-router-dom";
import { Icon } from "./icons";

type Variant = "primary" | "secondary" | "danger" | "ghost";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-amber text-amber-on font-semibold hover:brightness-110 disabled:border disabled:border-line disabled:bg-raised disabled:font-normal disabled:text-muted disabled:hover:brightness-100",
  secondary: "border border-line bg-raised hover:border-muted",
  danger: "border border-danger text-danger hover:bg-danger/10",
  ghost: "text-muted hover:text-ink hover:bg-raised",
};

export function Button({ variant = "secondary", busy, icon, children, className = "", ...rest }:
  { variant?: Variant; busy?: boolean; icon?: string } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button {...rest} disabled={rest.disabled || busy}
      className={`inline-flex items-center justify-center gap-2 rounded-md px-3 py-1.5 text-sm transition disabled:cursor-not-allowed disabled:opacity-60 ${VARIANTS[variant]} ${className}`}>
      {busy ? <Spinner /> : icon ? <Icon name={icon} size={16} /> : null}
      {children}
    </button>
  );
}

export function Spinner() {
  return <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" role="status" aria-label="Working" />;
}

/** A section of a page: a rule and a heading, no box. `panel` (a bordered box) is for things that are objects: a selected node, a result, a warning. */
export function Card({ children, className = "", as: Tag = "section", variant }: { children: ReactNode; className?: string; as?: "section" | "div" | "li"; variant?: "section" | "panel" }) {
  const panel = (variant ?? (Tag === "section" ? "section" : "panel")) === "panel";
  return <Tag className={panel ? `rounded-md border border-line bg-surface/90 p-4 ${className}` : `section-rule border-t border-line pt-4 ${className}`}>{children}</Tag>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold">{title}</h1>
        {subtitle && <p className="mt-0.5 max-w-2xl text-sm text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function SectionTitle({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-3">
      <h2 className="font-sans text-base font-semibold tracking-normal">{children}</h2>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export const Help = ({ children }: { children: ReactNode }) => <p className="mt-1 text-xs text-muted">{children}</p>;

export function Field({ label, help, children, htmlFor }: { label: string; help?: ReactNode; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="mb-4">
      <label htmlFor={htmlFor} className="mb-1 block text-sm font-medium">{label}</label>
      {children}
      {help && <Help>{help}</Help>}
    </div>
  );
}

export function Toggle({ checked, onChange, label, help, id, disabled = false }: { checked: boolean; onChange: (v: boolean) => void; label: string; help?: ReactNode; id?: string; disabled?: boolean }) {
  return (
    <div className="mb-4">
      <label className={`flex items-center gap-3 ${disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer"}`}>
        <input id={id} type="checkbox" role="switch" checked={checked && !disabled} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="h-5 w-5" />
        <span className="text-sm font-medium">{label}</span>
      </label>
      {help && <Help>{help}</Help>}
    </div>
  );
}

export function Progress({ value, max = 100, label, tone = "amber" }: { value: number; max?: number; label: string; tone?: "amber" | "teal" }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} className="h-2.5 w-full overflow-hidden rounded-full bg-line">
      <div className={`h-full rounded-full transition-[width] duration-300 ${tone === "teal" ? "bg-teal" : "bg-amber"}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Badge({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "teal" | "amber" | "danger" }) {
  const t = { muted: "text-muted border-line", teal: "text-teal border-teal/50", amber: "text-amber-text border-amber/50", danger: "text-danger border-danger/50" }[tone];
  return <span className={`inline-flex items-center whitespace-nowrap rounded-sm border px-1.5 py-px font-mono text-[11px] uppercase tracking-wide ${t}`}>{children}</span>;
}

/** Status dot. Colour is never the only signal: the label is always available to screen readers. */
export function Dot({ tone, label, className = "" }: { tone: "teal" | "amber" | "danger" | "muted"; label: string; className?: string }) {
  const bg = { teal: "bg-teal", amber: "bg-amber", danger: "bg-danger", muted: "bg-muted" }[tone];
  return <span role="img" aria-label={label} title={label} className={`inline-block h-2.5 w-2.5 rounded-full ${bg} ${className}`} />;
}

export function Check({ done, size = 18 }: { done: boolean; size?: number }) {
  return done
    ? <span className="inline-flex items-center justify-center rounded-full bg-teal text-bg" style={{ width: size, height: size }} aria-label="Done"><Icon name="check" size={size - 6} strokeWidth={3} /></span>
    : <span className="inline-block rounded-full border border-line" style={{ width: size, height: size }} aria-hidden="true" />;
}

/** Nothing to show yet: one plain line, and what to do about it. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="py-3 text-sm">
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 max-w-prose text-muted">{children}</div>}
    </div>
  );
}

/** A row of labelled figures, like the readout on a piece of test equipment: label above, value in mono, thin rules between. */
export function Readout({ items }: { items: { label: string; value: ReactNode; note?: ReactNode; to?: string }[] }) {
  return (
    <dl className="mb-6 flex flex-wrap border-y border-line">
      {items.map((i) => {
        const body = (
          <>
            <dt className="text-xs text-muted">{i.label}</dt>
            <dd className="mt-0.5 truncate font-mono text-base tabular-nums">{i.value}</dd>
            {i.note && <dd className="truncate text-xs text-muted">{i.note}</dd>}
          </>
        );
        const cell = "min-w-[8.5rem] flex-1 border-r border-line px-3 py-2 last:border-r-0";
        return i.to ? <Link key={i.label} to={i.to} className={`${cell} block hover:bg-raised`}>{body}</Link> : <div key={i.label} className={cell}>{body}</div>;
      })}
    </dl>
  );
}
