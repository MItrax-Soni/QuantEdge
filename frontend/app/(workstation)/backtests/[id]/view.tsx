"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Printer, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { CHART, Legend, TimeSeriesChart } from "@/components/qe/charts";
import { ErrorNote, JobProgress, KeyValues, LoadingBlock, MetricGrid, PageHeader, Panel, ResearchDisclaimer, Signed, Stat, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, downloadUrl, errorMessage } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtInt, fmtMoney, fmtNum, fmtPct } from "@/lib/format";
import { useInstrumentMap, useJob } from "@/lib/hooks";
import type { BacktestRun, BacktestTrade, EquityPoint, RoundTrip } from "@/lib/types";

const METRIC_HINTS: Record<string, string> = {
  sharpe: "Mean excess daily return ÷ std, annualized with the measured sessions/year.",
  sortino: "Like Sharpe but penalizes only downside deviation.",
  calmar: "CAGR ÷ |max drawdown|.",
  turnover_annualized: "Traded notional ÷ 2 ÷ average equity, per year.",
  exposure_time: "Share of sessions with any position open.",
  profit_factor: "Gross profit ÷ gross loss over closed round trips.",
};

export function BacktestResultView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const run = useQuery({
    queryKey: ["backtest", id],
    queryFn: () => api.get<BacktestRun>(`/backtests/${id}`),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running") ? 2000 : false),
  });
  const done = run.data?.status === "succeeded";
  const curve = useQuery({
    queryKey: ["backtest-equity", id],
    enabled: done,
    queryFn: () => api.get<{ currency: string; points: EquityPoint[]; round_trips: RoundTrip[] }>(`/backtests/${id}/equity-curve`),
  });
  const trades = useQuery({ queryKey: ["backtest-trades", id], enabled: done, queryFn: () => api.get<BacktestTrade[]>(`/backtests/${id}/trades`, { limit: 500 }) });
  const job = useJob(run.data && !done ? run.data.job_id : null, () => qc.invalidateQueries({ queryKey: ["backtest", id] }));
  const imap = useInstrumentMap(run.data?.instrument_ids ?? []);
  const [confirmDel, setConfirmDel] = useState(false);
  const del = useMutation({
    mutationFn: () => api.del(`/backtests/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["backtests"] });
      toast.success("Backtest deleted");
      router.push("/backtests");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const lines = useMemo(() => {
    const pts = curve.data?.points ?? [];
    if (!pts.length) return null;
    const e0 = pts[0].equity;
    const firstBench = pts.find((p) => p.benchmark !== null)?.benchmark ?? null;
    return {
      growth: [
        { name: "Strategy", color: CHART.cyan, points: pts.map((p) => ({ time: p.date, value: p.equity / e0 - 1 })) },
        ...(firstBench ? [{ name: "Benchmark", color: CHART.slate, dashed: true, points: pts.map((p) => ({ time: p.date, value: p.benchmark === null ? null : p.benchmark / firstBench - 1 })) }] : []),
      ],
      dd: [
        { name: "Strategy DD", color: CHART.red, area: true, points: pts.map((p) => ({ time: p.date, value: p.drawdown })) },
        ...(firstBench ? [{ name: "Benchmark DD", color: CHART.slate, dashed: true, points: pts.map((p) => ({ time: p.date, value: p.benchmark_drawdown })) }] : []),
      ],
      exposure: [{ name: "Gross exposure", color: CHART.violet, area: true, points: pts.map((p) => ({ time: p.date, value: p.exposure })) }],
    };
  }, [curve.data]);

  if (run.isLoading) return <LoadingBlock rows={10} />;
  if (run.isError) return <ErrorNote error={run.error} onRetry={() => run.refetch()} />;
  const r = run.data!;
  const m = r.metrics ?? {};
  const b = r.benchmark_metrics;
  const ccy = r.currency;
  const sym = (iid: number) => imap.data?.[iid]?.symbol ?? `#${iid}`;
  const cfg = r.config;

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow={
          <span>
            Backtest #{r.id} · {r.config.strategy_type} v{r.config.strategy_version} · engine {r.engine_version ?? "—"}
          </span>
        }
        title={r.name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={r.status} />
            <span>
              {fmtDate(r.start_date)} → {fmtDate(r.end_date)} · {fmtMoney(r.initial_capital, ccy, 0)} · {r.instrument_ids.map(sym).join(", ")}
            </span>
          </span>
        }
        actions={
          <>
            {done && (
              <>
                <Button asChild size="sm" variant="outline">
                  <a href={downloadUrl(`/backtests/${r.id}/export.csv`)} download>
                    <Download /> Trades CSV
                  </a>
                </Button>
                <Button size="sm" variant="outline" onClick={() => window.print()}>
                  <Printer /> Print
                </Button>
              </>
            )}
            {r.strategy_id && (
              <Button asChild size="sm" variant="outline">
                <Link href={`/strategies?id=${r.strategy_id}`}>Strategy</Link>
              </Button>
            )}
            <Dialog open={confirmDel} onOpenChange={setConfirmDel}>
              <DialogTrigger asChild>
                <Button size="icon-sm" variant="ghost" aria-label="Delete backtest" disabled={!done && r.status !== "failed"}>
                  <Trash2 />
                </Button>
              </DialogTrigger>
              <DialogContent className="sm:max-w-sm">
                <DialogHeader>
                  <DialogTitle>Delete this backtest?</DialogTitle>
                  <DialogDescription>Its trades and equity curve are removed permanently.</DialogDescription>
                </DialogHeader>
                <DialogFooter>
                  <Button variant="outline" onClick={() => setConfirmDel(false)}>
                    Cancel
                  </Button>
                  <Button variant="destructive" onClick={() => del.mutate()} disabled={del.isPending}>
                    Delete
                  </Button>
                </DialogFooter>
              </DialogContent>
            </Dialog>
          </>
        }
      />
      {(r.status === "queued" || r.status === "running") && <JobProgress job={job.data} />}
      {r.status === "failed" && <ErrorNote error={new Error(r.error ?? "Backtest failed")} title="Backtest failed" />}
      {done && (
        <>
          <MetricGrid>
            <Stat label="Final equity" value={fmtMoney(m.final_equity, ccy, 0)} />
            <Stat label="Total return" value={<Signed value={m.total_return} />} sub={b?.total_return !== undefined ? `bench ${fmtPct(b.total_return)}` : undefined} />
            <Stat label="CAGR" value={<Signed value={m.cagr} />} sub={b?.cagr !== undefined ? `bench ${fmtPct(b.cagr)}` : undefined} />
            <Stat label="Sharpe" value={fmtNum(m.sharpe)} hint={METRIC_HINTS.sharpe} sub={b?.sharpe !== undefined ? `bench ${fmtNum(b.sharpe)}` : undefined} />
            <Stat label="Sortino" value={fmtNum(m.sortino)} hint={METRIC_HINTS.sortino} />
            <Stat label="Max drawdown" value={fmtPct(m.max_drawdown)} tone="neg" sub={b?.max_drawdown !== undefined ? `bench ${fmtPct(b.max_drawdown)}` : undefined} />
            <Stat label="Volatility (ann.)" value={fmtPct(m.annualized_volatility)} />
            <Stat label="Calmar" value={fmtNum(m.calmar)} hint={METRIC_HINTS.calmar} />
            <Stat label="Fills" value={fmtInt(m.trade_count)} sub={`${fmtInt(m.round_trips)} round trips`} />
            <Stat label="Win rate" value={fmtPct(m.win_rate, 1)} sub={`PF ${fmtNum(m.profit_factor)}`} hint={METRIC_HINTS.profit_factor} />
            <Stat label="Costs" value={fmtMoney((m.total_fees ?? 0) + (m.total_slippage ?? 0), ccy, 0)} sub={`fees ${fmtMoney(m.total_fees, ccy, 0)}`} />
            <Stat label="Exposure time" value={fmtPct(m.exposure_time, 1)} hint={METRIC_HINTS.exposure_time} sub={`turnover ${fmtNum(m.turnover_annualized)}×/yr`} />
          </MetricGrid>
          {b?.error && <p className="text-xs text-warning">Benchmark: {b.error}</p>}
          <Panel title="Growth of capital" subtitle={`Cumulative return · ${b?.symbol ? `benchmark ${b.symbol} (total-return adjusted)` : "no benchmark"}`} actions={<Legend items={[{ name: "Strategy", color: CHART.cyan }, ...(b?.symbol ? [{ name: b.symbol, color: CHART.slate, dashed: true }] : [])]} />}>
            {curve.isLoading ? <LoadingBlock rows={6} /> : curve.isError ? <ErrorNote error={curve.error} /> : lines && <TimeSeriesChart percent height={300} lines={lines.growth} ariaLabel="Strategy versus benchmark cumulative return" />}
          </Panel>
          <div className="grid gap-3 lg:grid-cols-2">
            <Panel title="Drawdown">{lines && <TimeSeriesChart percent height={200} lines={lines.dd} ariaLabel="Drawdown" />}</Panel>
            <Panel title="Gross exposure" subtitle="Invested fraction of equity">{lines && <TimeSeriesChart percent height={200} lines={lines.exposure} ariaLabel="Exposure" />}</Panel>
          </div>
          <Tabs defaultValue="trades">
            <TabsList>
              <TabsTrigger value="trades">Fills ({trades.data?.length ?? "…"})</TabsTrigger>
              <TabsTrigger value="rt">Round trips ({curve.data?.round_trips.length ?? "…"})</TabsTrigger>
              <TabsTrigger value="assumptions">Assumptions</TabsTrigger>
              <TabsTrigger value="data">Data &amp; reproducibility</TabsTrigger>
            </TabsList>
            <TabsContent value="trades" className="mt-3">
              {trades.isError ? <ErrorNote error={trades.error} /> : (
                <DataTable
                  rows={trades.data ?? []}
                  rowKey={(t) => t.id}
                  maxHeight={480}
                  columns={[
                    { key: "sym", header: "Symbol", cell: (t) => <span className="font-mono">{sym(t.instrument_id)}</span> },
                    { key: "side", header: "Side", cell: (t) => <Badge variant="outline" className={t.side === "BUY" ? "text-positive" : "text-negative"}>{t.side}</Badge> },
                    { key: "sig", header: "Signal", cell: (t) => fmtDate(t.signal_date) },
                    { key: "exec", header: "Executed", sort: (t) => t.executed_date, cell: (t) => fmtDate(t.executed_date) },
                    { key: "qty", header: "Qty", align: "right", cell: (t) => fmtInt(t.quantity) },
                    { key: "ref", header: "Open", align: "right", cell: (t) => fmtNum(t.reference_price) },
                    { key: "px", header: "Fill", align: "right", cell: (t) => fmtNum(t.execution_price) },
                    { key: "fees", header: "Fees", align: "right", cell: (t) => fmtNum(t.fees) },
                    { key: "slip", header: "Slippage", align: "right", cell: (t) => fmtNum(t.slippage_cost) },
                    { key: "pnl", header: "Realized", align: "right", sort: (t) => Number(t.realized_pnl ?? 0), cell: (t) => (t.realized_pnl === null ? "—" : <Signed value={t.realized_pnl} kind="money" currency={ccy} />) },
                    { key: "reason", header: "Reason", cell: (t) => <span className="text-muted-foreground">{t.reason ?? "—"}</span> },
                  ]}
                />
              )}
            </TabsContent>
            <TabsContent value="rt" className="mt-3">
              <DataTable
                rows={curve.data?.round_trips ?? []}
                rowKey={(_, i) => i}
                maxHeight={480}
                empty={<div className="py-6 text-center text-xs text-muted-foreground">No closed round trips.</div>}
                columns={[
                  { key: "sym", header: "Symbol", cell: (t) => <span className="font-mono">{sym(t.instrument_id)}</span> },
                  { key: "in", header: "Entry", cell: (t) => fmtDate(t.entry_date) },
                  { key: "out", header: "Exit", sort: (t) => t.exit_date, cell: (t) => fmtDate(t.exit_date) },
                  { key: "qty", header: "Qty", align: "right", cell: (t) => fmtInt(t.quantity) },
                  { key: "ep", header: "Avg cost", align: "right", cell: (t) => fmtNum(t.entry_price) },
                  { key: "xp", header: "Exit px", align: "right", cell: (t) => fmtNum(t.exit_price) },
                  { key: "pnl", header: "P&L", align: "right", sort: (t) => t.pnl, cell: (t) => <Signed value={t.pnl} kind="money" currency={ccy} /> },
                  { key: "ret", header: "Return", align: "right", sort: (t) => t.return, cell: (t) => <Signed value={t.return} /> },
                ]}
              />
            </TabsContent>
            <TabsContent value="assumptions" className="mt-3">
              <Panel title="Execution & accounting assumptions">
                <KeyValues items={Object.entries(r.assumptions ?? {}).map(([k, v]) => [k.replace(/_/g, " "), String(v ?? "—")])} />
                <div className="mt-4 label-caps">Frozen strategy configuration</div>
                <pre className="mt-1 overflow-x-auto rounded-md border bg-panel/60 p-3 font-mono text-[11px]">{JSON.stringify(cfg.strategy_config, null, 2)}</pre>
              </Panel>
            </TabsContent>
            <TabsContent value="data" className="mt-3">
              <Panel title="Data reference" subtitle="Re-running with identical inputs and these fingerprints reproduces the results">
                <DataTable
                  rows={(r.data_reference?.instruments ?? []) as Record<string, string | number | null>[]}
                  rowKey={(x) => String(x.instrument_id)}
                  columns={[
                    { key: "sym", header: "Symbol", cell: (x) => <span className="font-mono">{String(x.symbol)}</span> },
                    { key: "prov", header: "Provider", cell: (x) => `${x.provider} (${x.provider_symbol})` },
                    { key: "range", header: "Sessions", cell: (x) => `${fmtDate(x.first_session as string)} → ${fmtDate(x.last_session as string)}` },
                    { key: "bars", header: "Bars / expected", align: "right", cell: (x) => `${x.bars} / ${x.expected_calendar_sessions ?? "—"}` },
                    { key: "cov", header: "Coverage", align: "right", cell: (x) => fmtPct(x.coverage, 1) },
                    { key: "hash", header: "SHA-256", cell: (x) => <span className="font-mono text-[10px] text-muted-foreground">{String(x.sha256 ?? "").slice(0, 16)}…</span> },
                  ]}
                />
                <KeyValues
                  className="mt-3"
                  items={[
                    ["Warm-up data from", fmtDate(r.data_reference?.load_start)],
                    ["Open positions at end", Object.entries(r.data_reference?.open_positions_at_end ?? {}).map(([k, v]) => `${sym(Number(k))}: ${v}`).join(", ") || "none"],
                    ["Costs", `fee ${cfg.fee_bps} bps · min ${cfg.min_fee} · slippage ${cfg.slippage_bps} bps · rf ${fmtPct(cfg.rf_annual)}`],
                    ["Completed", fmtDateTime(r.completed_at)],
                  ]}
                />
              </Panel>
            </TabsContent>
          </Tabs>
          <ResearchDisclaimer>Backtests are hypothetical simulations on historical data with simplified execution. Past simulated performance does not indicate future results.</ResearchDisclaimer>
        </>
      )}
    </div>
  );
}
