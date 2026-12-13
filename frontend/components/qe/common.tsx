"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  CircleDashed,
  Clock,
  FlaskConical,
  Info,
  Loader2,
  Minus,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ApiError, errorMessage } from "@/lib/api";
import { fmtDate, fmtMoney, fmtNum, fmtPct, relTime, toNum } from "@/lib/format";
import type { Freshness, Job } from "@/lib/types";
import { cn } from "@/lib/utils";

export function PageHeader({ title, description, actions, eyebrow }: { title: string; description?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="label-caps mb-1">{eyebrow}</div>}
        <h1 className="text-xl font-semibold tracking-tight text-foreground md:text-2xl">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className,
  bodyClassName,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cn("panel flex min-w-0 flex-col", className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b px-4 py-2.5">
          <div className="min-w-0">
            {title && <h2 className="truncate text-[13px] font-semibold tracking-tight">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted-foreground">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
        </header>
      )}
      <div className={cn("min-w-0 flex-1 p-4", bodyClassName)}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, hint, tone, className }: { label: string; value: ReactNode; sub?: ReactNode; hint?: string; tone?: "pos" | "neg" | "warn" | "accent"; className?: string }) {
  const body = (
    <div className={cn("rounded-md border bg-panel/60 px-3 py-2.5", className)}>
      <div className="label-caps flex items-center gap-1">
        {label}
        {hint && <Info className="size-3 opacity-60" aria-hidden />}
      </div>
      <div
        className={cn(
          "num mt-1 text-lg font-semibold leading-tight",
          tone === "pos" && "text-positive",
          tone === "neg" && "text-negative",
          tone === "warn" && "text-warning",
          tone === "accent" && "text-primary",
        )}
      >
        {value}
      </div>
      {sub && <div className="num mt-0.5 text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
  if (!hint) return body;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{body}</TooltipTrigger>
      <TooltipContent className="max-w-xs">{hint}</TooltipContent>
    </Tooltip>
  );
}

/** Signed value with an arrow glyph so direction is never conveyed by colour alone. */
export function Signed({ value, kind = "pct", currency = "USD", digits = 2, className }: { value: unknown; kind?: "pct" | "money" | "num"; currency?: string; digits?: number; className?: string }) {
  const n = toNum(value);
  if (n === null) return <span className={cn("num text-muted-foreground", className)}>—</span>;
  const Icon = n > 0 ? ArrowUpRight : n < 0 ? ArrowDownRight : Minus;
  const text = kind === "pct" ? fmtPct(n, digits, true) : kind === "money" ? `${n > 0 ? "+" : ""}${fmtMoney(n, currency, digits)}` : `${n > 0 ? "+" : ""}${fmtNum(n, digits)}`;
  return (
    <span className={cn("num inline-flex items-center gap-0.5", n > 0 ? "text-positive" : n < 0 ? "text-negative" : "text-muted-foreground", className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden />
      {text}
    </span>
  );
}

export function LoadingBlock({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  );
}

export function ErrorNote({ error, onRetry, title = "Something went wrong" }: { error: unknown; onRetry?: () => void; title?: string }) {
  const rid = error instanceof ApiError ? error.requestId : undefined;
  return (
    <Alert variant="destructive" className="border-destructive/40 bg-destructive/5">
      <AlertTriangle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p className="break-words">{errorMessage(error)}</p>
        <div className="mt-2 flex items-center gap-3">
          {onRetry && (
            <Button size="xs" variant="outline" onClick={onRetry}>
              <RefreshCw /> Retry
            </Button>
          )}
          {rid && <span className="font-mono text-[11px] opacity-70">request {rid}</span>}
        </div>
      </AlertDescription>
    </Alert>
  );
}

export function EmptyState({ icon, title, description, action, className }: { icon?: ReactNode; title: string; description?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 rounded-md border border-dashed px-6 py-10 text-center", className)}>
      <div className="text-muted-foreground">{icon ?? <CircleDashed className="size-6" />}</div>
      <div className="text-sm font-medium">{title}</div>
      {description && <div className="max-w-md text-xs text-muted-foreground">{description}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Renders loading / error / empty / data states for a query consistently. */
export function QueryView<T>({
  query,
  children,
  empty,
  isEmpty,
  rows,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
  empty?: ReactNode;
  isEmpty?: (data: T) => boolean;
  rows?: number;
}) {
  if (query.isLoading) return <LoadingBlock rows={rows} />;
  if (query.isError) return <ErrorNote error={query.error} onRetry={() => query.refetch()} />;
  if (query.data === undefined) return null;
  if (isEmpty?.(query.data) && empty) return <>{empty}</>;
  return <>{children(query.data)}</>;
}

export function SimulationBanner({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2 rounded-md border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-warning", className)} role="note">
      <FlaskConical className="size-4 shrink-0" aria-hidden />
      <span>
        <strong className="font-semibold">SIMULATION ONLY</strong> — virtual capital. No order is ever sent to a broker or exchange. Fills follow documented
        simulated rules using provider-delayed data.
      </span>
    </div>
  );
}

export function ResearchDisclaimer({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <div className={cn("flex items-start gap-2 rounded-md border border-violet/25 bg-violet/5 px-3 py-2 text-xs text-muted-foreground", className)} role="note">
      <ShieldAlert className="mt-0.5 size-4 shrink-0 text-violet" aria-hidden />
      <span>
        {children ??
          "Model outputs and analytics are uncertain research estimates based on historical data. They are not trade instructions, not guaranteed returns and not personalized investment advice."}
      </span>
    </div>
  );
}

export function FreshnessBadge({ freshness, compact }: { freshness?: Freshness | null; compact?: boolean }) {
  if (!freshness) return null;
  const stale = freshness.is_stale;
  const err = freshness.refresh_error || freshness.last_fetch_error;
  const label = stale ? "Stale" : "Current";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="outline" className={cn("num gap-1 font-normal", stale ? "border-warning/40 text-warning" : "border-positive/30 text-positive")}>
          {stale ? <Clock className="size-3" /> : <CheckCircle2 className="size-3" />}
          {label}
          {!compact && <span className="text-muted-foreground">· {freshness.provider} · close {fmtDate(freshness.last_session)}</span>}
        </Badge>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm text-xs">
        <div>Provider: {freshness.provider} ({freshness.provider_symbol})</div>
        <div>Last stored session: {fmtDate(freshness.last_session)} · exchange last completed: {fmtDate(freshness.last_completed_exchange_session)}</div>
        <div>Last fetch: {relTime(freshness.last_fetch_at)} ({freshness.last_fetch_status ?? "n/a"})</div>
        <div>Adjustment: {freshness.adjustment_policy}</div>
        {err && <div className="mt-1 text-negative">Provider error: {err}</div>}
        {stale && <div className="mt-1">Data shown is cached and may not include the latest session.</div>}
      </TooltipContent>
    </Tooltip>
  );
}

const STATUS_STYLE: Record<string, { cls: string; icon: ReactNode }> = {
  succeeded: { cls: "border-positive/30 text-positive", icon: <CheckCircle2 className="size-3" /> },
  ready: { cls: "border-positive/30 text-positive", icon: <CheckCircle2 className="size-3" /> },
  FILLED: { cls: "border-positive/30 text-positive", icon: <CheckCircle2 className="size-3" /> },
  ok: { cls: "border-positive/30 text-positive", icon: <CheckCircle2 className="size-3" /> },
  running: { cls: "border-primary/40 text-primary", icon: <Loader2 className="size-3 animate-spin" /> },
  queued: { cls: "border-primary/30 text-primary", icon: <Clock className="size-3" /> },
  PENDING: { cls: "border-primary/30 text-primary", icon: <Clock className="size-3" /> },
  failed: { cls: "border-negative/40 text-negative", icon: <XCircle className="size-3" /> },
  REJECTED: { cls: "border-negative/40 text-negative", icon: <XCircle className="size-3" /> },
  down: { cls: "border-negative/40 text-negative", icon: <XCircle className="size-3" /> },
  CANCELLED: { cls: "border-muted-foreground/30 text-muted-foreground", icon: <Minus className="size-3" /> },
  degraded: { cls: "border-warning/40 text-warning", icon: <AlertTriangle className="size-3" /> },
  disabled: { cls: "border-muted-foreground/30 text-muted-foreground", icon: <Minus className="size-3" /> },
  unknown: { cls: "border-muted-foreground/30 text-muted-foreground", icon: <CircleDashed className="size-3" /> },
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const s = STATUS_STYLE[status] ?? STATUS_STYLE.unknown;
  return (
    <Badge variant="outline" className={cn("gap-1 font-normal capitalize", s.cls)}>
      {s.icon}
      {label ?? status.toLowerCase()}
    </Badge>
  );
}

export function JobProgress({ job }: { job?: Job }) {
  if (!job) return null;
  return (
    <div className="space-y-1.5 rounded-md border bg-panel/60 p-3">
      <div className="flex items-center justify-between text-xs">
        <StatusBadge status={job.status} />
        <span className="num text-muted-foreground">{Math.round(job.progress * 100)}%</span>
      </div>
      <Progress value={job.progress * 100} className="h-1.5" />
      {job.message && <div className="text-xs text-muted-foreground">{job.message}</div>}
      {job.error && <div className="text-xs text-negative">{job.error}</div>}
    </div>
  );
}

export function KeyValues({ items, className }: { items: [ReactNode, ReactNode][]; className?: string }) {
  return (
    <dl className={cn("grid grid-cols-[minmax(110px,auto)_1fr] gap-x-4 gap-y-1.5 text-xs", className)}>
      {items.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="num min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function MetricGrid({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6", className)}>{children}</div>;
}
