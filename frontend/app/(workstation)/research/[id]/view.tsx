"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, BookmarkPlus, BrainCircuit, RefreshCw, Wallet } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { CHART, type LowerPane, type OverlayLine, PriceChart, TimeSeriesChart, Legend, toExchangeWallClock } from "@/components/qe/charts";
import { ErrorNote, FreshnessBadge, KeyValues, LoadingBlock, PageHeader, Panel, ResearchDisclaimer, Signed, Stat } from "@/components/qe/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { fmtCompact, fmtDate, fmtDateTime, fmtMoney, fmtNum, fmtPct, isoDaysAgo, relTime } from "@/lib/format";
import { useLocalState } from "@/lib/hooks";
import type { Freshness, HistoryResponse, IndicatorSeries, Instrument, MarketStatus, Snapshot } from "@/lib/types";

interface InstrumentDetail {
  instrument: Instrument;
  freshness: Freshness;
  market_status: MarketStatus;
  snapshot: Snapshot;
}

interface IndicatorResponse {
  dates: string[];
  price_basis: string;
  indicators: IndicatorSeries[];
  warmup_note: string;
}

interface Analytics {
  periods_per_year: number;
  dates: string[];
  daily_return: (number | null)[];
  rolling_volatility: (number | null)[];
  drawdown: (number | null)[];
  cumulative_return: (number | null)[];
  stats: Record<string, { total_return: number | null; cagr: number | null; annualized_volatility: number | null; sharpe_rf0: number | null; max_drawdown: number | null }>;
  benchmark?: { error?: string; instrument?: Instrument; cumulative_return?: (number | null)[]; beta?: number | null; correlation?: number | null; alignment?: string };
}

interface Intraday {
  interval: string;
  timezone: string;
  source: string;
  bars: { ts: string; open: number; high: number; low: number; close: number; volume: number; vwap: number | null }[];
}

const RANGES: Record<string, number> = { "6M": 182, "1Y": 365, "2Y": 730, "5Y": 1826, "10Y": 3652 };
const OVERLAYS = {
  sma20: { spec: "sma:20", label: "SMA 20", color: CHART.amber },
  sma50: { spec: "sma:50", label: "SMA 50", color: CHART.violet },
  sma200: { spec: "sma:200", label: "SMA 200", color: CHART.pink },
  ema20: { spec: "ema:20", label: "EMA 20", color: CHART.cyan },
  bollinger: { spec: "bollinger:20:2", label: "Bollinger 20,2", color: CHART.slate },
} as const;
const PANES = {
  rsi: { spec: "rsi:14", label: "RSI 14" },
  macd: { spec: "macd:12:26:9", label: "MACD 12,26,9" },
  volatility: { spec: "volatility:20", label: "Realized vol 20d" },
  atr: { spec: "atr:14", label: "ATR 14" },
  stochastic: { spec: "stochastic:14:3", label: "Stochastic 14,3" },
  obv: { spec: "obv", label: "OBV" },
} as const;
type OverlayKey = keyof typeof OVERLAYS;
type PaneKey = keyof typeof PANES;

function useInstrumentId(): number {
  const p = useParams<{ id: string }>();
  return Number(p.id);
}

function WatchlistMenu({ instrumentId }: { instrumentId: number }) {
  const qc = useQueryClient();
  const wl = useQuery({ queryKey: ["watchlists"], queryFn: () => api.get<{ id: number; name: string; items: { instrument: { id: number } }[] }[]>("/watchlists") });
  const add = useMutation({
    mutationFn: (wid: number) => api.post(`/watchlists/${wid}/items`, { instrument_id: instrumentId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["watchlists"] });
      toast.success("Added to watchlist");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="outline">
          <BookmarkPlus /> Watch
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel className="text-xs">Add to watchlist</DropdownMenuLabel>
        {wl.data?.length === 0 && <div className="px-2 py-1.5 text-xs text-muted-foreground">No watchlists</div>}
        {wl.data?.map((w) => {
          const has = w.items.some((it) => it.instrument.id === instrumentId);
          return (
            <DropdownMenuItem key={w.id} disabled={has} onSelect={() => add.mutate(w.id)}>
              {w.name}
              {has && <span className="ml-auto text-[10px] text-muted-foreground">added</span>}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ChartTab({ id, inst }: { id: number; inst: Instrument }) {
  const [range, setRange] = useLocalState<string>("qe.research.range", "1Y");
  const [adjusted, setAdjusted] = useLocalState<boolean>("qe.research.adjusted", false);
  const [overlays, setOverlays] = useLocalState<OverlayKey[]>("qe.research.overlays", ["sma20", "sma50"]);
  const [panes, setPanes] = useLocalState<PaneKey[]>("qe.research.panes", ["rsi", "macd"]);
  const start = isoDaysAgo(RANGES[range] ?? 365);
  const hist = useQuery({ queryKey: ["history", id, start, adjusted], queryFn: () => api.get<HistoryResponse>(`/instruments/${id}/history`, { start, adjusted }) });
  const specs = [...overlays.map((o) => OVERLAYS[o].spec), ...panes.map((p) => PANES[p].spec)];
  const indq = useQuery({
    queryKey: ["indicators", id, start, adjusted, specs.join(",")],
    enabled: specs.length > 0,
    queryFn: () => api.get<IndicatorResponse>(`/instruments/${id}/indicators`, { names: specs.join(","), start, adjusted }),
  });

  const chart = useMemo(() => {
    const bars = hist.data?.bars ?? [];
    const dates = bars.map((b) => b.date);
    const ohlc = bars.map((b) => ({ open: b.open, high: b.high, low: b.low, close: b.close }));
    const volume = inst.asset_type === "index" && bars.every((b) => b.volume === 0) ? undefined : bars.map((b) => b.volume);
    const byKey = new Map<string, IndicatorSeries>();
    for (const s of indq.data?.indicators ?? []) byKey.set(s.key, s);
    // Align indicator series (keyed by indicator dates) to bar dates.
    const pos = new Map((indq.data?.dates ?? []).map((d, i) => [d, i]));
    const align = (vals: (number | null)[]) => dates.map((d) => (pos.has(d) ? vals[pos.get(d)!] : null));
    const ov: OverlayLine[] = [];
    for (const o of overlays) {
      const def = OVERLAYS[o];
      const series = [...byKey.values()].find((x) => x.overlay && keyMatches(x.key, def.spec));
      if (!series) continue;
      if (o === "bollinger") {
        for (const band of ["upper", "middle", "lower"]) ov.push({ name: `BB ${band}`, color: def.color, values: align(series.series[band] ?? []), dashed: band !== "middle" });
      } else ov.push({ name: def.label, color: def.color, values: align(series.series.value ?? []) });
    }
    const lp: LowerPane[] = [];
    for (const p of panes) {
      const s = [...byKey.values()].find((x) => !x.overlay && keyMatches(x.key, PANES[p].spec));
      if (!s) continue;
      if (p === "macd") lp.push({ title: s.name, histogram: { name: "Hist", values: align(s.series.hist) }, lines: [{ name: "MACD", color: CHART.cyan, values: align(s.series.macd) }, { name: "Signal", color: CHART.amber, values: align(s.series.signal) }] });
      else if (p === "rsi") lp.push({ title: s.name, lines: [{ name: s.name, color: CHART.violet, values: align(s.series.value) }], levels: [30, 70] });
      else if (p === "stochastic") lp.push({ title: s.name, lines: [{ name: "%K", color: CHART.cyan, values: align(s.series.k) }, { name: "%D", color: CHART.amber, values: align(s.series.d) }], levels: [20, 80] });
      else lp.push({ title: s.name, lines: [{ name: s.name, color: p === "volatility" ? CHART.pink : CHART.green, values: align(s.series.value) }] });
    }
    return { dates, ohlc, volume, ov, lp };
  }, [hist.data, indq.data, overlays, panes, inst.asset_type]);

  const toggle = <K extends string>(list: K[], set: (v: K[]) => void, k: K) => set(list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs">
        <div className="flex items-center gap-1" role="group" aria-label="Time range">
          {Object.keys(RANGES).map((r) => (
            <Button key={r} size="xs" variant={r === range ? "secondary" : "ghost"} onClick={() => setRange(r)} aria-pressed={r === range}>
              {r}
            </Button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <Switch id="adj" checked={adjusted} onCheckedChange={setAdjusted} />
          <Label htmlFor="adj" className="text-xs font-normal">
            Total-return adjusted
          </Label>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="label-caps">Overlays</span>
          {(Object.keys(OVERLAYS) as OverlayKey[]).map((k) => (
            <label key={k} className="flex items-center gap-1.5">
              <Checkbox checked={overlays.includes(k)} onCheckedChange={() => toggle(overlays, setOverlays, k)} />
              <span className="inline-block h-0.5 w-3" style={{ background: OVERLAYS[k].color }} aria-hidden />
              {OVERLAYS[k].label}
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="label-caps">Panes</span>
          {(Object.keys(PANES) as PaneKey[]).map((k) => (
            <label key={k} className="flex items-center gap-1.5">
              <Checkbox checked={panes.includes(k)} onCheckedChange={() => toggle(panes, setPanes, k)} />
              {PANES[k].label}
            </label>
          ))}
        </div>
      </div>
      {hist.isLoading ? (
        <LoadingBlock rows={10} />
      ) : hist.isError ? (
        <ErrorNote error={hist.error} onRetry={() => hist.refetch()} title="Price history unavailable" />
      ) : (
        <>
          <PriceChart dates={chart.dates} ohlc={chart.ohlc} volume={chart.volume} overlays={chart.ov} panes={chart.lp} height={300 + 120 * (chart.lp.length + (chart.volume ? 0.6 : 0))} />
          {indq.isError && <ErrorNote error={indq.error} title="Indicators unavailable" />}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
            <span>
              Basis: {hist.data!.price_basis === "total_return_adjusted" ? "total-return adjusted (splits + dividends)" : "provider OHLC (split-adjusted, not dividend-adjusted)"} · {hist.data!.bars.length} daily bars · {hist.data!.currency}
            </span>
            <span>{indq.data?.warmup_note}</span>
          </div>
        </>
      )}
    </div>
  );
}

/** Match an API indicator key such as ``sma_20`` / ``bb_20_2.0`` / ``macd_12_26_9`` to a request spec. */
function keyMatches(key: string, spec: string): boolean {
  const [name, ...args] = spec.split(":");
  const prefix = { sma: "sma", ema: "ema", bollinger: "bb", rsi: "rsi", macd: "macd", atr: "atr", stochastic: "stoch", obv: "obv", volatility: "vol" }[name] ?? name;
  const parts = key.split("_");
  if (parts[0] !== prefix) return false;
  return args.every((a, i) => parts[i + 1] !== undefined && Number(parts[i + 1]) === Number(a));
}

function AnalyticsTab({ id, inst }: { id: number; inst: Instrument }) {
  const [years, setYears] = useState("3");
  const q = useQuery({ queryKey: ["analytics", id, years], queryFn: () => api.get<Analytics>(`/instruments/${id}/analytics`, { years }) });
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />;
  const a = q.data!;
  const pts = (vals: (number | null)[]) => a.dates.map((d, i) => ({ time: d, value: vals[i] }));
  const bench = a.benchmark;
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="text-xs text-muted-foreground">Total-return adjusted closes · {fmtNum(a.periods_per_year, 1)} sessions/year (exchange calendar)</div>
        <Select value={years} onValueChange={setYears}>
          <SelectTrigger size="sm" className="w-28 text-xs" aria-label="Analysis window">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {["1", "3", "5", "10"].map((y) => (
              <SelectItem key={y} value={y}>
                {y} year{y === "1" ? "" : "s"}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className="grid gap-2 md:grid-cols-3">
        {(["1y", "3y", "5y"] as const).map((k) => {
          const s = a.stats[k];
          return (
            <div key={k} className="rounded-md border bg-panel/60 p-3">
              <div className="label-caps mb-2">{k.toUpperCase()} window</div>
              {s ? (
                <KeyValues
                  items={[
                    ["Total return", <Signed key="t" value={s.total_return} />],
                    ["CAGR", <Signed key="c" value={s.cagr} />],
                    ["Ann. volatility", fmtPct(s.annualized_volatility)],
                    ["Sharpe (rf = 0)", fmtNum(s.sharpe_rf0)],
                    ["Max drawdown", <span key="m" className="text-negative">{fmtPct(s.max_drawdown)}</span>],
                  ]}
                />
              ) : (
                <div className="text-xs text-muted-foreground">Insufficient history for this window.</div>
              )}
            </div>
          );
        })}
      </div>
      <Panel
        title="Cumulative return"
        subtitle={bench?.instrument ? `vs ${bench.instrument.company_name} · β ${fmtNum(bench.beta)} · ρ ${fmtNum(bench.correlation)}` : bench?.error ?? undefined}
        actions={<Legend items={[{ name: inst.symbol, color: CHART.cyan }, ...(bench?.instrument ? [{ name: bench.instrument.symbol, color: CHART.slate, dashed: true }] : [])]} />}
      >
        <TimeSeriesChart
          percent
          height={260}
          lines={[{ name: inst.symbol, color: CHART.cyan, points: pts(a.cumulative_return) }, ...(bench?.cumulative_return ? [{ name: bench.instrument!.symbol, color: CHART.slate, dashed: true, points: pts(bench.cumulative_return) }] : [])]}
          ariaLabel="Cumulative return versus benchmark"
        />
        {bench?.alignment && <p className="mt-2 text-[11px] text-muted-foreground">{bench.alignment}</p>}
      </Panel>
      <div className="grid gap-3 lg:grid-cols-2">
        <Panel title="Drawdown" subtitle="Peak-to-trough decline of adjusted close">
          <TimeSeriesChart percent height={200} lines={[{ name: "Drawdown", color: CHART.red, area: true, points: pts(a.drawdown) }]} ariaLabel="Drawdown" />
        </Panel>
        <Panel title="Rolling volatility" subtitle="20-session realized, annualized">
          <TimeSeriesChart percent height={200} lines={[{ name: "Vol 20d", color: CHART.pink, points: pts(a.rolling_volatility) }]} ariaLabel="Rolling volatility" />
        </Panel>
      </div>
    </div>
  );
}

function IntradayTab({ id }: { id: number }) {
  const [interval, setInterval] = useState("5m");
  const q = useQuery({ queryKey: ["intraday", id, interval], queryFn: () => api.get<Intraday>(`/instruments/${id}/intraday`, { interval, period: "5d" }), retry: false, staleTime: 60_000 });
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">Provider-delayed intraday bars (not stored). VWAP is anchored to each exchange session. Times in exchange local time.</p>
        <Select value={interval} onValueChange={setInterval}>
          <SelectTrigger size="sm" className="w-24 text-xs" aria-label="Interval">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {["5m", "15m", "30m", "60m"].map((i) => (
              <SelectItem key={i} value={i}>
                {i}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {q.isLoading ? <LoadingBlock rows={6} /> : q.isError ? <ErrorNote error={q.error} onRetry={() => q.refetch()} title="Intraday data unavailable" /> : (
        <>
          <Legend items={[{ name: "Close", color: CHART.cyan }, { name: "Session VWAP", color: CHART.amber, dashed: true }]} />
          <TimeSeriesChart
            intraday
            height={340}
            lines={[
              { name: "Close", color: CHART.cyan, points: q.data!.bars.map((b) => ({ time: toExchangeWallClock(b.ts, q.data!.timezone), value: b.close })) },
              { name: "VWAP", color: CHART.amber, dashed: true, points: q.data!.bars.map((b) => ({ time: toExchangeWallClock(b.ts, q.data!.timezone), value: b.vwap })) },
            ]}
            ariaLabel="Intraday close and VWAP"
          />
          <p className="text-[11px] text-muted-foreground">
            {q.data!.source} · {q.data!.bars.length} bars · last {fmtDateTime(q.data!.bars.at(-1)?.ts, q.data!.timezone)}
          </p>
        </>
      )}
    </div>
  );
}

export function InstrumentView() {
  const id = useInstrumentId();
  const qc = useQueryClient();
  const det = useQuery({ queryKey: ["instrument", id], enabled: Number.isFinite(id), queryFn: () => api.get<InstrumentDetail>(`/instruments/${id}`) });
  const refresh = useMutation({
    mutationFn: () => api.post<{ status: string; rows_upserted: number; error: string | null }>(`/instruments/${id}/refresh`),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["instrument", id] });
      qc.invalidateQueries({ queryKey: ["history", id] });
      qc.invalidateQueries({ queryKey: ["indicators", id] });
      qc.invalidateQueries({ queryKey: ["analytics", id] });
      if (r.error) toast.warning(`Refresh: ${r.error}`);
      else toast.success(`Refreshed · ${r.rows_upserted} bars updated`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!Number.isFinite(id)) return <ErrorNote error={new Error("Invalid instrument id")} />;
  if (det.isLoading) return <LoadingBlock rows={10} />;
  if (det.isError) return <ErrorNote error={det.error} onRetry={() => det.refetch()} />;
  const { instrument: inst, freshness: fr, market_status: ms, snapshot: snap } = det.data!;
  const isIndex = inst.asset_type === "index";
  const price = (v: unknown) => (isIndex ? fmtNum(v) : fmtMoney(v, inst.currency));

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow={
          <span className="flex items-center gap-2">
            {inst.exchange} · {inst.currency} · {inst.asset_type}
            {inst.sector && <> · {inst.sector}</>}
          </span>
        }
        title={`${inst.symbol} — ${inst.company_name}`}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <FreshnessBadge freshness={fr} />
            <Badge variant="outline" className="font-normal">
              {ms.exchange} {ms.is_open ? "open" : "closed"}
            </Badge>
          </span>
        }
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
              <RefreshCw className={refresh.isPending ? "animate-spin" : undefined} /> Refresh
            </Button>
            <WatchlistMenu instrumentId={inst.id} />
            {!isIndex && (
              <>
                <Button asChild size="sm" variant="outline">
                  <Link href={`/forecasting?instrument=${inst.id}`}>
                    <BrainCircuit /> Forecast
                  </Link>
                </Button>
                <Button asChild size="sm" variant="outline">
                  <Link href={`/backtests?instrument=${inst.id}`}>
                    <BarChart3 /> Backtest
                  </Link>
                </Button>
                <Button asChild size="sm">
                  <Link href={`/paper?instrument=${inst.id}`}>
                    <Wallet /> Paper trade
                  </Link>
                </Button>
              </>
            )}
          </>
        }
      />
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Last close" value={price(snap.last_close)} sub={fmtDate(snap.last_session)} />
        <Stat label="1D change" value={<Signed value={snap.change_pct} />} sub={`prev ${price(snap.previous_close)}`} />
        <Stat label="Volume" value={fmtCompact(snap.volume)} sub="shares, last session" />
        <Stat label="Stored history" value={`${fr.bar_count}`} sub={`${fmtDate(fr.first_session)} → ${fmtDate(fr.last_session)}`} />
        <Stat label="Exchange session" value={ms.is_open ? "Open" : "Closed"} tone={ms.is_open ? "pos" : undefined} sub={ms.timezone} />
        <Stat label="Last fetch" value={relTime(fr.last_fetch_at)} sub={fr.last_fetch_status ?? "—"} tone={fr.last_fetch_status === "error" ? "neg" : undefined} />
      </div>
      <Tabs defaultValue="chart">
        <TabsList>
          <TabsTrigger value="chart">Chart &amp; indicators</TabsTrigger>
          <TabsTrigger value="analytics">Returns &amp; risk</TabsTrigger>
          <TabsTrigger value="intraday">Intraday</TabsTrigger>
          <TabsTrigger value="provenance">Data provenance</TabsTrigger>
        </TabsList>
        <TabsContent value="chart" className="panel mt-3 p-4">
          <ChartTab id={id} inst={inst} />
        </TabsContent>
        <TabsContent value="analytics" className="mt-3">
          <AnalyticsTab id={id} inst={inst} />
        </TabsContent>
        <TabsContent value="intraday" className="panel mt-3 p-4">
          <IntradayTab id={id} />
        </TabsContent>
        <TabsContent value="provenance" className="mt-3">
          <Panel title="Data provenance" subtitle="Where every number on this page comes from">
            <KeyValues
              items={[
                ["Provider", `${fr.provider} (${fr.provider_symbol})`],
                ["Adjustment policy", fr.adjustment_policy],
                ["Stored bars", `${fr.bar_count} daily bars, ${fmtDate(fr.first_session)} → ${fmtDate(fr.last_session)}`],
                ["Exchange last completed session", fmtDate(fr.last_completed_exchange_session)],
                ["Freshness", fr.is_stale ? "Stale — stored data is behind the last completed session" : "Current"],
                ["Last fetch", `${fmtDateTime(fr.last_fetch_at)} (${fr.last_fetch_status ?? "n/a"})`],
                ["Last successful fetch", fmtDateTime(fr.last_successful_fetch_at)],
                ["Last fetch error", fr.last_fetch_error ?? fr.refresh_error ?? "none"],
                ["Exchange timezone", fr.timezone],
                ["Storage", "Completed sessions only, stored in UTC with exchange-local session dates"],
              ]}
            />
          </Panel>
        </TabsContent>
      </Tabs>
      <ResearchDisclaimer>Historical analytics describe the past and do not predict future returns. Provider data is delayed and may contain errors or gaps.</ResearchDisclaimer>
    </div>
  );
}
