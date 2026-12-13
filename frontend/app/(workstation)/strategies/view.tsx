"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Copy, History, Plus, Save, Trash2, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel } from "@/components/qe/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime, relTime } from "@/lib/format";
import type { Strategy, StrategyConfig, StrategyType, StrategyVersion } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Draft {
  name: string;
  description: string;
  strategy_type: string;
  config: StrategyConfig;
}

function defaultConfig(t: StrategyType): StrategyConfig {
  return {
    params: Object.fromEntries(Object.entries(t.params).map(([k, p]) => [k, p.default])),
    sizing_method: "equal_weight",
    position_fraction: 1,
    max_exposure: 1,
    stop_loss_pct: null,
    take_profit_pct: null,
    rebalance: "on_signal",
  };
}

function NumField({ id, label, value, onChange, min, max, step, hint, allowEmpty }: { id: string; label: string; value: number | null; onChange: (v: number | null) => void; min?: number; max?: number; step?: number; hint?: string; allowEmpty?: boolean }) {
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs">
        {label}
      </Label>
      <Input
        id={id}
        type="number"
        className="num h-8"
        value={value ?? ""}
        min={min}
        max={max}
        step={step}
        placeholder={allowEmpty ? "off" : undefined}
        onChange={(e) => onChange(e.target.value === "" ? (allowEmpty ? null : (min ?? 0)) : Number(e.target.value))}
      />
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

function StrategyForm({ draft, setDraft, catalog, lockType }: { draft: Draft; setDraft: (d: Draft) => void; catalog: StrategyType[]; lockType?: boolean }) {
  const t = catalog.find((c) => c.type === draft.strategy_type);
  const cfg = draft.config;
  const setCfg = (patch: Partial<StrategyConfig>) => setDraft({ ...draft, config: { ...cfg, ...patch } });
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor="s-name" className="text-xs">
            Name
          </Label>
          <Input id="s-name" className="h-8" value={draft.name} maxLength={120} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="sl-type" className="text-xs">Strategy type</Label>
          <Select
            value={draft.strategy_type}
            disabled={lockType}
            onValueChange={(v) => {
              const nt = catalog.find((c) => c.type === v)!;
              setDraft({ ...draft, strategy_type: v, config: defaultConfig(nt) });
            }}
          >
            <SelectTrigger id="sl-type" className="h-8 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {catalog.map((c) => (
                <SelectItem key={c.type} value={c.type}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {lockType && <p className="text-[11px] text-muted-foreground">Type is fixed for a saved strategy; clone or create a new one to change it.</p>}
        </div>
      </div>
      {t && (
        <div className="rounded-md border bg-panel/60 p-3 text-xs">
          <p className="text-muted-foreground">{t.description}</p>
          <KeyValues className="mt-2" items={[["Entry", t.entry_logic], ["Exit", t.exit_logic], ["Direction", "Long-only (no shorting in the MVP)"]]} />
        </div>
      )}
      {t && (
        <div>
          <div className="label-caps mb-2">Parameters</div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(t.params).map(([k, p]) => (
              <NumField
                key={k}
                id={`p-${k}`}
                label={k.replace(/_/g, " ")}
                value={cfg.params[k] ?? p.default}
                min={p.min}
                max={p.max}
                step={p.kind === "int" ? 1 : 0.01}
                hint={`${p.description} (${p.min}–${p.max})`}
                onChange={(v) => setCfg({ params: { ...cfg.params, [k]: v ?? p.default } })}
              />
            ))}
          </div>
        </div>
      )}
      <div>
        <div className="label-caps mb-2">Sizing &amp; risk</div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div className="space-y-1">
            <Label htmlFor="sl-sizing" className="text-xs">Sizing method</Label>
            <Select value={cfg.sizing_method} onValueChange={(v) => setCfg({ sizing_method: v as StrategyConfig["sizing_method"] })}>
              <SelectTrigger id="sl-sizing" className="h-8 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="equal_weight">Equal weight across instruments</SelectItem>
                <SelectItem value="fixed_fraction">Fixed fraction of equity per position</SelectItem>
              </SelectContent>
            </Select>
          </div>
          {cfg.sizing_method === "fixed_fraction" && (
            <NumField id="pf" label="Position fraction" value={cfg.position_fraction} min={0.01} max={1} step={0.01} hint="Share of equity per new position" onChange={(v) => setCfg({ position_fraction: v })} />
          )}
          <NumField id="mx" label="Max gross exposure" value={cfg.max_exposure} min={0.05} max={1} step={0.05} hint="1 = fully invested, no leverage" onChange={(v) => setCfg({ max_exposure: v })} />
          <NumField id="sl" label="Stop-loss (fraction)" value={cfg.stop_loss_pct} min={0.005} max={0.9} step={0.005} allowEmpty hint="e.g. 0.08 = exit after an 8% close-to-cost loss" onChange={(v) => setCfg({ stop_loss_pct: v })} />
          <NumField id="tp" label="Take-profit (fraction)" value={cfg.take_profit_pct} min={0.005} max={5} step={0.005} allowEmpty hint="Evaluated on closes; exit next open" onChange={(v) => setCfg({ take_profit_pct: v })} />
        </div>
      </div>
      <div className="space-y-1">
        <Label htmlFor="s-desc" className="text-xs">
          Notes
        </Label>
        <Textarea id="s-desc" rows={2} maxLength={2000} value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
      </div>
    </div>
  );
}

export function StrategiesView() {
  const qc = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const catalog = useQuery({ queryKey: ["strategy-catalog"], queryFn: () => api.get<StrategyType[]>("/strategies/catalog"), staleTime: Infinity });
  const list = useQuery({ queryKey: ["strategies"], queryFn: () => api.get<Strategy[]>("/strategies", { limit: 100 }) });
  const [picked, setSelected] = useState<number | null>(params.get("id") ? Number(params.get("id")) : null);
  const selected = list.data?.some((x) => x.id === picked) ? picked : (list.data?.[0]?.id ?? null);
  const detail = useQuery({
    queryKey: ["strategy", selected],
    enabled: selected !== null,
    queryFn: () => api.get<{ strategy: Strategy; versions: StrategyVersion[] }>(`/strategies/${selected}`),
  });
  // Edits are tied to the strategy version they started from; a new version (or selection) discards them.
  const [edit, setEdit] = useState<{ key: string; d: Draft } | null>(null);
  const srv = detail.data?.strategy;
  const editKey = srv ? `${srv.id}-${srv.version}` : "";
  const draft: Draft | null = edit && edit.key === editKey ? edit.d : srv ? { name: srv.name, description: srv.description ?? "", strategy_type: srv.strategy_type, config: { ...srv.config } } : null;
  const setDraft = (d: Draft) => setEdit({ key: editKey, d });
  const [createOpen, setCreateOpen] = useState(false);
  const [newDraft, setNewDraft] = useState<Draft | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);


  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["strategies"] });
    qc.invalidateQueries({ queryKey: ["strategy"] });
  };
  const create = useMutation({
    mutationFn: (d: Draft) => api.post<Strategy>("/strategies", { name: d.name, description: d.description || null, strategy_type: d.strategy_type, config: d.config }),
    onSuccess: (s) => {
      invalidate();
      setSelected(s.id);
      setCreateOpen(false);
      toast.success(`Strategy “${s.name}” created (v1)`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const save = useMutation({
    mutationFn: (d: Draft) => api.put<Strategy>(`/strategies/${selected}`, { name: d.name, description: d.description || null, config: d.config }),
    onSuccess: (s) => {
      invalidate();
      toast.success(`Saved — now version ${s.version}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const clone = useMutation({
    mutationFn: () => api.post<Strategy>(`/strategies/${selected}/clone`),
    onSuccess: (s) => {
      invalidate();
      setSelected(s.id);
      toast.success(`Cloned as “${s.name}”`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const del = useMutation({
    mutationFn: () => api.del(`/strategies/${selected}`),
    onSuccess: () => {
      setSelected(null);
      setConfirmDelete(false);
      invalidate();
      toast.success("Strategy deleted (past backtests keep their frozen configuration)");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const openCreate = (type?: string) => {
    const t = catalog.data?.find((c) => c.type === type) ?? catalog.data?.[0];
    if (!t) return;
    setNewDraft({ name: `${t.name} strategy`, description: "", strategy_type: t.type, config: defaultConfig(t) });
    setCreateOpen(true);
  };
  const s = detail.data?.strategy;
  const dirty = Boolean(s && draft && JSON.stringify({ n: draft.name, d: draft.description, c: draft.config }) !== JSON.stringify({ n: s.name, d: s.description ?? "", c: s.config }));

  return (
    <div className="space-y-4">
      <PageHeader
        title="Strategy Lab"
        description="Configure rule-based, long-only strategies. Every saved change creates an immutable version so backtests stay reproducible."
        actions={
          <Button size="sm" onClick={() => openCreate()} disabled={!catalog.data}>
            <Plus /> New strategy
          </Button>
        }
      />
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>New strategy</DialogTitle>
            <DialogDescription>Parameters are validated by the backend against each strategy&apos;s allowed ranges.</DialogDescription>
          </DialogHeader>
          {newDraft && catalog.data && <StrategyForm draft={newDraft} setDraft={setNewDraft} catalog={catalog.data} />}
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => newDraft && create.mutate(newDraft)} disabled={!newDraft?.name.trim() || create.isPending}>
              Create
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <div className="grid gap-3 lg:grid-cols-[260px_minmax(0,1fr)]">
        <div className="space-y-3">
          <Panel title="My strategies" bodyClassName="p-2">
            {list.isLoading ? <LoadingBlock /> : list.isError ? <ErrorNote error={list.error} /> : list.data!.length === 0 ? (
              <div className="px-2 py-4 text-center text-xs text-muted-foreground">No strategies yet.</div>
            ) : (
              <ul className="space-y-0.5">
                {list.data!.map((x) => (
                  <li key={x.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(x.id)}
                      className={cn("w-full rounded-md px-2 py-1.5 text-left hover:bg-accent/50", x.id === selected && "bg-primary/10")}
                      aria-current={x.id === selected}
                    >
                      <div className="truncate text-sm">{x.name}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {catalog.data?.find((c) => c.type === x.strategy_type)?.name ?? x.strategy_type} · v{x.version} · {relTime(x.updated_at)}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Catalogue" subtitle="Built-in rule-based strategies" bodyClassName="p-2">
            <ul className="space-y-1">
              {catalog.data?.map((c) => (
                <li key={c.type} className="rounded-md px-2 py-1.5 hover:bg-accent/40">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm">{c.name}</span>
                    <Button size="xs" variant="ghost" onClick={() => openCreate(c.type)} aria-label={`Create ${c.name} strategy`}>
                      <Plus />
                    </Button>
                  </div>
                  <p className="line-clamp-2 text-[11px] text-muted-foreground">{c.description}</p>
                </li>
              ))}
            </ul>
            <p className="px-2 pt-2 text-[11px] text-muted-foreground">An ML-signal strategy is planned but not yet available; model forecasts are research outputs only.</p>
          </Panel>
        </div>

        {list.data?.length === 0 ? (
          <EmptyState icon={<Workflow className="size-6" />} title="Create your first strategy" description="Pick a template from the catalogue, adjust its parameters, then backtest it." action={<Button size="sm" onClick={() => openCreate()}>New strategy</Button>} />
        ) : detail.isLoading || !draft ? (
          <LoadingBlock rows={10} />
        ) : detail.isError ? (
          <ErrorNote error={detail.error} />
        ) : (
          <div className="space-y-3">
            <Panel
              title={
                <span className="flex items-center gap-2">
                  {s!.name}
                  <Badge variant="outline" className="font-mono font-normal">
                    v{s!.version}
                  </Badge>
                  {dirty && <Badge className="bg-warning/15 font-normal text-warning">unsaved</Badge>}
                </span>
              }
              subtitle={`Updated ${fmtDateTime(s!.updated_at)}`}
              actions={
                <>
                  <Button size="sm" variant="outline" onClick={() => clone.mutate()} disabled={clone.isPending}>
                    <Copy /> Clone
                  </Button>
                  <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
                    <DialogTrigger asChild>
                      <Button size="icon-sm" variant="ghost" aria-label="Delete strategy">
                        <Trash2 />
                      </Button>
                    </DialogTrigger>
                    <DialogContent className="sm:max-w-sm">
                      <DialogHeader>
                        <DialogTitle>Delete “{s!.name}”?</DialogTitle>
                        <DialogDescription>Its versions are removed. Completed backtests keep their frozen configuration snapshot.</DialogDescription>
                      </DialogHeader>
                      <DialogFooter>
                        <Button variant="outline" onClick={() => setConfirmDelete(false)}>
                          Cancel
                        </Button>
                        <Button variant="destructive" onClick={() => del.mutate()} disabled={del.isPending}>
                          Delete
                        </Button>
                      </DialogFooter>
                    </DialogContent>
                  </Dialog>
                  <Button size="sm" variant="outline" onClick={() => save.mutate(draft)} disabled={!dirty || save.isPending}>
                    <Save /> Save version
                  </Button>
                  <Button size="sm" onClick={() => router.push(`/backtests?strategy=${s!.id}`)} disabled={dirty} title={dirty ? "Save first" : undefined}>
                    <BarChart3 /> Backtest
                  </Button>
                </>
              }
            >
              {catalog.data && <StrategyForm draft={draft} setDraft={setDraft} catalog={catalog.data} lockType />}
            </Panel>
            <Panel title={<span className="flex items-center gap-1.5"><History className="size-3.5" /> Version history</span>} subtitle="Each backtest references the exact version it ran">
              <ul className="divide-y text-xs">
                {detail.data!.versions.map((v) => (
                  <li key={v.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
                    <Badge variant="outline" className="font-mono">
                      v{v.version}
                    </Badge>
                    <span className="text-muted-foreground">{fmtDateTime(v.created_at)}</span>
                    <span className="num min-w-0 flex-1 truncate font-mono text-[11px] text-muted-foreground">
                      {Object.entries(v.config.params).map(([k, x]) => `${k}=${x}`).join(" · ")} · {v.config.sizing_method}
                      {v.config.stop_loss_pct ? ` · SL ${v.config.stop_loss_pct}` : ""}
                      {v.config.take_profit_pct ? ` · TP ${v.config.take_profit_pct}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[11px] text-muted-foreground">
                Backtests of this strategy: <Link className="text-primary hover:underline" href="/backtests">Backtesting</Link>
              </p>
            </Panel>
          </div>
        )}
      </div>
    </div>
  );
}
