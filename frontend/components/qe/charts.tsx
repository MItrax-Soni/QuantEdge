"use client";

import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type Time,
} from "lightweight-charts";
import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

export const CHART = {
  bg: "transparent",
  text: "#8d9ab0",
  grid: "rgba(148,163,184,0.07)",
  border: "rgba(148,163,184,0.16)",
  cyan: "#4cc9e8",
  violet: "#a98bf5",
  amber: "#f2c14e",
  green: "#3ccf91",
  red: "#f2665b",
  pink: "#f07ab8",
  slate: "#94a3b8",
};
export const SERIES_COLORS = [CHART.cyan, CHART.violet, CHART.amber, CHART.green, CHART.pink, CHART.slate];

function baseOptions(height: number) {
  return {
    height,
    autoSize: true,
    layout: { background: { type: ColorType.Solid, color: CHART.bg }, textColor: CHART.text, fontSize: 11, fontFamily: "var(--font-geist-mono), ui-monospace, monospace", attributionLogo: false },
    grid: { vertLines: { color: CHART.grid }, horzLines: { color: CHART.grid } },
    rightPriceScale: { borderColor: CHART.border },
    timeScale: { borderColor: CHART.border, timeVisible: false },
    crosshair: { mode: CrosshairMode.Normal },
  };
}

export interface OverlayLine {
  name: string;
  color: string;
  values: (number | null)[];
  dashed?: boolean;
}

export interface LowerPane {
  title: string;
  lines?: OverlayLine[];
  histogram?: { name: string; values: (number | null)[] };
  levels?: number[];
}

/** Candlestick + volume (+ overlay lines and optional indicator panes). */
export function PriceChart({
  dates,
  ohlc,
  volume,
  overlays = [],
  panes = [],
  height = 460,
  className,
}: {
  dates: string[];
  ohlc: { open: number; high: number; low: number; close: number }[];
  volume?: number[];
  overlays?: OverlayLine[];
  panes?: LowerPane[];
  height?: number;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || dates.length === 0) return;
    const chart: IChartApi = createChart(ref.current, baseOptions(height));
    const t = (i: number) => dates[i] as Time;
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: CHART.green,
      downColor: CHART.red,
      borderUpColor: CHART.green,
      borderDownColor: CHART.red,
      wickUpColor: CHART.green,
      wickDownColor: CHART.red,
    });
    candles.setData(ohlc.map((b, i) => ({ time: t(i), ...b })));
    for (const o of overlays) {
      const s = chart.addSeries(LineSeries, { color: o.color, lineWidth: 1, lineStyle: o.dashed ? LineStyle.Dashed : LineStyle.Solid, priceLineVisible: false, lastValueVisible: false, title: o.name });
      s.setData(o.values.flatMap((v, i) => (v === null ? [] : [{ time: t(i), value: v }])));
    }
    let pane = 1;
    if (volume) {
      const vs = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false, title: "Volume" }, pane);
      vs.setData(volume.map((v, i) => ({ time: t(i), value: v, color: ohlc[i].close >= ohlc[i].open ? "rgba(60,207,145,0.45)" : "rgba(242,102,91,0.45)" })));
      pane += 1;
    }
    for (const p of panes) {
      if (p.histogram) {
        const h = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false, title: p.histogram.name }, pane);
        h.setData(p.histogram.values.flatMap((v, i) => (v === null ? [] : [{ time: t(i), value: v, color: v >= 0 ? "rgba(60,207,145,0.6)" : "rgba(242,102,91,0.6)" }])));
      }
      (p.lines ?? []).forEach((o, k) => {
        const s = chart.addSeries(LineSeries, { color: o.color, lineWidth: 1, priceLineVisible: false, lastValueVisible: k === 0, title: o.name }, pane);
        s.setData(o.values.flatMap((v, i) => (v === null ? [] : [{ time: t(i), value: v }])));
        if (k === 0)
          for (const lvl of p.levels ?? []) s.createPriceLine({ price: lvl, color: CHART.border, lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: true, title: "" });
      });
      pane += 1;
    }
    const panesApi = chart.panes();
    if (panesApi.length > 1) {
      panesApi[0].setStretchFactor(3);
      for (let i = 1; i < panesApi.length; i++) panesApi[i].setStretchFactor(1);
    }
    chart.timeScale().fitContent();
    // autoSize resizes after creation; refit so the full history stays visible at the final width.
    const ro = new ResizeObserver(() => chart.timeScale().fitContent());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [dates, ohlc, volume, overlays, panes, height]);
  return <div ref={ref} className={cn("w-full", className)} style={{ height }} role="img" aria-label="Price chart with volume and indicators" />;
}

export interface TimeLine {
  name: string;
  color?: string;
  /** ISO date (daily) or UTC seconds already shifted to exchange wall-clock (intraday). */
  points: { time: string | number; value: number | null }[];
  area?: boolean;
  dashed?: boolean;
}

/** Multi-line time-series chart (equity curves, drawdowns, rolling statistics). */
export function TimeSeriesChart({
  lines,
  height = 280,
  percent = false,
  className,
  ariaLabel = "Time series chart",
  intraday = false,
}: {
  lines: TimeLine[];
  height?: number;
  percent?: boolean;
  intraday?: boolean;
  className?: string;
  ariaLabel?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current || lines.every((l) => l.points.length === 0)) return;
    const opts = baseOptions(height);
    const chart = createChart(ref.current, intraday ? { ...opts, timeScale: { ...opts.timeScale, timeVisible: true, secondsVisible: false } } : opts);
    const priceFormat = percent
      ? { type: "custom" as const, formatter: (v: number) => `${(v * 100).toFixed(1)}%`, minMove: 0.0001 }
      : { type: "price" as const, precision: 2, minMove: 0.01 };
    lines.forEach((l, i) => {
      const color = l.color ?? SERIES_COLORS[i % SERIES_COLORS.length];
      const data = l.points.flatMap((p) => (p.value === null || !Number.isFinite(p.value) ? [] : [{ time: p.time as Time, value: p.value }]));
      if (l.area) {
        const s = chart.addSeries(AreaSeries, { lineColor: color, topColor: `${color}55`, bottomColor: `${color}05`, lineWidth: 1, priceFormat, priceLineVisible: false, title: l.name });
        s.setData(data);
      } else {
        const s = chart.addSeries(LineSeries, { color, lineWidth: 2, lineStyle: l.dashed ? LineStyle.Dashed : LineStyle.Solid, priceFormat, priceLineVisible: false, title: l.name });
        s.setData(data);
      }
    });
    chart.timeScale().fitContent();
    // autoSize resizes after creation; refit so the full history stays visible at the final width.
    const ro = new ResizeObserver(() => chart.timeScale().fitContent());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.remove();
    };
  }, [lines, height, percent, intraday]);
  return <div ref={ref} className={cn("w-full", className)} style={{ height }} role="img" aria-label={ariaLabel} />;
}

export function Legend({ items }: { items: { name: string; color: string; dashed?: boolean }[] }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((it) => (
        <span key={it.name} className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4" style={{ background: it.dashed ? `repeating-linear-gradient(90deg, ${it.color} 0 4px, transparent 4px 7px)` : it.color }} />
          {it.name}
        </span>
      ))}
    </div>
  );
}

/** Correlation heatmap: diverging violet ↔ cyan with numeric labels (colour is never the only signal). */
export function CorrelationHeatmap({ symbols, matrix }: { symbols: string[]; matrix: (number | null)[][] }) {
  const color = (v: number | null) => {
    if (v === null) return "transparent";
    const a = Math.min(Math.abs(v), 1);
    return v >= 0 ? `rgba(76,201,232,${0.1 + 0.6 * a})` : `rgba(169,139,245,${0.1 + 0.6 * a})`;
  };
  return (
    <div className="overflow-x-auto">
      <table className="num border-separate border-spacing-0.5 text-[11px]">
        <thead>
          <tr>
            <th />
            {symbols.map((s) => (
              <th key={s} className="px-1 py-1 font-medium text-muted-foreground">
                {s}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={symbols[i]}>
              <th className="pr-2 text-right font-medium text-muted-foreground">{symbols[i]}</th>
              {row.map((v, j) => (
                <td key={j} className="h-8 min-w-12 rounded-sm text-center text-foreground" style={{ background: color(v) }} title={`${symbols[i]} / ${symbols[j]}: ${v?.toFixed(3) ?? "n/a"}`}>
                  {v === null ? "—" : v.toFixed(2)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 text-[11px] text-muted-foreground">Cyan = positive correlation, violet = negative; intensity = magnitude.</div>
    </div>
  );
}

/** Shift a UTC instant to the exchange's wall-clock so the chart axis shows exchange-local times. */
export function toExchangeWallClock(iso: string, timeZone: string): number {
  const d = new Date(iso);
  const parts = new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })
    .formatToParts(d)
    .reduce<Record<string, string>>((acc, p) => ((acc[p.type] = p.value), acc), {});
  return Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second) / 1000;
}
