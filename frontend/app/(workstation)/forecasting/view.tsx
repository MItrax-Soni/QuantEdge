"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BrainCircuit, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { EmptyState, ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel, ResearchDisclaimer, Signed, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentPicker } from "@/components/qe/instrument-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, fmtNum, fmtPct, relTime } from "@/lib/format";
import { useInstrumentMap } from "@/lib/hooks";
import { BASELINE_LABEL, MODEL_LABEL, type ModelMetricsResponse, TARGET_LABEL } from "@/lib/models";
import type { Instrument, ModelRow, Prediction } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Horizontal interval bar with zero marker: interval low/high and the point estimate. */
function IntervalBar({ low, high, point }: { low: number; high: number; point: number }) {
  const span = Math.max(Math.abs(low), Math.abs(high), Math.abs(point)) * 1.15 || 0.01;
  const pos = (v: number) => `${((v + span) / (2 * span)) * 100}%`;
  return (
    <div className="space-y-1" role="img" aria-label={`Interval ${fmtPct(low)} to ${fmtPct(high)}, point ${fmtPct(point)}`}>
      <div className="relative h-7 rounded bg-muted/40">
        <div className="absolute inset-y-0 w-px bg-muted-foreground/60" style={{ left: pos(0) }} />
        <div className="absolute inset-y-2 rounded bg-primary/25" style={{ left: pos(low), width: `calc(${pos(high)} - ${pos(low)})` }} />
        <div className="absolute inset-y-1 w-0.5 rounded bg-primary" style={{ left: pos(point) }} />
      </div>
      <div className="num flex justify-between text-[11px] text-muted-foreground">
        <span>{fmtPct(-span, 1)}</span>
        <span>0</span>
        <span>{fmtPct(span, 1)}</span>
      </div>
    </div>
  );
}

function PredictionCard({ p, model, inst, metrics }: { p: Prediction; model: ModelRow; inst?: Instrument; metrics?: ModelMetricsResponse }) {
  const ev = metrics?.metrics;
  return (
    <div className="space-y-3">
      {!model.is_promoted && (
        <div className="flex gap-2 rounded-md border border-warning/30 bg-warning/5 p-3 text-xs">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <span>
            This model <strong>did not beat its naive baselines</strong> in walk-forward validation ({model.promotion_reason}). Treat this output as uninformative.
          </span>
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="rounded-md border bg-panel/60 p-4">
          <div className="label-caps">
            {inst?.symbol ?? `#${p.instrument_id}`} · {p.horizon}-session {TARGET_LABEL[p.target]?.toLowerCase()}
          </div>
          {p.target === "return" && (
            <>
              <div className="mt-2 text-3xl font-semibold">
                <Signed value={p.predicted_return} />
              </div>
              {p.interval_low !== null && p.interval_high !== null && (
                <div className="num mt-1 text-xs text-muted-foreground">
                  {fmtPct(p.interval_level, 0)} interval: {fmtPct(p.interval_low, 2, true)} to {fmtPct(p.interval_high, 2, true)}
                </div>
              )}
            </>
          )}
          {p.target === "direction" && (
            <>
              <div className="num mt-2 text-3xl font-semibold">{fmtPct(p.probability_up, 1)}</div>
              <div className="text-xs text-muted-foreground">estimated probability of a positive {p.horizon}-session return</div>
              <div className="num mt-1 text-xs text-muted-foreground">Training base rate (up): {fmtPct((ev?.baselines.base_rate as Record<string, number> | undefined)?.base_rate_up, 1)}</div>
            </>
          )}
          {p.target === "volatility" && (
            <>
              <div className="num mt-2 text-3xl font-semibold">{fmtPct(p.predicted_volatility, 1)}</div>
              <div className="text-xs text-muted-foreground">annualized realized volatility over the next {p.horizon} sessions</div>
              {p.interval_low !== null && (
                <div className="num mt-1 text-xs text-muted-foreground">
                  {fmtPct(p.interval_level, 0)} interval: {fmtPct(p.interval_low, 1)} to {fmtPct(p.interval_high, 1)}
                </div>
              )}
            </>
          )}
          <div className="mt-3 text-[11px] text-muted-foreground">
            Features as of close {fmtDate(p.as_of_date)} · generated {relTime(p.created_at)}
          </div>
        </div>
        <div className="space-y-3 rounded-md border bg-panel/60 p-4">
          {p.target === "return" && p.interval_low !== null && p.interval_high !== null && p.predicted_return !== null && (
            <IntervalBar low={p.interval_low} high={p.interval_high} point={p.predicted_return} />
          )}
          <KeyValues
            items={[
              ["Model", `${MODEL_LABEL[model.model_type] ?? model.model_type} v${model.version}`],
              ["Validation", `${ev?.n_folds ?? "—"}-fold expanding walk-forward, ${fmtNum(ev?.oos_rows, 0)} OOS rows`],
              [
                "OOS vs baselines",
                ev
                  ? p.target === "direction"
                    ? `AUC ${fmtNum(ev.model.roc_auc, 3)} · Brier ${fmtNum(ev.model.brier, 4)} vs base rate ${fmtNum((ev.baselines.base_rate as Record<string, number>)?.brier, 4)}`
                    : `RMSE ${fmtNum(ev.model.rmse, 4)} vs ${Object.entries(ev.baselines)
                        .filter(([, v]) => v && typeof v === "object")
                        .map(([k, v]) => `${BASELINE_LABEL[k] ?? k} ${fmtNum((v as Record<string, number>).rmse, 4)}`)
                        .join(", ")}`
                  : "—",
              ],
              ["Interval method", p.interval_level ? "Empirical quantiles of out-of-sample residuals (not a guarantee of coverage)" : "n/a"],
              ["Training data", `${fmtDate(model.data_start)} → ${fmtDate(model.data_end)}`],
            ]}
          />
        </div>
      </div>
    </div>
  );
}

export function ForecastingView() {
  const { market } = useMarket();
  const params = useSearchParams();
  const qc = useQueryClient();
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelRow[]>("/models", { limit: 100 }) });
  const ready = useMemo(() => models.data?.filter((m) => m.status === "ready") ?? [], [models.data]);
  const [pickedModel, setModelId] = useState<string>(params.get("model") ?? "");
  const modelId = pickedModel || (ready.length ? String((ready.find((m) => m.is_promoted) ?? ready[0]).id) : "");
  const pre = params.get("instrument");
  const preset = useQuery({ queryKey: ["instrument-batch", pre], enabled: Boolean(pre), queryFn: () => api.get<Instrument[]>("/instruments/batch", { ids: pre! }) });
  const [picked, setInstrument] = useState<Instrument | null>(null);
  const instrument = picked ?? preset.data?.[0] ?? null;
  const [latest, setLatest] = useState<Prediction | null>(null);
  const model = ready.find((m) => String(m.id) === modelId);
  const metrics = useQuery({ queryKey: ["model-metrics", model?.id], enabled: Boolean(model), queryFn: () => api.get<ModelMetricsResponse>(`/models/${model!.id}/metrics`) });
  const history = useQuery({ queryKey: ["predictions", model?.id], enabled: Boolean(model), queryFn: () => api.get<Prediction[]>(`/models/${model!.id}/predictions`, { limit: 100 }) });
  const imap = useInstrumentMap([...(history.data?.map((p) => p.instrument_id) ?? []), ...(model?.instrument_ids ?? [])]);
  const modelMarket = model ? imap.data?.[model.instrument_ids[0]]?.country : undefined;
  const predict = useMutation({
    mutationFn: () => api.post<Prediction>(`/models/${model!.id}/predict`, { instrument_id: instrument!.id }),
    onSuccess: (p) => {
      setLatest(p);
      qc.invalidateQueries({ queryKey: ["predictions", model?.id] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="AI Forecasting"
        description="Generate a forecast from a trained model with its uncertainty and validation context. Forecasts are statistical estimates from historical patterns — most short-horizon return forecasts are barely better than naive baselines."
        actions={
          <Button asChild size="sm" variant="outline">
            <Link href="/model-lab">
              <BrainCircuit /> Model Lab
            </Link>
          </Button>
        }
      />
      <ResearchDisclaimer>{metrics.data?.disclaimer}</ResearchDisclaimer>
      {models.isLoading ? <LoadingBlock /> : models.isError ? <ErrorNote error={models.error} /> : ready.length === 0 ? (
        <EmptyState icon={<BrainCircuit className="size-6" />} title="No trained models" description="Train and evaluate a model in the Model Lab first." action={<Button asChild size="sm"><Link href="/model-lab">Open Model Lab</Link></Button>} />
      ) : (
        <>
          <Panel title="Generate forecast">
            <div className="flex flex-wrap items-end gap-3">
              <div className="space-y-1">
                <Label htmlFor="fc-model" className="text-xs">Model</Label>
                <Select value={modelId} onValueChange={(v) => { setModelId(v); setLatest(null); }}>
                  <SelectTrigger id="fc-model" className="h-8 w-80">
                    <SelectValue placeholder="Select model" />
                  </SelectTrigger>
                  <SelectContent>
                    {ready.map((m) => (
                      <SelectItem key={m.id} value={String(m.id)}>
                        {m.name} {m.is_promoted ? "✓" : "(not promoted)"}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Instrument</Label>
                <InstrumentPicker value={instrument} onChange={(i) => { setInstrument(i); setLatest(null); }} market={modelMarket ?? market} className="w-64" />
              </div>
              <Button onClick={() => predict.mutate()} disabled={!model || !instrument || predict.isPending}>
                {predict.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />} Forecast
              </Button>
              {model && (
                <div className="text-xs text-muted-foreground">
                  {TARGET_LABEL[model.target]} · {model.horizon} sessions · trained on {model.instrument_ids.map((i) => imap.data?.[i]?.symbol ?? i).join(", ")}
                </div>
              )}
            </div>
            {model && instrument && !model.instrument_ids.includes(instrument.id) && (
              <p className="mt-2 text-[11px] text-warning">{instrument.symbol} was not in this model&apos;s training set; validation metrics may not transfer to it.</p>
            )}
          </Panel>
          {latest && model && <PredictionCard p={latest} model={model} inst={instrument ?? undefined} metrics={metrics.data} />}
          {model && (
            <Panel title="Prediction history" subtitle="Matured predictions are scored against realized outcomes on the same basis">
              {history.isLoading ? <LoadingBlock /> : history.isError ? <ErrorNote error={history.error} /> : (
                <DataTable
                  rows={history.data!}
                  rowKey={(p) => p.id}
                  maxHeight={420}
                  empty={<div className="py-6 text-center text-xs text-muted-foreground">No predictions yet for this model.</div>}
                  columns={[
                    { key: "sym", header: "Symbol", cell: (p) => <span className="font-mono">{imap.data?.[p.instrument_id]?.symbol ?? p.instrument_id}</span> },
                    { key: "asof", header: "As of", sort: (p) => p.as_of_date, cell: (p) => fmtDate(p.as_of_date) },
                    { key: "h", header: "h", align: "right", cell: (p) => p.horizon },
                    {
                      key: "pred",
                      header: "Forecast",
                      align: "right",
                      cell: (p) => (p.target === "return" ? <Signed value={p.predicted_return} /> : p.target === "direction" ? `P(up) ${fmtPct(p.probability_up, 1)}` : fmtPct(p.predicted_volatility, 1)),
                    },
                    { key: "int", header: "Interval", align: "right", cell: (p) => (p.interval_low !== null ? `${fmtPct(p.interval_low, 1)} … ${fmtPct(p.interval_high, 1)}` : "—") },
                    {
                      key: "act",
                      header: "Realized",
                      align: "right",
                      cell: (p) => (p.resolved_date ? (p.target === "volatility" ? fmtPct(p.actual_volatility, 1) : <Signed value={p.actual_return} />) : <span className="text-muted-foreground">pending</span>),
                    },
                    {
                      key: "hit",
                      header: "Outcome",
                      align: "right",
                      cell: (p) => {
                        if (!p.resolved_date) return <StatusBadge status="queued" label="open" />;
                        if (p.target === "volatility") return <span className="text-muted-foreground">err {fmtPct((p.predicted_volatility ?? 0) - (p.actual_volatility ?? 0), 1)}</span>;
                        const predUp = p.target === "direction" ? (p.probability_up ?? 0.5) >= 0.5 : (p.predicted_return ?? 0) > 0;
                        const hit = predUp === (p.actual_return ?? 0) > 0;
                        const inside = p.interval_low !== null && p.actual_return !== null && p.actual_return >= p.interval_low && p.actual_return <= (p.interval_high ?? Infinity);
                        return (
                          <span className="flex items-center justify-end gap-1">
                            <Badge variant="outline" className={cn("font-normal", hit ? "text-positive" : "text-negative")}>{hit ? "direction ✓" : "direction ✗"}</Badge>
                            {p.interval_low !== null && <Badge variant="outline" className="font-normal text-muted-foreground">{inside ? "in interval" : "outside"}</Badge>}
                          </span>
                        );
                      },
                    },
                    { key: "res", header: "Resolved", align: "right", cell: (p) => fmtDate(p.resolved_date) },
                  ]}
                />
              )}
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
