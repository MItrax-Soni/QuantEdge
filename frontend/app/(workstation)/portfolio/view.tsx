"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, PieChart, Save, ShieldAlert, Sigma, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { CartesianGrid, Legend as RLegend, ResponsiveContainer, Scatter, ScatterChart, Tooltip as RTooltip, XAxis, YAxis, ZAxis } from "recharts";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { CHART, CorrelationHeatmap } from "@/components/qe/charts";
import { EmptyState, ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel, ResearchDisclaimer, Stat } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentMultiPicker } from "@/components/qe/instrument-picker";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, fmtInt, fmtMoney, fmtNum, fmtPct } from "@/lib/format";
import { useInstrumentMap } from "@/lib/hooks";
import type { Instrument, InstrumentRow, Portfolio } from "@/lib/types";

interface OptimizeResult {
  currency: string;
  objective: string;
  assets: { instrument_id: number; symbol: string; sector: string | null; weight: number; expected_return: number | null; volatility: number | null; bounds: [number, number] }[];
  portfolio: { expected_return: number | null; volatility: number | null; sharpe: number | null };
  equal_weight_baseline: { weights?: number[]; expected_return?: number | null; volatility?: number | null; sharpe?: number | null; error?: string };
  frontier: { expected_return: number; volatility: number; weights?: number[] }[];
  correlation: { symbols: string[]; matrix: (number | null)[][] };
  estimation_risk: { draws: number; weight_mean?: number[]; weight_std?: number[] | null; weight_p05?: number[]; weight_p95?: number[] };
  assumptions: Record<string, unknown> & { window: { start: string; end: string }; observations: number; warning: string };
}

interface Allocation {
  currency: string;
  total_value: number;
  valuation?: string;
  positions: { instrument_id: number; symbol: string; sector: string | null; quantity: number; price: number; price_as_of: string; value: number; weight: number }[];
}

const OBJECTIVES: Record<string, string> = {
  min_variance: "Minimum variance",
  max_sharpe: "Maximum Sharpe",
  mean_variance: "Mean-variance utility",
  equal_weight: "Equal weight",
};

const tooltipStyle = { background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 6, fontSize: 11 };

function SavedPortfolios() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["portfolios"], queryFn: () => api.get<Portfolio[]>("/portfolios") });
  const [picked, setSel] = useState<number | null>(null);
  const sel = list.data?.some((p) => p.id === picked) ? picked : (list.data?.[0]?.id ?? null);
  const alloc = useQuery({ queryKey: ["allocation", sel], enabled: sel !== null, queryFn: () => api.get<Allocation>(`/portfolios/${sel}/allocation`) });
  const del = useMutation({
    mutationFn: (id: number) => api.del(`/portfolios/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["portfolios"] });
      toast.success("Portfolio deleted");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Panel title="Saved portfolios" subtitle="Model portfolios (not paper accounts); valued at last completed session close">
      {list.isLoading ? <LoadingBlock /> : list.isError ? <ErrorNote error={list.error} /> : list.data!.length === 0 ? (
        <div className="py-4 text-center text-xs text-muted-foreground">No saved portfolios. Optimize, then “Save as portfolio”.</div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Select value={sel ? String(sel) : ""} onValueChange={(v) => setSel(Number(v))}>
              <SelectTrigger size="sm" className="w-64 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {list.data!.map((p) => (
                  <SelectItem key={p.id} value={String(p.id)}>
                    {p.name} · {p.base_currency}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {sel && (
              <>
                <Button asChild size="sm" variant="outline">
                  <Link href={`/risk?portfolio=${sel}`}>
                    <ShieldAlert /> Risk analysis
                  </Link>
                </Button>
                <Button size="icon-sm" variant="ghost" aria-label="Delete portfolio" onClick={() => del.mutate(sel)} disabled={del.isPending}>
                  <Trash2 />
                </Button>
              </>
            )}
          </div>
          {alloc.isLoading ? <LoadingBlock /> : alloc.isError ? <ErrorNote error={alloc.error} /> : alloc.data && (
            <>
              <DataTable
                rows={alloc.data.positions}
                rowKey={(p) => p.instrument_id}
                columns={[
                  { key: "s", header: "Symbol", cell: (p) => <span className="font-mono">{p.symbol}</span> },
                  { key: "sec", header: "Sector", cell: (p) => <span className="text-muted-foreground">{p.sector ?? "—"}</span> },
                  { key: "q", header: "Qty", align: "right", cell: (p) => fmtInt(p.quantity) },
                  { key: "px", header: "Close", align: "right", cell: (p) => `${fmtMoney(p.price, alloc.data!.currency)}` },
                  { key: "v", header: "Value", align: "right", sort: (p) => p.value, cell: (p) => fmtMoney(p.value, alloc.data!.currency, 0) },
                  { key: "w", header: "Weight", align: "right", sort: (p) => p.weight, cell: (p) => fmtPct(p.weight, 1) },
                  { key: "asof", header: "Price as of", align: "right", cell: (p) => fmtDate(p.price_as_of) },
                ]}
              />
              <div className="text-xs text-muted-foreground">Total {fmtMoney(alloc.data.total_value, alloc.data.currency, 0)} · {alloc.data.valuation}</div>
            </>
          )}
        </div>
      )}
    </Panel>
  );
}

export function PortfolioView() {
  const { market } = useMarket();
  return <PortfolioInner key={market} />;
}

function PortfolioInner() {
  const { market, currency } = useMarket();
  const qc = useQueryClient();
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [objective, setObjective] = useState("max_sharpe");
  const [er, setEr] = useState("shrunk_mean");
  const [cov, setCov] = useState("ledoit_wolf");
  const [lookback, setLookback] = useState(1095);
  const [maxW, setMaxW] = useState(0.4);
  const [minW, setMinW] = useState(0);
  const [rf, setRf] = useState(market === "IN" ? 0.065 : 0.04);
  const [ra, setRa] = useState(3);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [saveCapital, setSaveCapital] = useState(market === "IN" ? 1_000_000 : 100_000);
  const opt = useMutation({
    mutationFn: () =>
      api.post<OptimizeResult>("/portfolios/optimize", {
        instrument_ids: instruments.map((i) => i.id),
        objective,
        expected_return_method: er,
        covariance_method: cov,
        lookback_days: lookback,
        max_weight: maxW,
        min_weight: minW,
        risk_free_rate: rf,
        risk_aversion: ra,
      }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const res = opt.data;
  const uni = useQuery({ queryKey: ["universe", market, "all", "all", ""], enabled: saveOpen, queryFn: () => api.get<InstrumentRow[]>("/markets/universe", { market }) });
  const prices = Object.fromEntries((uni.data ?? []).map((r) => [r.instrument.id, r.snapshot.last_close ?? null]));
  const proposed = (res?.assets ?? []).map((a) => {
    const px = prices[a.instrument_id];
    const qty = px ? Math.floor((saveCapital * a.weight) / px) : 0;
    return { ...a, px, qty };
  });
  const save = useMutation({
    mutationFn: () =>
      api.post<Portfolio>("/portfolios", {
        name: saveName.trim(),
        base_currency: res!.currency,
        positions: proposed.filter((p) => p.qty > 0).map((p) => ({ instrument_id: p.instrument_id, quantity: p.qty, average_price: p.px ?? undefined })),
      }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["portfolios"] });
      setSaveOpen(false);
      toast.success(`Saved “${p.name}”`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const mixed = new Set(instruments.map((i) => i.currency)).size > 1;
  const imap = useInstrumentMap(res?.assets.map((a) => a.instrument_id) ?? []);

  return (
    <div className="space-y-4">
      <PageHeader title="Portfolio Optimizer" description="Long-only, fully-invested allocation with per-asset bounds. Inputs are estimated from history; the estimation-risk panel shows how unstable the weights are." />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
        <Panel title="Inputs" subtitle={`${market} · ${currency} · no FX mixing`}>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              opt.mutate();
            }}
          >
            <div className="space-y-1">
              <Label className="text-xs">Assets (2–25 equities/ETFs)</Label>
              <InstrumentMultiPicker value={instruments} onChange={(v) => setInstruments(v.filter((i) => i.asset_type !== "index"))} market={market} max={25} />
              {mixed && <p className="text-[11px] text-negative">Assets must share one currency.</p>}
            </div>
            <div className="space-y-1">
              <Label htmlFor="portfolio-objective" className="text-xs">Objective</Label>
              <Select value={objective} onValueChange={setObjective}>
                <SelectTrigger id="portfolio-objective" className="h-8 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(OBJECTIVES).map(([k, v]) => (
                    <SelectItem key={k} value={k}>
                      {v}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="portfolio-expected-returns" className="text-xs">Expected returns</Label>
                <Select value={er} onValueChange={setEr}>
                  <SelectTrigger id="portfolio-expected-returns" className="h-8 w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="shrunk_mean">Shrunk mean</SelectItem>
                    <SelectItem value="historical_mean">Historical mean</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="portfolio-covariance" className="text-xs">Covariance</Label>
                <Select value={cov} onValueChange={setCov}>
                  <SelectTrigger id="portfolio-covariance" className="h-8 w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ledoit_wolf">Ledoit-Wolf shrinkage</SelectItem>
                    <SelectItem value="sample">Sample</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label htmlFor="portfolio-lookback-days" className="text-xs">Lookback (days)</Label>
                <Input id="portfolio-lookback-days" type="number" className="num h-8" min={180} max={3650} value={lookback} onChange={(e) => setLookback(Number(e.target.value))} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="portfolio-min-weight" className="text-xs">Min weight</Label>
                <Input id="portfolio-min-weight" type="number" className="num h-8" min={0} max={0.99} step={0.01} value={minW} onChange={(e) => setMinW(Number(e.target.value))} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="portfolio-max-weight" className="text-xs">Max weight</Label>
                <Input id="portfolio-max-weight" type="number" className="num h-8" min={0.01} max={1} step={0.01} value={maxW} onChange={(e) => setMaxW(Number(e.target.value))} />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label htmlFor="portfolio-risk-free-rate-annual" className="text-xs">Risk-free rate (annual)</Label>
                <Input id="portfolio-risk-free-rate-annual" type="number" className="num h-8" min={-0.05} max={0.5} step={0.0025} value={rf} onChange={(e) => setRf(Number(e.target.value))} />
              </div>
              {objective === "mean_variance" && (
                <div className="space-y-1">
                  <Label htmlFor="portfolio-risk-aversion" className="text-xs">Risk aversion λ</Label>
                  <Input id="portfolio-risk-aversion" type="number" className="num h-8" min={0.1} max={100} step={0.5} value={ra} onChange={(e) => setRa(Number(e.target.value))} />
                </div>
              )}
            </div>
            {instruments.length > 0 && maxW * instruments.length < 1 && <p className="text-[11px] text-negative">Max weight × assets must be ≥ 1 to be fully invested.</p>}
            <Button type="submit" className="w-full" disabled={instruments.length < 2 || mixed || opt.isPending || maxW * instruments.length < 1}>
              {opt.isPending ? <Loader2 className="animate-spin" /> : <Sigma />} Optimize
            </Button>
          </form>
        </Panel>
        <div className="min-w-0 space-y-3">
          {opt.isError && <ErrorNote error={opt.error} title="Optimization failed" />}
          {!res && !opt.isPending && <EmptyState icon={<PieChart className="size-6" />} title="No optimization yet" description="Choose at least two assets and an objective." />}
          {opt.isPending && <LoadingBlock rows={8} />}
          {res && (
            <>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                <Stat label="Expected return (ann.)" value={fmtPct(res.portfolio.expected_return)} sub={res.equal_weight_baseline.expected_return !== undefined ? `equal-weight ${fmtPct(res.equal_weight_baseline.expected_return)}` : undefined} />
                <Stat label="Volatility (ann.)" value={fmtPct(res.portfolio.volatility)} sub={res.equal_weight_baseline.volatility !== undefined ? `equal-weight ${fmtPct(res.equal_weight_baseline.volatility)}` : undefined} />
                <Stat label="Sharpe (estimated)" value={fmtNum(res.portfolio.sharpe)} sub={res.equal_weight_baseline.sharpe !== undefined ? `equal-weight ${fmtNum(res.equal_weight_baseline.sharpe)}` : undefined} />
                <Stat label="Sample" value={`${res.assumptions.observations} days`} sub={`${fmtDate(res.assumptions.window.start)} → ${fmtDate(res.assumptions.window.end)}`} />
              </div>
              <Panel
                title={`${OBJECTIVES[res.objective]} weights`}
                actions={
                  <Button size="sm" variant="outline" onClick={() => { setSaveName(`${OBJECTIVES[res.objective]} ${new Date().toISOString().slice(0, 10)}`); setSaveOpen(true); }}>
                    <Save /> Save as portfolio
                  </Button>
                }
              >
                <DataTable
                  rows={res.assets.map((a, k) => ({ ...a, k }))}
                  rowKey={(a) => a.instrument_id}
                  initialSort={{ key: "w", dir: "desc" }}
                  columns={[
                    { key: "s", header: "Asset", cell: (a) => <span className="font-mono">{a.symbol}</span> },
                    { key: "sec", header: "Sector", cell: (a) => <span className="text-muted-foreground">{a.sector ?? "—"}</span> },
                    {
                      key: "w",
                      header: "Weight",
                      align: "right",
                      sort: (a) => a.weight,
                      cell: (a) => (
                        <span className="flex items-center justify-end gap-2">
                          <span className="inline-block h-1.5 rounded bg-primary/70" style={{ width: `${Math.max(a.weight * 80, 1)}px` }} aria-hidden />
                          {fmtPct(a.weight, 1)}
                        </span>
                      ),
                    },
                    {
                      key: "ci",
                      header: "Bootstrap 5–95%",
                      align: "right",
                      cell: (a) => (res.estimation_risk.weight_p05 ? `${fmtPct(res.estimation_risk.weight_p05[a.k], 0)} – ${fmtPct(res.estimation_risk.weight_p95![a.k], 0)}` : "—"),
                    },
                    { key: "er", header: "Exp. return", align: "right", sort: (a) => a.expected_return, cell: (a) => fmtPct(a.expected_return, 1) },
                    { key: "vol", header: "Volatility", align: "right", sort: (a) => a.volatility, cell: (a) => fmtPct(a.volatility, 1) },
                    { key: "b", header: "Bounds", align: "right", cell: (a) => `${fmtPct(a.bounds[0], 0)}–${fmtPct(a.bounds[1], 0)}` },
                  ]}
                />
                <p className="mt-2 text-[11px] text-muted-foreground">
                  Estimation risk: weights re-optimized on {res.estimation_risk.draws} bootstrap resamples of the return history. Wide ranges mean the allocation is driven by noisy estimates.
                </p>
              </Panel>
              <div className="grid gap-3 lg:grid-cols-2">
                <Panel title="Efficient frontier" subtitle="Annualized, under the estimated inputs">
                  <div className="h-72">
                    <ResponsiveContainer>
                      <ScatterChart margin={{ top: 8, right: 16, bottom: 24, left: 4 }}>
                        <CartesianGrid stroke={CHART.grid} />
                        <XAxis type="number" dataKey="volatility" name="Volatility" tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`} label={{ value: "Volatility", position: "insideBottom", offset: -12, fill: CHART.text, fontSize: 11 }} />
                        <YAxis type="number" dataKey="expected_return" name="Return" tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`} />
                        <ZAxis range={[40, 40]} />
                        <RTooltip contentStyle={tooltipStyle} formatter={(v) => `${(Number(v) * 100).toFixed(2)}%`} />
                        <RLegend wrapperStyle={{ fontSize: 11 }} />
                        <Scatter name="Frontier" data={res.frontier} fill={CHART.cyan} line={{ stroke: CHART.cyan }} shape="circle" />
                        <Scatter name="Assets" data={res.assets.map((a) => ({ volatility: a.volatility, expected_return: a.expected_return, symbol: a.symbol }))} fill={CHART.slate} />
                        <Scatter name="Optimal" data={[res.portfolio]} fill={CHART.amber} shape="star" />
                        {res.equal_weight_baseline.volatility !== undefined && <Scatter name="Equal weight" data={[res.equal_weight_baseline]} fill={CHART.violet} shape="diamond" />}
                      </ScatterChart>
                    </ResponsiveContainer>
                  </div>
                </Panel>
                <Panel title="Correlation" subtitle="Daily returns over the lookback window">
                  <CorrelationHeatmap symbols={res.correlation.symbols} matrix={res.correlation.matrix} />
                </Panel>
              </div>
              <Panel title="Assumptions">
                <KeyValues
                  items={Object.entries(res.assumptions)
                    .filter(([k]) => k !== "window" && k !== "warning")
                    .map(([k, v]) => [k.replace(/_/g, " "), v === null ? "—" : String(v)])}
                />
                <p className="mt-2 text-xs text-warning">{res.assumptions.warning}</p>
              </Panel>
            </>
          )}
          <SavedPortfolios />
        </div>
      </div>
      <ResearchDisclaimer>Optimized weights are a mathematical result of historical estimates, not a recommendation to hold any security.</ResearchDisclaimer>
      <Dialog open={saveOpen} onOpenChange={setSaveOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Save as model portfolio</DialogTitle>
            <DialogDescription>Weights are converted to whole shares at each asset&apos;s last stored close. The remainder stays uninvested. This does not place any orders.</DialogDescription>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label htmlFor="portfolio-name" className="text-xs">Name</Label>
              <Input id="portfolio-name" className="h-8" value={saveName} maxLength={120} onChange={(e) => setSaveName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="portfolio-notional-capital" className="text-xs">Notional capital ({res?.currency})</Label>
              <Input id="portfolio-notional-capital" type="number" className="num h-8" min={1} value={saveCapital} onChange={(e) => setSaveCapital(Number(e.target.value))} />
            </div>
          </div>
          {uni.isLoading ? <LoadingBlock rows={3} /> : (
            <DataTable
              rows={proposed}
              rowKey={(p) => p.instrument_id}
              columns={[
                { key: "s", header: "Asset", cell: (p) => <span className="font-mono">{imap.data?.[p.instrument_id]?.symbol ?? p.symbol}</span> },
                { key: "w", header: "Weight", align: "right", cell: (p) => fmtPct(p.weight, 1) },
                { key: "px", header: "Last close", align: "right", cell: (p) => fmtMoney(p.px, res?.currency) },
                { key: "q", header: "Shares", align: "right", cell: (p) => fmtInt(p.qty) },
              ]}
            />
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setSaveOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => save.mutate()} disabled={!saveName.trim() || save.isPending || proposed.every((p) => p.qty === 0)}>
              Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
