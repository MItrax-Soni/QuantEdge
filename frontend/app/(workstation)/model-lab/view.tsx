"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FlaskConical, Loader2, Play, Trash2, XCircle } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { CHART } from "@/components/qe/charts";
import { EmptyState, ErrorNote, JobProgress, KeyValues, LoadingBlock, PageHeader, Panel, ResearchDisclaimer, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentMultiPicker } from "@/components/qe/instrument-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, fmtInt, fmtNum, fmtPct, isoDaysAgo, relTime, todayIso } from "@/lib/format";
import { useInstrumentMap, useJob } from "@/lib/hooks";
import { BASELINE_LABEL, METRIC_COLUMNS, MODEL_LABEL, type MetricMap, type ModelCatalog, type ModelMetricsResponse, TARGET_LABEL } from "@/lib/models";
import type { Accepted, Instrument, ModelRow } from "@/lib/types";
import { cn } from "@/lib/utils";

const tooltipStyle = { background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 6, fontSize: 11 };

function fmtMetric(v: number | null | undefined, pct?: boolean) {
  return pct ? fmtPct(v, 1) : fmtNum(v, 4);
}

function TrainForm({ catalog, onStarted }: { catalog: ModelCatalog; onStarted: (a: Accepted) => void }) {
  const { market } = useMarket();
  const [modelType, setModelType] = useState("xgboost");
  const [target, setTarget] = useState("return");
  const [horizon, setHorizon] = useState("5");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [start, setStart] = useState(isoDaysAgo(365 * 9));
  const [end, setEnd] = useState(todayIso());
  const [seed, setSeed] = useState(42);
  const [folds, setFolds] = useState(5);
  const [hp, setHp] = useState<Record<string, number>>(catalog.default_hyperparams.xgboost ?? {});
  const [name, setName] = useState("");
  const train = useMutation({
    mutationFn: () =>
      api.post<Accepted>("/models/train", {
        model_type: modelType,
        target,
        horizon: Number(horizon),
        instrument_ids: instruments.map((i) => i.id),
        start_date: start,
        end_date: end,
        seed,
        n_folds: folds,
        hyperparams: hp,
        name: name.trim() || null,
      }),
    onSuccess: onStarted,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const volInvalid = target === "volatility" && horizon === "1";
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        train.mutate();
      }}
    >
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="ml-model" className="text-xs">Model</Label>
          <Select
            value={modelType}
            onValueChange={(v) => {
              setModelType(v);
              setHp({ ...(catalog.default_hyperparams[v] ?? {}) });
            }}
          >
            <SelectTrigger id="ml-model" className="h-8 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {catalog.model_types.map((m) => (
                <SelectItem key={m} value={m}>
                  {MODEL_LABEL[m] ?? m}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="model-lab-target" className="text-xs">Target</Label>
          <Select value={target} onValueChange={setTarget}>
            <SelectTrigger id="model-lab-target" className="h-8 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.keys(catalog.targets).map((t) => (
                <SelectItem key={t} value={t}>
                  {TARGET_LABEL[t] ?? t}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>
      <p className="text-[11px] text-muted-foreground">{catalog.targets[target]}</p>
      <div className="grid grid-cols-3 gap-3">
        <div className="space-y-1">
          <Label htmlFor="model-lab-horizon-sessions" className="text-xs">Horizon (sessions)</Label>
          <Select value={horizon} onValueChange={setHorizon}>
            <SelectTrigger id="model-lab-horizon-sessions" className="h-8 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {catalog.horizons.map((h) => (
                <SelectItem key={h} value={String(h)}>
                  {h}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="model-lab-walk-forward-folds" className="text-xs">Walk-forward folds</Label>
          <Input id="model-lab-walk-forward-folds" type="number" className="num h-8" min={3} max={8} value={folds} onChange={(e) => setFolds(Number(e.target.value))} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="model-lab-seed" className="text-xs">Seed</Label>
          <Input id="model-lab-seed" type="number" className="num h-8" min={0} value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
        </div>
      </div>
      {volInvalid && <p className="text-[11px] text-negative">Volatility targets need a horizon of at least 5 sessions.</p>}
      <div className="space-y-1">
        <Label className="text-xs">Training instruments (1–10, one market)</Label>
        <InstrumentMultiPicker value={instruments} onChange={setInstruments} market={market} max={10} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="model-lab-data-start" className="text-xs">Data start</Label>
          <Input id="model-lab-data-start" type="date" className="h-8" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="model-lab-data-end" className="text-xs">Data end</Label>
          <Input id="model-lab-data-end" type="date" className="h-8" value={end} max={todayIso()} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      {Object.keys(hp).length > 0 && (
        <div>
          <div className="label-caps mb-1.5">Hyperparameters</div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {Object.entries(hp).map(([k, v]) => (
              <div key={k} className="space-y-0.5">
                <Label htmlFor={`hp-${k}`} className="font-mono text-[11px] text-muted-foreground">
                  {k}
                </Label>
                <Input id={`hp-${k}`} type="number" step="any" className="num h-7 text-xs" value={v} onChange={(e) => setHp({ ...hp, [k]: Number(e.target.value) })} />
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="space-y-1">
        <Label htmlFor="model-lab-name-optional" className="text-xs">Name (optional)</Label>
        <Input id="model-lab-name-optional" className="h-8" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
      </div>
      <p className="text-[11px] text-muted-foreground">
        Features: {catalog.feature_version} ({catalog.features.length} causal features). Expanding-window walk-forward with a purge gap equal to the horizon; scaling is fit on each training fold only.
        {(modelType === "lstm" || modelType === "tcn") && " Neural models train on CPU and can take several minutes."}
      </p>
      <Button type="submit" className="w-full" disabled={instruments.length === 0 || volInvalid || train.isPending}>
        {train.isPending ? <Loader2 className="animate-spin" /> : <Play />} Train &amp; evaluate
      </Button>
    </form>
  );
}

function MetricsVsBaselines({ ev, target }: { ev: NonNullable<ModelMetricsResponse["metrics"]>; target: string }) {
  const cols = METRIC_COLUMNS[target] ?? [];
  const rows: { name: string; m: MetricMap; isModel?: boolean }[] = [
    { name: "Model (out-of-sample)", m: ev.model, isModel: true },
    ...Object.entries(ev.baselines)
      .filter(([, v]) => v && typeof v === "object")
      .map(([k, v]) => ({ name: BASELINE_LABEL[k] ?? k, m: v as MetricMap })),
  ];
  const au = ev.baselines.always_up_directional_accuracy;
  return (
    <div className="space-y-2">
      <DataTable
        rows={rows}
        rowKey={(r) => r.name}
        columns={[
          { key: "n", header: "Predictor", cell: (r) => <span className={cn(r.isModel && "font-semibold text-primary")}>{r.name}</span> },
          ...cols.map((c) => ({
            key: c.key,
            header: `${c.label}${c.lowerBetter ? " ↓" : " ↑"}`,
            align: "right" as const,
            cell: (r: { m: MetricMap; isModel?: boolean }) => {
              const v = r.m[c.key];
              const bestBase = rows.filter((x) => !x.isModel).map((x) => x.m[c.key]).filter((x): x is number => typeof x === "number");
              const beats = r.isModel && typeof v === "number" && bestBase.length > 0 && (c.lowerBetter ? v < Math.min(...bestBase) : v > Math.max(...bestBase));
              return <span className={cn(r.isModel && typeof v === "number" && bestBase.length > 0 && (beats ? "text-positive" : "text-warning"))}>{fmtMetric(v, c.pct)}</span>;
            },
          })),
        ]}
      />
      {typeof au === "number" && <p className="text-[11px] text-muted-foreground">Always-up directional accuracy (naive): {fmtPct(au, 1)}. Return metrics are on forward log returns.</p>}
    </div>
  );
}

function ModelDetail({ model, onDeleted }: { model: ModelRow; onDeleted: () => void }) {
  const q = useQuery({ queryKey: ["model-metrics", model.id], enabled: model.status === "ready", queryFn: () => api.get<ModelMetricsResponse>(`/models/${model.id}/metrics`) });
  const imap = useInstrumentMap(model.instrument_ids);
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const del = useMutation({
    mutationFn: () => api.del(`/models/${model.id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["models"] });
      setConfirm(false);
      toast.success("Model deleted");
      onDeleted();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const ev = q.data?.metrics;
  const sym = (id: number | string) => imap.data?.[Number(id)]?.symbol ?? `#${id}`;
  const scatter = useMemo(() => (ev?.oos_sample ?? []).map((p) => ({ x: p.predicted, y: p.actual })), [ev]);
  const curves = ev?.folds.filter((f) => f.training_curve?.length) ?? [];

  return (
    <Panel
      title={
        <span className="flex flex-wrap items-center gap-2">
          {model.name}
          <StatusBadge status={model.status} />
          {model.status === "ready" && (model.is_promoted ? <Badge className="bg-positive/15 text-positive">promoted</Badge> : <Badge variant="outline" className="text-warning">not promoted</Badge>)}
        </span>
      }
      subtitle={`${MODEL_LABEL[model.model_type] ?? model.model_type} · ${TARGET_LABEL[model.target]} · h=${model.horizon} · v${model.version} · ${model.instrument_ids.map(sym).join(", ")}`}
      actions={
        <>
          {model.status === "ready" && (
            <Button asChild size="sm" variant="outline">
              <Link href={`/forecasting?model=${model.id}`}>Forecast</Link>
            </Button>
          )}
          <Dialog open={confirm} onOpenChange={setConfirm}>
            <DialogTrigger asChild>
              <Button size="icon-sm" variant="ghost" aria-label="Delete model" disabled={model.status === "queued" || model.status === "running"}>
                <Trash2 />
              </Button>
            </DialogTrigger>
            <DialogContent className="sm:max-w-sm">
              <DialogHeader>
                <DialogTitle>Delete model “{model.name}”?</DialogTitle>
                <DialogDescription>The registry entry, artifact and stored predictions are removed.</DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <Button variant="outline" onClick={() => setConfirm(false)}>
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
    >
      {model.status === "failed" && <ErrorNote error={new Error(model.error ?? "Training failed")} title="Training failed" />}
      {(model.status === "queued" || model.status === "running") && <p className="text-xs text-muted-foreground">Training in progress…</p>}
      {model.status === "ready" && (q.isLoading ? <LoadingBlock rows={6} /> : q.isError ? <ErrorNote error={q.error} /> : ev && (
        <div className="space-y-4">
          <div className={cn("rounded-md border p-3 text-xs", model.is_promoted ? "border-positive/30 bg-positive/5" : "border-warning/30 bg-warning/5")}>
            <div className="mb-1.5 font-medium">{model.is_promoted ? "Passed promotion criteria" : "Not promoted — outputs should be treated as uninformative"}</div>
            <ul className="space-y-1">
              {ev.promotion?.checks.map((c) => (
                <li key={c.criterion} className="flex items-center gap-1.5">
                  {c.passed ? <CheckCircle2 className="size-3.5 text-positive" aria-label="passed" /> : <XCircle className="size-3.5 text-negative" aria-label="failed" />}
                  {c.criterion}
                </li>
              ))}
            </ul>
          </div>
          <Tabs defaultValue="metrics">
            <TabsList className="flex-wrap">
              <TabsTrigger value="metrics">Metrics vs baselines</TabsTrigger>
              <TabsTrigger value="folds">Folds</TabsTrigger>
              <TabsTrigger value="breakdown">Regimes &amp; instruments</TabsTrigger>
              <TabsTrigger value="oos">OOS predictions</TabsTrigger>
              <TabsTrigger value="importance">Feature importance</TabsTrigger>
              {ev.calibration && <TabsTrigger value="calibration">Calibration</TabsTrigger>}
              {curves.length > 0 && <TabsTrigger value="curves">Training curves</TabsTrigger>}
            </TabsList>
            <TabsContent value="metrics" className="mt-3 space-y-3">
              <MetricsVsBaselines ev={ev} target={model.target} />
              <KeyValues
                items={[
                  ["OOS rows", fmtInt(ev.oos_rows)],
                  ["Labelled rows", fmtInt(ev.dataset?.labelled_rows)],
                  ["Data", `${fmtDate(ev.dataset?.first_date)} → ${fmtDate(ev.dataset?.last_date)}`],
                  ["Benchmark features", ev.dataset?.benchmark_features ? "yes" : "no"],
                  ["Sessions / year", fmtNum(ev.dataset?.periods_per_year, 1)],
                  ["Prediction interval", ev.residual_quantiles ? `${fmtPct(ev.residual_quantiles.level, 0)} empirical (OOS residual quantiles ${fmtNum(ev.residual_quantiles.q05, 4)} / ${fmtNum(ev.residual_quantiles.q95, 4)})` : "n/a"],
                  ["Seed · features", `${model.config.seed ?? "—"} · ${model.feature_version}`],
                  ["Trained", relTime(model.trained_at)],
                ]}
              />
            </TabsContent>
            <TabsContent value="folds" className="mt-3">
              <DataTable
                rows={ev.folds}
                rowKey={(f) => f.fold}
                columns={[
                  { key: "f", header: "Fold", cell: (f) => f.fold },
                  { key: "tr", header: "Train", cell: (f) => `${fmtDate(f.train_start)} → ${fmtDate(f.train_end)}` },
                  { key: "te", header: "Test", cell: (f) => `${fmtDate(f.test_start)} → ${fmtDate(f.test_end)}` },
                  { key: "p", header: "Purge", align: "right", cell: (f) => f.purge_sessions },
                  { key: "n", header: "Rows tr/te", align: "right", cell: (f) => `${f.train_rows}/${f.test_rows}` },
                  ...(METRIC_COLUMNS[model.target] ?? []).map((c) => ({ key: c.key, header: c.label, align: "right" as const, cell: (f: (typeof ev.folds)[number]) => fmtMetric(f.metrics[c.key], c.pct) })),
                ]}
              />
            </TabsContent>
            <TabsContent value="breakdown" className="mt-3 space-y-3">
              {(["by_regime", "by_instrument"] as const).map((k) => {
                const data = Object.entries(ev[k] ?? {});
                return (
                  <div key={k}>
                    <div className="label-caps mb-1">{k === "by_regime" ? "By benchmark regime (200-day trend)" : "By instrument"}</div>
                    <DataTable
                      rows={data}
                      rowKey={([n]) => n}
                      empty={<div className="text-xs text-muted-foreground">Insufficient samples (≥ 50 required).</div>}
                      columns={[
                        { key: "n", header: "Slice", cell: ([n]) => (k === "by_instrument" ? <span className="font-mono">{sym(n)}</span> : n.replace("benchmark_", "")) },
                        { key: "rows", header: "n", align: "right", cell: ([, m]) => fmtInt(m.n) },
                        ...(METRIC_COLUMNS[model.target] ?? []).map((c) => ({ key: c.key, header: c.label, align: "right" as const, cell: ([, m]: [string, MetricMap]) => fmtMetric(m[c.key], c.pct) })),
                      ]}
                    />
                  </div>
                );
              })}
            </TabsContent>
            <TabsContent value="oos" className="mt-3">
              <p className="mb-2 text-[11px] text-muted-foreground">Most recent {scatter.length} out-of-sample predictions vs realized outcomes{model.target === "return" ? " (log returns)" : ""}. A useful model shows an upward slope.</p>
              <div className="h-72">
                <ResponsiveContainer>
                  <ScatterChart margin={{ top: 8, right: 16, bottom: 20, left: 8 }}>
                    <CartesianGrid stroke={CHART.grid} />
                    <XAxis type="number" dataKey="x" name="Predicted" tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => v.toFixed(3)} label={{ value: "Predicted", position: "insideBottom", offset: -10, fill: CHART.text, fontSize: 11 }} />
                    <YAxis type="number" dataKey="y" name="Actual" tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => v.toFixed(3)} />
                    <ReferenceLine y={model.target === "direction" ? undefined : 0} stroke={CHART.border} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v) => Number(v).toFixed(4)} />
                    <Scatter data={scatter} fill={CHART.cyan} fillOpacity={0.5} />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </TabsContent>
            <TabsContent value="importance" className="mt-3 grid gap-4 lg:grid-cols-2">
              {[
                { title: "Permutation importance (last fold, OOS)", data: ev.permutation_importance ?? [] },
                { title: `Native importance (${q.data?.feature_importance?.[0]?.method ?? "n/a"})`, data: q.data?.feature_importance ?? [] },
              ].map((blk) => (
                <div key={blk.title}>
                  <div className="label-caps mb-1">{blk.title}</div>
                  {blk.data.length === 0 ? (
                    <div className="text-xs text-muted-foreground">Not available for this model type.</div>
                  ) : (
                    <div style={{ height: Math.min(blk.data.length, 15) * 20 + 20 }}>
                      <ResponsiveContainer>
                        <BarChart data={[...blk.data].sort((a, b) => b.importance - a.importance).slice(0, 15)} layout="vertical" margin={{ left: 40, right: 12 }}>
                          <XAxis type="number" tick={{ fill: CHART.text, fontSize: 10 }} />
                          <YAxis type="category" dataKey="feature" width={110} tick={{ fill: CHART.text, fontSize: 10 }} />
                          <RTooltip contentStyle={tooltipStyle} formatter={(v) => Number(v).toFixed(5)} />
                          <Bar dataKey="importance" fill={CHART.violet} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>
              ))}
              <p className="text-[11px] text-muted-foreground lg:col-span-2">Importance describes what the model relied on, not causal drivers of prices.</p>
            </TabsContent>
            {ev.calibration && (
              <TabsContent value="calibration" className="mt-3">
                <p className="mb-2 text-[11px] text-muted-foreground">Mean predicted probability vs observed frequency of an up move per bin. A calibrated model lies on the diagonal.</p>
                <div className="h-64">
                  <ResponsiveContainer>
                    <LineChart data={ev.calibration} margin={{ top: 8, right: 16, bottom: 8, left: 8 }}>
                      <CartesianGrid stroke={CHART.grid} />
                      <XAxis dataKey="mean_predicted" type="number" domain={[0, 1]} tick={{ fill: CHART.text, fontSize: 10 }} />
                      <YAxis domain={[0, 1]} tick={{ fill: CHART.text, fontSize: 10 }} />
                      <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke={CHART.border} strokeDasharray="4 4" />
                      <RTooltip contentStyle={tooltipStyle} />
                      <Line dataKey="observed_frequency" stroke={CHART.cyan} dot />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </TabsContent>
            )}
            {curves.length > 0 && (
              <TabsContent value="curves" className="mt-3 grid gap-3 md:grid-cols-2">
                {curves.map((f) => (
                  <div key={f.fold}>
                    <div className="label-caps mb-1">Fold {f.fold}</div>
                    <div className="h-40">
                      <ResponsiveContainer>
                        <LineChart data={f.training_curve}>
                          <CartesianGrid stroke={CHART.grid} />
                          <XAxis dataKey="epoch" tick={{ fill: CHART.text, fontSize: 10 }} />
                          <YAxis tick={{ fill: CHART.text, fontSize: 10 }} tickFormatter={(v: number) => v.toExponential(1)} />
                          <RTooltip contentStyle={tooltipStyle} />
                          <Line dataKey="train_loss" stroke={CHART.cyan} dot={false} />
                          <Line dataKey="val_loss" stroke={CHART.amber} dot={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                ))}
              </TabsContent>
            )}
          </Tabs>
        </div>
      ))}
    </Panel>
  );
}

export function ModelLabView() {
  const { market } = useMarket();
  const qc = useQueryClient();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const catalog = useQuery({ queryKey: ["model-catalog"], queryFn: () => api.get<ModelCatalog>("/models/catalog"), staleTime: Infinity });
  const models = useQuery({
    queryKey: ["models"],
    queryFn: () => api.get<ModelRow[]>("/models", { limit: 100 }),
    refetchInterval: (q) => (q.state.data?.some((m) => m.status === "queued" || m.status === "running") ? 3000 : false),
  });
  const selected = params.get("model") ? Number(params.get("model")) : (models.data?.[0]?.id ?? null);
  const select = (id: number | null) => router.replace(id ? `${pathname}?model=${id}` : pathname, { scroll: false });
  const [jobId, setJobId] = useState<number | null>(null);
  const job = useJob(jobId, (j) => {
    qc.invalidateQueries({ queryKey: ["models"] });
    qc.invalidateQueries({ queryKey: ["model-metrics"] });
    if (j.status === "succeeded") toast.success("Model trained and evaluated");
    else toast.error(j.error ?? "Training failed");
  });
  const model = models.data?.find((m) => m.id === selected) ?? null;
  const imap = useInstrumentMap(models.data?.flatMap((m) => m.instrument_ids) ?? []);

  return (
    <div className="space-y-4">
      <PageHeader title="Model Lab" description="Train forecasting models with walk-forward validation, compare them against naive baselines and inspect where they work — or don't. Models that fail the promotion criteria are recorded, not hidden." />
      <div className="grid gap-3 xl:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
        <div className="space-y-3">
          <Panel title="Train a model">
            {catalog.isLoading ? <LoadingBlock /> : catalog.isError ? <ErrorNote error={catalog.error} /> : (
              <TrainForm
                key={market}
                catalog={catalog.data!}
                onStarted={(a) => {
                  setJobId(a.job_id);
                  select(a.entity_id);
                  qc.invalidateQueries({ queryKey: ["models"] });
                }}
              />
            )}
            {job.data && <div className="mt-3"><JobProgress job={job.data} /></div>}
          </Panel>
        </div>
        <div className="space-y-3 min-w-0">
          <Panel title="Registry" subtitle="Your trained models (comparison across same target and horizon)">
            {models.isLoading ? <LoadingBlock /> : models.isError ? <ErrorNote error={models.error} /> : (
              <DataTable
                rows={models.data!}
                rowKey={(m) => m.id}
                onRowClick={(m) => select(m.id)}
                maxHeight={300}
                empty={<EmptyState icon={<FlaskConical className="size-6" />} title="No models yet" description="Train a model to see its walk-forward evaluation." />}
                columns={[
                  { key: "name", header: "Model", sort: (m) => m.name, cell: (m) => <span className={cn("block max-w-64 truncate", m.id === selected && "font-semibold text-primary")}>{m.name}</span> },
                  { key: "type", header: "Type", sort: (m) => m.model_type, cell: (m) => MODEL_LABEL[m.model_type] ?? m.model_type },
                  { key: "target", header: "Target", sort: (m) => `${m.target}-${m.horizon}`, cell: (m) => `${m.target} · h${m.horizon}` },
                  { key: "inst", header: "Instruments", cell: (m) => <span className="font-mono text-[11px] text-muted-foreground">{m.instrument_ids.map((i) => imap.data?.[i]?.symbol ?? i).join(", ")}</span> },
                  { key: "status", header: "Status", cell: (m) => (m.status === "ready" ? (m.is_promoted ? <Badge className="bg-positive/15 text-positive">promoted</Badge> : <Badge variant="outline" className="text-muted-foreground">not promoted</Badge>) : <StatusBadge status={m.status} />) },
                  { key: "when", header: "Created", align: "right", sort: (m) => m.created_at, cell: (m) => <span className="text-muted-foreground">{relTime(m.created_at)}</span> },
                ]}
              />
            )}
          </Panel>
          {model && <ModelDetail key={model.id} model={model} onDeleted={() => select(null)} />}
        </div>
      </div>
      <ResearchDisclaimer>{catalog.data?.disclaimer}</ResearchDisclaimer>
    </div>
  );
}
