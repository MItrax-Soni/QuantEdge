"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, Loader2, Play } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { EmptyState, ErrorNote, JobProgress, LoadingBlock, PageHeader, Panel, Signed, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentMultiPicker, InstrumentPicker } from "@/components/qe/instrument-picker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, fmtMoney, fmtNum, fmtPct, isoDaysAgo, relTime, todayIso } from "@/lib/format";
import { useJob } from "@/lib/hooks";
import type { Accepted, BacktestRun, Instrument, Strategy } from "@/lib/types";

function Field({ label, children, hint, htmlFor }: { label: string; children: React.ReactNode; hint?: string; htmlFor?: string }) {
  return (
    <div className="space-y-1">
      <Label htmlFor={htmlFor} className="text-xs">
        {label}
      </Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function BacktestsView() {
  const { market } = useMarket();
  // Remount per market so currency-specific defaults and selections reset cleanly.
  return <BacktestsInner key={market} />;
}

function BacktestsInner() {
  const { market, currency } = useMarket();
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: () => api.get<Strategy[]>("/strategies", { limit: 100 }) });
  const runs = useQuery({
    queryKey: ["backtests"],
    queryFn: () => api.get<BacktestRun[]>("/backtests", { limit: 100 }),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2500 : false),
  });
  const [pickedStrategy, setStrategyId] = useState<string>(params.get("strategy") ?? "");
  const strategyId = pickedStrategy || (strategies.data?.[0] ? String(strategies.data[0].id) : "");
  const preInstrument = params.get("instrument");
  const preset = useQuery({
    queryKey: ["instrument-batch", preInstrument],
    enabled: Boolean(preInstrument),
    queryFn: () => api.get<Instrument[]>("/instruments/batch", { ids: preInstrument! }),
  });
  const [chosen, setInstruments] = useState<Instrument[] | null>(null);
  const instruments = chosen ?? (preset.data ?? []).filter((i) => i.country === market && i.asset_type !== "index");
  const [benchmark, setBenchmark] = useState<Instrument | null>(null);
  const [start, setStart] = useState(isoDaysAgo(365 * 5));
  const [end, setEnd] = useState(todayIso());
  const [capital, setCapital] = useState(market === "IN" ? 1_000_000 : 100_000);
  const [feeBps, setFeeBps] = useState(5);
  const [minFee, setMinFee] = useState(0);
  const [slipBps, setSlipBps] = useState(5);
  const [rf, setRf] = useState(0);
  const [name, setName] = useState("");
  const [jobId, setJobId] = useState<number | null>(null);
  const [runId, setRunId] = useState<number | null>(null);


  const job = useJob(jobId, (j) => {
    qc.invalidateQueries({ queryKey: ["backtests"] });
    if (j.status === "succeeded" && runId) {
      toast.success("Backtest complete");
      router.push(`/backtests/${runId}`);
    } else if (j.status === "failed") toast.error(j.error ?? "Backtest failed");
  });
  const run = useMutation({
    mutationFn: () =>
      api.post<Accepted>("/backtests/run", {
        strategy_id: Number(strategyId),
        instrument_ids: instruments.map((i) => i.id),
        start_date: start,
        end_date: end,
        initial_capital: capital,
        currency,
        benchmark_instrument_id: benchmark?.id ?? null,
        fee_bps: feeBps,
        min_fee: minFee,
        slippage_bps: slipBps,
        rf_annual: rf,
        name: name.trim() || null,
      }),
    onSuccess: (a) => {
      setRunId(a.entity_id);
      setJobId(a.job_id);
      qc.invalidateQueries({ queryKey: ["backtests"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const mixed = new Set(instruments.map((i) => i.currency)).size > 1;
  const running = job.data && (job.data.status === "queued" || job.data.status === "running");
  const canRun = Boolean(strategyId) && instruments.length > 0 && !mixed && start < end && capital > 0 && !run.isPending && !running;

  return (
    <div className="space-y-4">
      <PageHeader title="Backtesting" description="Event-driven daily simulation of a saved strategy version with explicit costs, next-open execution and benchmark comparison. Results are reproducible from the stored configuration and data fingerprints." />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <Panel title="Configure run" subtitle={`${market} · ${currency}`}>
          {strategies.data?.length === 0 ? (
            <EmptyState title="No strategies" description="Create a strategy in the Strategy Lab first." action={<Button asChild size="sm"><Link href="/strategies">Strategy Lab</Link></Button>} />
          ) : (
            <form
              className="space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                if (canRun) run.mutate();
              }}
            >
              <Field label="Strategy (latest saved version)" htmlFor="bt-strategy">
                <Select value={strategyId} onValueChange={setStrategyId}>
                  <SelectTrigger id="bt-strategy" className="h-8 w-full">
                    <SelectValue placeholder="Select strategy" />
                  </SelectTrigger>
                  <SelectContent>
                    {strategies.data?.map((s) => (
                      <SelectItem key={s.id} value={String(s.id)}>
                        {s.name} · v{s.version}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Instruments (up to 10, one currency)">
                <InstrumentMultiPicker value={instruments} onChange={setInstruments} market={market} max={10} />
                {mixed && <p className="text-[11px] text-negative">Instruments must share one currency (no FX conversion).</p>}
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Start" htmlFor="bt-start">
                  <Input id="bt-start" type="date" className="h-8" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
                </Field>
                <Field label="End" htmlFor="bt-end">
                  <Input id="bt-end" type="date" className="h-8" value={end} min={start} max={todayIso()} onChange={(e) => setEnd(e.target.value)} />
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label={`Initial capital (${currency})`} htmlFor="bt-capital">
                  <Input id="bt-capital" type="number" className="num h-8" min={1} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
                </Field>
                <Field label="Benchmark" hint={benchmark ? undefined : "Default: market index"}>
                  <InstrumentPicker value={benchmark} onChange={setBenchmark} market={market} includeIndices assetType="index" placeholder="Default index" />
                </Field>
              </div>
              <div className="grid grid-cols-4 gap-2">
                <Field label="Fee bps" htmlFor="bt-fee">
                  <Input id="bt-fee" type="number" className="num h-8" min={0} max={500} step={0.5} value={feeBps} onChange={(e) => setFeeBps(Number(e.target.value))} />
                </Field>
                <Field label={`Min fee`} htmlFor="bt-min-fee">
                  <Input id="bt-min-fee" type="number" className="num h-8" min={0} step={1} value={minFee} onChange={(e) => setMinFee(Number(e.target.value))} />
                </Field>
                <Field label="Slippage bps" htmlFor="bt-slippage">
                  <Input id="bt-slippage" type="number" className="num h-8" min={0} max={500} step={0.5} value={slipBps} onChange={(e) => setSlipBps(Number(e.target.value))} />
                </Field>
                <Field label="Rf (annual)" htmlFor="bt-rf">
                  <Input id="bt-rf" type="number" className="num h-8" min={-0.05} max={0.5} step={0.005} value={rf} onChange={(e) => setRf(Number(e.target.value))} />
                </Field>
              </div>
              <Field label="Run name (optional)" htmlFor="bt-name">
                <Input id="bt-name" className="h-8" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <div className="flex gap-2 rounded-md border bg-panel/60 p-2.5 text-[11px] text-muted-foreground">
                <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                <span>
                  Signals use information up to the close of session t; fills occur at the open of t+1 with {slipBps} bps adverse slippage and fees of max({minFee}, {feeBps} bps × notional). Prices are total-return adjusted. Whole shares, long-only, no leverage. The universe is user-selected from currently listed symbols (survivorship bias).
                </span>
              </div>
              <Button type="submit" className="w-full" disabled={!canRun}>
                {run.isPending || running ? <Loader2 className="animate-spin" /> : <Play />} Run backtest
              </Button>
              {job.data && <JobProgress job={job.data} />}
            </form>
          )}
        </Panel>
        <Panel title="Runs" subtitle="Your backtest history">
          {runs.isLoading ? <LoadingBlock rows={6} /> : runs.isError ? <ErrorNote error={runs.error} onRetry={() => runs.refetch()} /> : (
            <DataTable
              rows={runs.data!}
              rowKey={(r) => r.id}
              onRowClick={(r) => router.push(`/backtests/${r.id}`)}
              maxHeight={640}
              empty={<EmptyState title="No backtests yet" description="Configure a run on the left." />}
              columns={[
                { key: "name", header: "Run", sort: (r) => r.name, cell: (r) => <span className="block max-w-60 truncate">{r.name}</span> },
                { key: "status", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                { key: "period", header: "Period", cell: (r) => <span className="num text-muted-foreground">{fmtDate(r.start_date)} → {fmtDate(r.end_date)}</span> },
                { key: "cap", header: "Capital", align: "right", cell: (r) => fmtMoney(r.initial_capital, r.currency, 0) },
                { key: "ret", header: "Total ret.", align: "right", sort: (r) => r.metrics?.total_return ?? null, cell: (r) => <Signed value={r.metrics?.total_return} /> },
                { key: "cagr", header: "CAGR", align: "right", sort: (r) => r.metrics?.cagr ?? null, cell: (r) => fmtPct(r.metrics?.cagr) },
                { key: "sharpe", header: "Sharpe", align: "right", sort: (r) => r.metrics?.sharpe ?? null, cell: (r) => fmtNum(r.metrics?.sharpe) },
                { key: "mdd", header: "Max DD", align: "right", sort: (r) => r.metrics?.max_drawdown ?? null, cell: (r) => <span className="text-negative">{fmtPct(r.metrics?.max_drawdown)}</span> },
                { key: "when", header: "Created", align: "right", sort: (r) => r.created_at, cell: (r) => <span className="text-muted-foreground">{relTime(r.created_at)}</span> },
              ]}
              initialSort={{ key: "when", dir: "desc" }}
            />
          )}
        </Panel>
      </div>
    </div>
  );
}
