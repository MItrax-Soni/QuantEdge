"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, RefreshCw, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { ErrorNote, JobProgress, LoadingBlock, PageHeader, Panel, Signed } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtCompact, fmtDate, fmtMoney, fmtNum } from "@/lib/format";
import { useJob } from "@/lib/hooks";
import type { Accepted, Instrument, InstrumentRow } from "@/lib/types";

import { IndexTile, type MarketsOverview, MoversTable, SessionCard } from "../overview/view";

interface ProviderHit {
  provider_symbol: string;
  name: string;
  exchange: string | null;
  asset_type: string;
  already_added: boolean;
}

function AddInstrumentDialog() {
  const { market } = useMarket();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const qc = useQueryClient();
  const router = useRouter();
  const hits = useQuery({
    queryKey: ["provider-search", term],
    enabled: term.length > 0,
    queryFn: () => api.get<ProviderHit[]>("/instruments/provider-search", { q: term }),
    retry: false,
  });
  const exchangeFor = (h: ProviderHit): "NSE" | "BSE" | "NYSE" | "NASDAQ" | null => {
    if (h.provider_symbol.endsWith(".NS")) return "NSE";
    if (h.provider_symbol.endsWith(".BO")) return "BSE";
    const ex = (h.exchange ?? "").toUpperCase();
    if (["NMS", "NGM", "NCM", "NASDAQ"].includes(ex)) return "NASDAQ";
    if (["NYQ", "NYSE", "ASE", "PCX", "BTS"].includes(ex)) return "NYSE";
    return null;
  };
  const add = useMutation({
    mutationFn: (h: ProviderHit) =>
      api.post<Instrument>("/instruments", {
        provider_symbol: h.provider_symbol,
        company_name: h.name || h.provider_symbol,
        exchange: exchangeFor(h),
        asset_type: h.asset_type === "etf" ? "etf" : "equity",
      }),
    onSuccess: (inst) => {
      toast.success(`${inst.symbol} added with verified provider history`);
      qc.invalidateQueries({ queryKey: ["universe"] });
      qc.invalidateQueries({ queryKey: ["provider-search"] });
      setOpen(false);
      router.push(`/research/${inst.id}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline">
          <Plus /> Add instrument
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add an instrument</DialogTitle>
          <DialogDescription>
            Search the data provider. An instrument is only activated after the provider returns usable daily history. Use NSE (.NS) or BSE (.BO) symbols for India.
          </DialogDescription>
        </DialogHeader>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setTerm(q.trim());
          }}
        >
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={market === "IN" ? "e.g. TATAPOWER.NS" : "e.g. Costco"} maxLength={60} autoFocus />
          <Button type="submit" disabled={!q.trim()}>
            <Search /> Search
          </Button>
        </form>
        <div className="max-h-80 space-y-1 overflow-y-auto">
          {hits.isFetching && <LoadingBlock rows={3} />}
          {hits.isError && <ErrorNote error={hits.error} title="Provider search failed" />}
          {hits.data?.length === 0 && <div className="py-4 text-center text-xs text-muted-foreground">No provider matches.</div>}
          {hits.data?.map((h) => {
            const ex = exchangeFor(h);
            return (
              <div key={h.provider_symbol} className="flex items-center gap-2 rounded-md border px-3 py-2 text-xs">
                <span className="font-mono font-semibold">{h.provider_symbol}</span>
                <span className="min-w-0 truncate text-muted-foreground">{h.name}</span>
                <Badge variant="outline" className="ml-auto shrink-0 font-normal">
                  {ex ?? h.exchange ?? "?"}
                </Badge>
                {h.already_added ? (
                  <Badge variant="secondary">added</Badge>
                ) : (
                  <Button size="xs" disabled={!ex || add.isPending} onClick={() => add.mutate(h)} title={ex ? undefined : "Unsupported exchange"}>
                    {add.isPending && add.variables?.provider_symbol === h.provider_symbol ? <Loader2 className="animate-spin" /> : <Plus />} Add
                  </Button>
                )}
              </div>
            );
          })}
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function MarketsView() {
  const { market, currency, exchanges } = useMarket();
  const router = useRouter();
  const qc = useQueryClient();
  const [exchange, setExchange] = useState<string>("all");
  const [assetType, setAssetType] = useState<string>("all");
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q);
  const [jobId, setJobId] = useState<number | null>(null);
  const mk = useQuery({ queryKey: ["markets-overview", market], queryFn: () => api.get<MarketsOverview>("/markets/overview", { market }) });
  const uni = useQuery({
    queryKey: ["universe", market, exchange, assetType, dq],
    queryFn: () =>
      api.get<InstrumentRow[]>("/markets/universe", { market, exchange: exchange === "all" ? undefined : exchange, asset_type: assetType === "all" ? undefined : assetType, q: dq }),
  });
  const job = useJob(jobId, (j) => {
    qc.invalidateQueries({ queryKey: ["markets-overview"] });
    qc.invalidateQueries({ queryKey: ["universe"] });
    if (j.status === "succeeded") toast.success(j.message ?? "Market data refreshed");
    else toast.error(j.error ?? "Refresh failed");
  });
  const refresh = useMutation({
    mutationFn: (indicesOnly: boolean) => api.post<Accepted>("/markets/refresh", undefined, { market, indices_only: indicesOnly }),
    onSuccess: (a) => setJobId(a.job_id),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const running = job.data && (job.data.status === "queued" || job.data.status === "running");

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow={`${exchanges.join(" · ")} · ${currency}`}
        title="Markets"
        description="Exchange sessions, benchmark indices and the QuantEdge instrument universe. Data is end-of-day from a delayed, unofficial provider; refresh to pull the latest completed sessions."
        actions={
          <>
            <Button size="sm" variant="outline" onClick={() => refresh.mutate(true)} disabled={refresh.isPending || Boolean(running)}>
              <RefreshCw /> Refresh indices
            </Button>
            <Button size="sm" onClick={() => refresh.mutate(false)} disabled={refresh.isPending || Boolean(running)}>
              {running ? <Loader2 className="animate-spin" /> : <RefreshCw />} Refresh all {market} data
            </Button>
            <AddInstrumentDialog />
          </>
        }
      />
      {job.data && <JobProgress job={job.data} />}
      {mk.isError && <ErrorNote error={mk.error} onRetry={() => mk.refetch()} />}
      <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Panel title="Sessions">
          {mk.isLoading ? <LoadingBlock rows={2} /> : <div className="grid gap-2 sm:grid-cols-2">{mk.data?.sessions.map((s) => <SessionCard key={s.exchange} s={s} />)}</div>}
        </Panel>
        <Panel title="Indices" subtitle="Benchmarks used for comparison and beta">
          {mk.isLoading ? <LoadingBlock rows={2} /> : <div className="grid grid-cols-2 gap-2 xl:grid-cols-3">{mk.data?.indices.map((r) => <IndexTile key={r.instrument.id} row={r} currency={currency} />)}</div>}
        </Panel>
      </div>
      {mk.data && mk.data.movers.session && (
        <div className="grid gap-3 md:grid-cols-2">
          <Panel title="Gainers" subtitle={`Session ${fmtDate(mk.data.movers.session)}`}>
            <MoversTable rows={mk.data.movers.gainers} currency={currency} />
          </Panel>
          <Panel title="Losers" subtitle={mk.data.movers.basis}>
            <MoversTable rows={mk.data.movers.losers} currency={currency} />
          </Panel>
        </div>
      )}
      <Panel
        title="Instrument universe"
        subtitle="Latest stored close per instrument. Stale = stored data is behind the last completed exchange session."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter symbol or name" className="h-7 w-44 text-xs" aria-label="Filter instruments" />
            <Select value={exchange} onValueChange={setExchange}>
              <SelectTrigger size="sm" className="w-28 text-xs" aria-label="Exchange">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All exchanges</SelectItem>
                {exchanges.map((e) => (
                  <SelectItem key={e} value={e}>
                    {e}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={assetType} onValueChange={setAssetType}>
              <SelectTrigger size="sm" className="w-24 text-xs" aria-label="Asset type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                <SelectItem value="equity">Equity</SelectItem>
                <SelectItem value="etf">ETF</SelectItem>
                <SelectItem value="index">Index</SelectItem>
              </SelectContent>
            </Select>
          </div>
        }
      >
        {uni.isLoading ? <LoadingBlock rows={8} /> : uni.isError ? <ErrorNote error={uni.error} onRetry={() => uni.refetch()} /> : (
          <DataTable
            rows={uni.data!}
            rowKey={(r) => r.instrument.id}
            maxHeight={560}
            onRowClick={(r) => router.push(`/research/${r.instrument.id}`)}
            empty={<div className="py-6 text-center text-xs text-muted-foreground">No instruments match.</div>}
            columns={[
              { key: "symbol", header: "Symbol", sort: (r) => r.instrument.symbol, cell: (r) => <span className="font-mono font-semibold">{r.instrument.symbol}</span> },
              { key: "name", header: "Name", sort: (r) => r.instrument.company_name, cell: (r) => <span className="block max-w-64 truncate">{r.instrument.company_name}</span> },
              { key: "ex", header: "Exch.", sort: (r) => r.instrument.exchange, cell: (r) => r.instrument.exchange },
              { key: "type", header: "Type", cell: (r) => <span className="capitalize text-muted-foreground">{r.instrument.asset_type}</span> },
              { key: "sector", header: "Sector", sort: (r) => r.instrument.sector ?? "", cell: (r) => <span className="text-muted-foreground">{r.instrument.sector ?? "—"}</span> },
              {
                key: "close",
                header: "Last close",
                align: "right",
                sort: (r) => r.snapshot.last_close ?? null,
                cell: (r) => (r.instrument.asset_type === "index" ? fmtNum(r.snapshot.last_close) : fmtMoney(r.snapshot.last_close, r.instrument.currency)),
              },
              { key: "chg", header: "1D", align: "right", sort: (r) => r.snapshot.change_pct ?? null, cell: (r) => <Signed value={r.snapshot.change_pct} /> },
              { key: "vol", header: "Volume", align: "right", sort: (r) => r.snapshot.volume ?? null, cell: (r) => fmtCompact(r.snapshot.volume) },
              {
                key: "asof",
                header: "As of",
                align: "right",
                sort: (r) => r.snapshot.last_session ?? "",
                cell: (r) =>
                  !r.snapshot.has_data ? (
                    <span className="text-muted-foreground">no data</span>
                  ) : (
                    <span className={r.snapshot.is_stale ? "text-warning" : "text-muted-foreground"}>
                      {fmtDate(r.snapshot.last_session)}
                      {r.snapshot.is_stale && " · stale"}
                    </span>
                  ),
              },
            ]}
          />
        )}
      </Panel>
    </div>
  );
}
