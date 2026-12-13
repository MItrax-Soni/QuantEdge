"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, BarChart3, BrainCircuit, Clock, Wallet } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { useMarket } from "@/components/market-context";
import { TimeSeriesChart } from "@/components/qe/charts";
import {
  EmptyState,
  ErrorNote,
  LoadingBlock,
  PageHeader,
  Panel,
  ResearchDisclaimer,
  Signed,
  Stat,
  StatusBadge,
} from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtMoney, fmtNum, fmtPct, relTime } from "@/lib/format";
import type { InstrumentRow, MarketStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export interface MarketsOverview {
  market: "IN" | "US";
  currency: string;
  sessions: MarketStatus[];
  indices: InstrumentRow[];
  movers: {
    session: string | null;
    universe_size: number;
    instruments_with_current_data: number;
    basis: string;
    gainers: InstrumentRow[];
    losers: InstrumentRow[];
  };
}

interface WorkstationOverview {
  paper_accounts: { id: number; name: string; base_currency: string; equity: string; cash_balance: string; total_pnl: string; initial_capital: string }[];
  risk_alerts: { metric: string; message: string; source: string; value?: number; threshold?: number }[];
  recent_backtests: { id: number; name: string; status: string; currency: string; created_at: string; total_return: number | null; sharpe: number | null; max_drawdown: number | null }[];
  models: { id: number; name: string; status: string; target: string; horizon: number; is_promoted: boolean; model_type: string }[];
  activity: { action: string; entity_type: string | null; entity_id: number | null; created_at: string }[];
  jobs: { id: number; kind: string; status: string; message: string | null; error: string | null; created_at: string }[];
}

interface Watchlist {
  id: number;
  name: string;
  items: InstrumentRow[];
}

export function SessionCard({ s }: { s: MarketStatus }) {
  return (
    <div className="rounded-md border bg-panel/60 px-3 py-2.5">
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold">{s.exchange}</span>
        <Badge variant="outline" className={cn("gap-1 font-normal", s.is_open ? "border-positive/40 text-positive" : "text-muted-foreground")}>
          <span className={cn("size-1.5 rounded-full", s.is_open ? "bg-positive" : "bg-muted-foreground")} aria-hidden />
          {s.is_open ? "Open" : "Closed"}
        </Badge>
      </div>
      <div className="num mt-1 text-xs text-muted-foreground">
        {s.timezone} · local {s.local_time.slice(11, 16)}
      </div>
      <div className="num mt-0.5 text-xs text-muted-foreground">
        {s.is_open ? `Closes ${fmtDateTime(s.next_close_utc, s.timezone)}` : `Opens ${fmtDateTime(s.next_open_utc, s.timezone)}`}
      </div>
      <div className="num mt-0.5 text-[11px] text-muted-foreground">Last completed session {fmtDate(s.last_completed_session)}</div>
    </div>
  );
}

export function IndexTile({ row, currency }: { row: InstrumentRow; currency: string }) {
  const s = row.snapshot;
  return (
    <Link href={`/research/${row.instrument.id}`} className="block rounded-md border bg-panel/60 px-3 py-2.5 transition-colors hover:border-primary/40">
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-xs text-muted-foreground">{row.instrument.company_name}</span>
        {s.is_stale && (
          <Badge variant="outline" className="border-warning/40 px-1 py-0 text-[10px] text-warning">
            stale
          </Badge>
        )}
      </div>
      {s.has_data ? (
        <>
          <div className="num mt-1 text-lg font-semibold">{fmtNum(s.last_close, 2)}</div>
          <div className="flex items-center justify-between text-xs">
            <Signed value={s.change_pct} />
            <span className="num text-muted-foreground">{fmtDate(s.last_session)}</span>
          </div>
        </>
      ) : (
        <div className="mt-2 text-xs text-muted-foreground">No stored data yet — refresh market data.</div>
      )}
      <span className="sr-only">{currency}</span>
    </Link>
  );
}

export function MoversTable({ rows, currency }: { rows: InstrumentRow[]; currency: string }) {
  const router = useRouter();
  return (
    <DataTable
      rows={rows}
      rowKey={(r) => r.instrument.id}
      onRowClick={(r) => router.push(`/research/${r.instrument.id}`)}
      empty={<div className="py-4 text-center text-xs text-muted-foreground">None for this session.</div>}
      columns={[
        {
          key: "sym",
          header: "Symbol",
          cell: (r) => (
            <span className="flex items-center gap-1.5">
              <span className="font-mono font-semibold">{r.instrument.symbol}</span>
              <span className="text-[10px] text-muted-foreground">{r.instrument.exchange}</span>
            </span>
          ),
        },
        { key: "close", header: "Close", align: "right", cell: (r) => fmtMoney(r.snapshot.last_close, currency) },
        { key: "chg", header: "Change", align: "right", cell: (r) => <Signed value={r.snapshot.change_pct} /> },
      ]}
    />
  );
}

function PaperEquity({ accountId, currency }: { accountId: number; currency: string }) {
  const q = useQuery({
    queryKey: ["paper-performance", accountId],
    queryFn: () => api.get<{ points: { date: string; equity: number }[]; total_return: number | null }>("/paper/performance", { account_id: accountId }),
  });
  if (q.isLoading) return <LoadingBlock rows={4} />;
  if (q.isError) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />;
  const pts = q.data?.points ?? [];
  if (pts.length < 2)
    return <div className="py-8 text-center text-xs text-muted-foreground">Equity curve appears after the account has spanned at least two completed sessions.</div>;
  return <TimeSeriesChart height={200} lines={[{ name: `Equity (${currency})`, area: true, points: pts.map((p) => ({ time: p.date, value: p.equity })) }]} ariaLabel="Paper account equity curve" />;
}

const ACTION_LABEL: Record<string, string> = {
  "auth.register": "Account created",
  "auth.login": "Signed in",
  "user.update": "Settings updated",
  "strategy.create": "Strategy created",
  "strategy.new_version": "Strategy version saved",
  "strategy.delete": "Strategy deleted",
  "backtest.create": "Backtest started",
  "model.train": "Model training started",
  "paper.account.create": "Paper account created",
  "paper.order.submit": "Paper order submitted",
  "paper.order.cancel": "Paper order cancelled",
  "paper.order.rejected": "Paper order rejected",
  "paper.account.reset": "Paper account reset",
};

export function OverviewView() {
  const { market, currency } = useMarket();
  const mk = useQuery({ queryKey: ["markets-overview", market], queryFn: () => api.get<MarketsOverview>("/markets/overview", { market }) });
  const ov = useQuery({ queryKey: ["overview"], queryFn: () => api.get<WorkstationOverview>("/overview") });
  const wl = useQuery({ queryKey: ["watchlists"], queryFn: () => api.get<Watchlist[]>("/watchlists") });
  const acct = ov.data?.paper_accounts.find((a) => a.base_currency === currency) ?? ov.data?.paper_accounts[0];
  const wlItems = (wl.data?.flatMap((w) => w.items) ?? []).filter((r) => r.instrument.country === market);

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow={market === "IN" ? "India · NSE / BSE · INR" : "United States · NYSE / NASDAQ · USD"}
        title="Overview"
        description="Market sessions, benchmark indices, your research activity and simulated accounts. Prices are end-of-day bars from a delayed provider."
      />

      <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel title="Market sessions" subtitle="Exchange calendars (holidays and early closes included)">
          {mk.isLoading ? <LoadingBlock rows={2} /> : mk.isError ? <ErrorNote error={mk.error} onRetry={() => mk.refetch()} /> : (
            <div className="grid gap-2 sm:grid-cols-2">{mk.data!.sessions.map((s) => <SessionCard key={s.exchange} s={s} />)}</div>
          )}
        </Panel>
        <Panel title="Benchmark indices" subtitle="Last completed session close" actions={<Button asChild size="xs" variant="ghost"><Link href="/markets">Markets →</Link></Button>}>
          {mk.isLoading ? <LoadingBlock rows={2} /> : mk.isError ? <ErrorNote error={mk.error} /> : (
            <div className="grid grid-cols-2 gap-2 xl:grid-cols-3">{mk.data!.indices.map((r) => <IndexTile key={r.instrument.id} row={r} currency={currency} />)}</div>
          )}
        </Panel>
      </div>

      <div className="grid gap-3 xl:grid-cols-3">
        <Panel
          title="Watchlist snapshot"
          subtitle={`${market} instruments across your watchlists`}
          actions={<Button asChild size="xs" variant="ghost"><Link href="/watchlists">Manage →</Link></Button>}
        >
          {wl.isLoading ? <LoadingBlock /> : wl.isError ? <ErrorNote error={wl.error} /> : wlItems.length === 0 ? (
            <EmptyState title="No instruments tracked" description="Add instruments to a watchlist to see them here." action={<Button asChild size="sm" variant="outline"><Link href="/watchlists">Open watchlists</Link></Button>} />
          ) : (
            <MoversTable rows={wlItems.slice(0, 10)} currency={currency} />
          )}
        </Panel>
        <Panel title="Top movers" subtitle={mk.data?.movers.session ? `Session ${fmtDate(mk.data.movers.session)} · QuantEdge universe only` : "QuantEdge universe only"}>
          {mk.isLoading ? <LoadingBlock /> : mk.isError ? <ErrorNote error={mk.error} /> : mk.data!.movers.session === null ? (
            <EmptyState title="No current data" description="Refresh market data from the Markets page to compute movers." />
          ) : (
            <div className="space-y-3">
              <div>
                <div className="label-caps mb-1">Gainers</div>
                <MoversTable rows={mk.data!.movers.gainers} currency={currency} />
              </div>
              <div>
                <div className="label-caps mb-1">Losers</div>
                <MoversTable rows={mk.data!.movers.losers} currency={currency} />
              </div>
              <p className="text-[11px] text-muted-foreground">
                {mk.data!.movers.instruments_with_current_data}/{mk.data!.movers.universe_size} instruments current. {mk.data!.movers.basis}
              </p>
            </div>
          )}
        </Panel>
        <Panel
          title="Paper account"
          subtitle={acct ? `${acct.name} · simulation only` : "Simulation only"}
          actions={<Button asChild size="xs" variant="ghost"><Link href="/paper">Open →</Link></Button>}
        >
          {ov.isLoading ? <LoadingBlock /> : ov.isError ? <ErrorNote error={ov.error} /> : !acct ? (
            <EmptyState icon={<Wallet className="size-6" />} title="No paper account" description="Create a simulated account with virtual capital to practise execution rules." action={<Button asChild size="sm" variant="outline"><Link href="/paper">Create account</Link></Button>} />
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <Stat label="Equity" value={fmtMoney(acct.equity, acct.base_currency)} />
                <Stat label="Total P&L" value={<Signed value={acct.total_pnl} kind="money" currency={acct.base_currency} />} sub={fmtPct(Number(acct.total_pnl) / Number(acct.initial_capital), 2, true)} />
              </div>
              <PaperEquity accountId={acct.id} currency={acct.base_currency} />
            </div>
          )}
        </Panel>
      </div>

      <div className="grid gap-3 xl:grid-cols-3">
        <Panel title="Risk alerts" subtitle="Paper holdings vs your thresholds (Settings)">
          {ov.isLoading ? <LoadingBlock /> : ov.isError ? <ErrorNote error={ov.error} /> : ov.data!.risk_alerts.length === 0 ? (
            <div className="py-6 text-center text-xs text-muted-foreground">No thresholds breached by open paper positions.</div>
          ) : (
            <ul className="space-y-2">
              {ov.data!.risk_alerts.map((a, i) => (
                <li key={i} className="flex gap-2 rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-xs">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />
                  <div>
                    <div>{a.message}</div>
                    <div className="text-muted-foreground">{a.source}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Recent backtests" actions={<Button asChild size="xs" variant="ghost"><Link href="/backtests">All →</Link></Button>}>
          {ov.isLoading ? <LoadingBlock /> : ov.isError ? <ErrorNote error={ov.error} /> : ov.data!.recent_backtests.length === 0 ? (
            <EmptyState icon={<BarChart3 className="size-6" />} title="No backtests yet" action={<Button asChild size="sm" variant="outline"><Link href="/strategies">Build a strategy</Link></Button>} />
          ) : (
            <ul className="divide-y text-xs">
              {ov.data!.recent_backtests.map((b) => (
                <li key={b.id}>
                  <Link href={`/backtests/${b.id}`} className="flex items-center justify-between gap-2 py-2 hover:text-primary">
                    <span className="min-w-0 truncate">{b.name}</span>
                    {b.status === "succeeded" ? (
                      <span className="flex shrink-0 items-center gap-3">
                        <Signed value={b.total_return} />
                        <span className="num text-muted-foreground">SR {fmtNum(b.sharpe, 2)}</span>
                      </span>
                    ) : (
                      <StatusBadge status={b.status} />
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title="Models" actions={<Button asChild size="xs" variant="ghost"><Link href="/model-lab">Model Lab →</Link></Button>}>
          {ov.isLoading ? <LoadingBlock /> : ov.isError ? <ErrorNote error={ov.error} /> : ov.data!.models.length === 0 ? (
            <EmptyState icon={<BrainCircuit className="size-6" />} title="No models trained" action={<Button asChild size="sm" variant="outline"><Link href="/model-lab">Train a model</Link></Button>} />
          ) : (
            <ul className="divide-y text-xs">
              {ov.data!.models.map((m) => (
                <li key={m.id}>
                  <Link href={`/model-lab?model=${m.id}`} className="flex items-center justify-between gap-2 py-2 hover:text-primary">
                    <span className="min-w-0 truncate">{m.name}</span>
                    <span className="flex shrink-0 items-center gap-2">
                      {m.is_promoted ? (
                        <Badge variant="outline" className="border-positive/40 text-positive">promoted</Badge>
                      ) : m.status === "ready" ? (
                        <Badge variant="outline" className="text-muted-foreground">not promoted</Badge>
                      ) : (
                        <StatusBadge status={m.status} />
                      )}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel title="Recent activity" subtitle="Audit log of your actions">
        {ov.isLoading ? <LoadingBlock /> : ov.isError ? <ErrorNote error={ov.error} /> : ov.data!.activity.length === 0 ? (
          <div className="text-xs text-muted-foreground">No activity yet.</div>
        ) : (
          <ul className="grid gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2">
            {ov.data!.activity.map((a, i) => (
              <li key={i} className="flex items-center gap-2">
                <Clock className="size-3 text-muted-foreground" aria-hidden />
                <span>{ACTION_LABEL[a.action] ?? a.action}</span>
                {a.entity_id && <span className="font-mono text-muted-foreground">#{a.entity_id}</span>}
                <span className="ml-auto text-muted-foreground">{relTime(a.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <ResearchDisclaimer />
    </div>
  );
}
