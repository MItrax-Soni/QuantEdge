"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2, ShieldAlert } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { CHART, CorrelationHeatmap, Legend, TimeSeriesChart } from "@/components/qe/charts";
import { EmptyState, ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel, ResearchDisclaimer, Stat } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentMultiPicker } from "@/components/qe/instrument-picker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime, fmtMoney, fmtNum, fmtPct } from "@/lib/format";
import type { Instrument, PaperAccount, Portfolio } from "@/lib/types";
import { cn } from "@/lib/utils";

interface RiskResult {
  assumptions: Record<string, unknown> & { currency: string; lookback_sessions: number; window: { start: string; end: string } };
  portfolio_value: number | null;
  var: { historical: number | null; parametric_normal: number | null; parametric_student_t: number | null; student_t_df: number | null; historical_amount: number | null; parametric_normal_amount: number | null };
  cvar: { historical: number | null; parametric_normal: number | null; parametric_student_t: number | null; historical_amount: number | null };
  volatility: { annualized: number | null; daily: number | null };
  drawdown: { max: number | null; current: number | null; duration_sessions: number | null };
  beta: { symbol?: string; beta?: number | null; alpha_annualized?: number | null; correlation?: number | null; error?: string };
  concentration: { hhi: number | null; effective_n: number | null; max_weight: number | null };
  exposure: { gross: number; net: number; long: number; short: number; note: string };
  sector_exposure: { sector: string; weight: number }[];
  assets: { instrument_id: number; symbol: string; weight: number; annualized_volatility: number | null; historical_var: number | null; risk_contribution: number | null }[];
  correlation: { symbols: string[]; matrix: (number | null)[][] };
  series: { dates: string[]; portfolio_return: (number | null)[]; rolling_vol_20: (number | null)[]; rolling_vol_60: (number | null)[]; drawdown: (number | null)[] };
  return_histogram: { lo: number; hi: number; count: number; beyond_var: boolean }[];
  alerts: { metric: string; value: number; threshold: number; message: string }[];
  thresholds: Record<string, number>;
  source: { type: string; id?: number; name?: string; note?: string };
  generated_at: string;
}

const tooltipStyle = { background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 6, fontSize: 11 };

export function RiskView() {
  const { market } = useMarket();
  return <RiskInner key={market} />;
}

function RiskInner() {
  const { market } = useMarket();
  const params = useSearchParams();
  const preset = params.get("portfolio") ? "portfolio" : params.get("account") ? "paper" : "paper";
  const [source, setSource] = useState<"paper" | "portfolio" | "weights">(preset);
  const [pickedAccount, setAccountId] = useState<string>(params.get("account") ?? "");
  const [pickedPortfolio, setPortfolioId] = useState<string>(params.get("portfolio") ?? "");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [rawWeights, setWeights] = useState<Record<number, number>>({});
  const [confidence, setConfidence] = useState("0.95");
  const [horizon, setHorizon] = useState("1");
  const [lookback, setLookback] = useState(730);
  const accounts = useQuery({ queryKey: ["paper-accounts"], queryFn: () => api.get<PaperAccount[]>("/paper/accounts") });
  const portfolios = useQuery({ queryKey: ["portfolios"], queryFn: () => api.get<Portfolio[]>("/portfolios") });
  const accountId = pickedAccount || (accounts.data?.[0] ? String(accounts.data[0].id) : "");
  const portfolioId = pickedPortfolio || (portfolios.data?.[0] ? String(portfolios.data[0].id) : "");
  // Unedited assets default to an equal share; edited weights are kept as typed.
  const weights: Record<number, number> = Object.fromEntries(instruments.map((i) => [i.id, rawWeights[i.id] ?? 1 / instruments.length]));

  const wsum = Object.values(weights).reduce((a, b) => a + b, 0);
  const run = useMutation({
    mutationFn: () => {
      const base = { confidence: Number(confidence), horizon: Number(horizon), lookback_days: lookback };
      if (source === "paper") return api.post<RiskResult>("/risk/analyze", { ...base, paper_account_id: Number(accountId) });
      if (source === "portfolio") return api.post<RiskResult>("/risk/analyze", { ...base, portfolio_id: Number(portfolioId) });
      const norm = Object.fromEntries(Object.entries(weights).map(([k, v]) => [k, v / wsum]));
      return api.post<RiskResult>("/risk/analyze", { ...base, weights: norm });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  // Auto-run when arriving with a preselected portfolio.
  const autoPortfolio = params.get("portfolio");
  useEffect(() => {
    if (autoPortfolio && portfolios.data) run.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoPortfolio, portfolios.data]);
  const r = run.data;
  const ccy = r?.assumptions.currency;
  const pts = (vals: (number | null)[]) => (r?.series.dates ?? []).map((d, i) => ({ time: d, value: vals[i] }));
  const canRun = source === "paper" ? Boolean(accountId) : source === "portfolio" ? Boolean(portfolioId) : instruments.length > 0 && wsum > 0 && new Set(instruments.map((i) => i.currency)).size === 1;

  return (
    <div className="space-y-4">
      <PageHeader title="Risk Analytics" description="Value-at-Risk, expected shortfall, volatility, drawdown, beta and concentration for a paper account, a saved portfolio or custom weights. All measures are historical estimates with stated assumptions." />
      <Panel title="Scope">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            run.mutate();
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="rk-source" className="text-xs">Source</Label>
            <Select value={source} onValueChange={(v) => setSource(v as typeof source)}>
              <SelectTrigger id="rk-source" className="h-8 w-44">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="paper">Paper account holdings</SelectItem>
                <SelectItem value="portfolio">Saved portfolio</SelectItem>
                <SelectItem value="weights">Custom weights</SelectItem>
              </SelectContent>
            </Select>
          </div>
          {source === "paper" && (
            <div className="space-y-1">
              <Label htmlFor="risk-paper-account" className="text-xs">Paper account</Label>
              <Select value={accountId} onValueChange={setAccountId}>
                <SelectTrigger id="risk-paper-account" className="h-8 w-56">
                  <SelectValue placeholder={accounts.data?.length === 0 ? "No accounts" : "Select"} />
                </SelectTrigger>
                <SelectContent>
                  {accounts.data?.map((a) => (
                    <SelectItem key={a.id} value={String(a.id)}>
                      {a.name} · {a.base_currency}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          {source === "portfolio" && (
            <div className="space-y-1">
              <Label htmlFor="risk-portfolio" className="text-xs">Portfolio</Label>
              <Select value={portfolioId} onValueChange={setPortfolioId}>
                <SelectTrigger id="risk-portfolio" className="h-8 w-56">
                  <SelectValue placeholder={portfolios.data?.length === 0 ? "No portfolios" : "Select"} />
                </SelectTrigger>
                <SelectContent>
                  {portfolios.data?.map((p) => (
                    <SelectItem key={p.id} value={String(p.id)}>
                      {p.name} · {p.base_currency}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <div className="space-y-1">
            <Label htmlFor="risk-confidence" className="text-xs">Confidence</Label>
            <Select value={confidence} onValueChange={setConfidence}>
              <SelectTrigger id="risk-confidence" className="h-8 w-24">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {["0.9", "0.95", "0.975", "0.99"].map((c) => (
                  <SelectItem key={c} value={c}>
                    {fmtPct(Number(c), 1)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="risk-horizon-sessions" className="text-xs">Horizon (sessions)</Label>
            <Select value={horizon} onValueChange={setHorizon}>
              <SelectTrigger id="risk-horizon-sessions" className="h-8 w-24">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {["1", "5", "10", "20"].map((h) => (
                  <SelectItem key={h} value={h}>
                    {h}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="risk-lookback-days" className="text-xs">Lookback (days)</Label>
            <Input id="risk-lookback-days" type="number" className="num h-8 w-28" min={120} max={3650} value={lookback} onChange={(e) => setLookback(Number(e.target.value))} />
          </div>
          <Button type="submit" disabled={!canRun || run.isPending}>
            {run.isPending ? <Loader2 className="animate-spin" /> : <ShieldAlert />} Analyze
          </Button>
        </form>
        {source === "weights" && (
          <div className="mt-3 space-y-2">
            <InstrumentMultiPicker value={instruments} onChange={(v) => setInstruments(v.filter((i) => i.asset_type !== "index"))} market={market} max={25} />
            {instruments.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {instruments.map((i) => (
                  <label key={i.id} className="flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs">
                    <span className="font-mono">{i.symbol}</span>
                    <Input type="number" className="num h-6 w-20 text-xs" min={0} step={0.01} value={weights[i.id] ?? 0} onChange={(e) => setWeights({ ...weights, [i.id]: Math.max(0, Number(e.target.value)) })} aria-label={`${i.symbol} weight`} />
                  </label>
                ))}
                <span className="self-center text-[11px] text-muted-foreground">Sum {fmtNum(wsum, 2)} — normalized to 100% before analysis.</span>
              </div>
            )}
          </div>
        )}
      </Panel>
      {run.isError && <ErrorNote error={run.error} title="Risk analysis failed" />}
      {!r && !run.isPending && !run.isError && <EmptyState icon={<ShieldAlert className="size-6" />} title="Choose a scope and run the analysis" />}
      {run.isPending && <LoadingBlock rows={8} />}
      {r && (
        <>
          <div className="text-xs text-muted-foreground">
            {r.source.name ? `${r.source.name} · ` : ""}
            {r.source.note ? `${r.source.note} · ` : ""}
            {r.assumptions.lookback_sessions} sessions ({r.assumptions.window.start} → {r.assumptions.window.end}) · generated {fmtDateTime(r.generated_at)}
          </div>
          {r.alerts.length > 0 ? (
            <div className="space-y-1.5">
              {r.alerts.map((a) => (
                <div key={a.metric} className="flex items-center gap-2 rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-xs">
                  <AlertTriangle className="size-3.5 text-warning" aria-hidden /> {a.message}
                </div>
              ))}
            </div>
          ) : (
            <div className="flex items-center gap-2 rounded-md border border-positive/25 bg-positive/5 px-3 py-2 text-xs">
              <CheckCircle2 className="size-3.5 text-positive" aria-hidden /> No configured thresholds breached.
            </div>
          )}
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
            <Stat label={`VaR ${fmtPct(Number(confidence), 1)} · ${horizon}d (hist.)`} value={fmtPct(r.var.historical)} tone="warn" sub={r.var.historical_amount !== null ? fmtMoney(r.var.historical_amount, ccy, 0) : "loss fraction"} hint="Loss not exceeded with the given confidence over the horizon, from the empirical return distribution. Not the maximum possible loss." />
            <Stat label="CVaR / ES (hist.)" value={fmtPct(r.cvar.historical)} tone="neg" sub={r.cvar.historical_amount !== null ? fmtMoney(r.cvar.historical_amount, ccy, 0) : "mean tail loss"} hint="Average loss in the tail beyond VaR." />
            <Stat label="Volatility (ann.)" value={fmtPct(r.volatility.annualized)} sub={`daily ${fmtPct(r.volatility.daily)}`} />
            <Stat label="Max drawdown" value={fmtPct(r.drawdown.max)} tone="neg" sub={`current ${fmtPct(r.drawdown.current)} · ${r.drawdown.duration_sessions ?? "—"} sessions`} />
            <Stat label={`Beta${r.beta.symbol ? ` vs ${r.beta.symbol}` : ""}`} value={fmtNum(r.beta.beta)} sub={r.beta.error ?? `ρ ${fmtNum(r.beta.correlation)} · α ${fmtPct(r.beta.alpha_annualized, 1)}`} />
            <Stat label="Concentration" value={`HHI ${fmtNum(r.concentration.hhi, 3)}`} sub={`eff. N ${fmtNum(r.concentration.effective_n, 1)} · max ${fmtPct(r.concentration.max_weight, 0)}`} />
          </div>
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
            <Panel title="VaR / CVaR by method" subtitle="Positive numbers are loss fractions of portfolio value">
              <DataTable
                rows={[
                  { m: "Historical", v: r.var.historical, c: r.cvar.historical },
                  { m: "Parametric normal", v: r.var.parametric_normal, c: r.cvar.parametric_normal },
                  { m: `Student-t (ν ≈ ${fmtNum(r.var.student_t_df, 1)})`, v: r.var.parametric_student_t, c: r.cvar.parametric_student_t },
                ]}
                rowKey={(x) => x.m}
                columns={[
                  { key: "m", header: "Method", cell: (x) => x.m },
                  { key: "v", header: "VaR", align: "right", cell: (x) => fmtPct(x.v) },
                  { key: "c", header: "CVaR", align: "right", cell: (x) => fmtPct(x.c) },
                ]}
              />
              <p className="mt-2 text-[11px] text-muted-foreground">{String(r.assumptions.var_note ?? "")} Parametric scaling: {String(r.assumptions.parametric_scaling ?? "")}.</p>
            </Panel>
            <Panel title="Daily return distribution" subtitle="Bars at or beyond historical 1-day VaR are highlighted">
              <div className="h-56">
                <ResponsiveContainer>
                  <BarChart data={r.return_histogram.map((b) => ({ ...b, mid: (b.lo + b.hi) / 2 }))} margin={{ top: 4, right: 8, bottom: 4, left: 0 }}>
                    <CartesianGrid stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="mid" tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => `${(v * 100).toFixed(1)}%`} />
                    <YAxis tick={{ fill: CHART.text, fontSize: 10 }} />
                    <RTooltip contentStyle={tooltipStyle} labelFormatter={(v) => `${(Number(v) * 100).toFixed(2)}%`} />
                    <Bar dataKey="count">
                      {r.return_histogram.map((b, i) => (
                        <Cell key={i} fill={b.beyond_var ? CHART.red : CHART.cyan} fillOpacity={b.beyond_var ? 0.85 : 0.55} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            <Panel title="Rolling volatility" actions={<Legend items={[{ name: "20d", color: CHART.pink }, { name: "60d", color: CHART.violet }]} />}>
              <TimeSeriesChart percent height={220} lines={[{ name: "20d", color: CHART.pink, points: pts(r.series.rolling_vol_20) }, { name: "60d", color: CHART.violet, points: pts(r.series.rolling_vol_60) }]} ariaLabel="Rolling volatility" />
            </Panel>
            <Panel title="Drawdown">
              <TimeSeriesChart percent height={220} lines={[{ name: "Drawdown", color: CHART.red, area: true, points: pts(r.series.drawdown) }]} ariaLabel="Portfolio drawdown" />
            </Panel>
          </div>
          <div className="grid gap-3 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Panel title="Positions" subtitle="Risk contribution = Euler share of portfolio variance">
              <DataTable
                rows={r.assets}
                rowKey={(a) => a.instrument_id}
                initialSort={{ key: "rc", dir: "desc" }}
                columns={[
                  { key: "s", header: "Asset", cell: (a) => <span className="font-mono">{a.symbol}</span> },
                  { key: "w", header: "Weight", align: "right", sort: (a) => a.weight, cell: (a) => fmtPct(a.weight, 1) },
                  { key: "v", header: "Vol (ann.)", align: "right", sort: (a) => a.annualized_volatility, cell: (a) => fmtPct(a.annualized_volatility, 1) },
                  { key: "var", header: "VaR (hist.)", align: "right", sort: (a) => a.historical_var, cell: (a) => fmtPct(a.historical_var) },
                  {
                    key: "rc",
                    header: "Risk contrib.",
                    align: "right",
                    sort: (a) => a.risk_contribution,
                    cell: (a) => <span className={cn((a.risk_contribution ?? 0) > a.weight * 1.25 && "text-warning")}>{fmtPct(a.risk_contribution, 1)}</span>,
                  },
                ]}
              />
            </Panel>
            <Panel title="Sector exposure">
              <ul className="space-y-1.5 text-xs">
                {r.sector_exposure.map((s) => (
                  <li key={s.sector} className="flex items-center gap-2">
                    <span className="w-36 truncate">{s.sector}</span>
                    <span className="h-2 flex-1 rounded bg-muted/50">
                      <span className="block h-2 rounded bg-violet/70" style={{ width: `${s.weight * 100}%` }} />
                    </span>
                    <span className="num w-12 text-right">{fmtPct(s.weight, 1)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-[11px] text-muted-foreground">Exposure: {r.exposure.note}.</p>
            </Panel>
          </div>
          {r.correlation.symbols.length > 1 && (
            <Panel title="Correlation matrix">
              <CorrelationHeatmap symbols={r.correlation.symbols} matrix={r.correlation.matrix} />
            </Panel>
          )}
          <Panel title="Assumptions & thresholds">
            <KeyValues
              items={[
                ...Object.entries(r.assumptions)
                  .filter(([k, v]) => k !== "window" && v !== null)
                  .map(([k, v]) => [k.replace(/_/g, " "), String(v)] as [string, string]),
                ["Alert thresholds", Object.entries(r.thresholds).map(([k, v]) => `${k.replace(/_/g, " ")} ${fmtPct(v, 0)}`).join(" · ")],
              ]}
            />
          </Panel>
        </>
      )}
      <ResearchDisclaimer>Risk measures are estimates from historical data under stated assumptions. Actual losses can exceed VaR and historical drawdowns.</ResearchDisclaimer>
    </div>
  );
}
