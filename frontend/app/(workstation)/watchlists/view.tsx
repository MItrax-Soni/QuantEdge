"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookMarked, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorNote, LoadingBlock, PageHeader, Panel, Signed } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentPicker } from "@/components/qe/instrument-picker";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api";
import { fmtCompact, fmtDate, fmtMoney, fmtNum } from "@/lib/format";
import type { InstrumentRow } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Watchlist {
  id: number;
  name: string;
  created_at: string;
  items: InstrumentRow[];
}

export function WatchlistsView() {
  const qc = useQueryClient();
  const router = useRouter();
  const wl = useQuery({ queryKey: ["watchlists"], queryFn: () => api.get<Watchlist[]>("/watchlists") });
  const [picked, setSelected] = useState<number | null>(null);
  const [newName, setNewName] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const selected = wl.data?.some((w) => w.id === picked) ? picked : (wl.data?.[0]?.id ?? null);
  const current = wl.data?.find((w) => w.id === selected) ?? null;
  const invalidate = () => qc.invalidateQueries({ queryKey: ["watchlists"] });

  const create = useMutation({
    mutationFn: (name: string) => api.post<Watchlist>("/watchlists", { name }),
    onSuccess: (w) => {
      invalidate();
      setSelected(w.id);
      setNewName("");
      setCreateOpen(false);
      toast.success(`Watchlist “${w.name}” created`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.del(`/watchlists/${id}`),
    onSuccess: () => {
      invalidate();
      setSelected(null);
      setConfirmDelete(false);
      toast.success("Watchlist deleted");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const addItem = useMutation({
    mutationFn: ({ wid, iid }: { wid: number; iid: number }) => api.post(`/watchlists/${wid}/items`, { instrument_id: iid }),
    onSuccess: () => invalidate(),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const removeItem = useMutation({
    mutationFn: ({ wid, iid }: { wid: number; iid: number }) => api.del(`/watchlists/${wid}/items/${iid}`),
    onSuccess: () => invalidate(),
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Watchlists"
        description="Track instruments across NSE, BSE, NYSE and NASDAQ. Values are the latest stored end-of-day closes, each in its own currency."
        actions={
          <Dialog open={createOpen} onOpenChange={setCreateOpen}>
            <DialogTrigger asChild>
              <Button size="sm">
                <Plus /> New watchlist
              </Button>
            </DialogTrigger>
            <DialogContent className="sm:max-w-sm">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (newName.trim()) create.mutate(newName.trim());
                }}
                className="space-y-4"
              >
                <DialogHeader>
                  <DialogTitle>New watchlist</DialogTitle>
                  <DialogDescription>Names must be unique within your account.</DialogDescription>
                </DialogHeader>
                <div className="space-y-1.5">
                  <Label htmlFor="wl-name">Name</Label>
                  <Input id="wl-name" value={newName} maxLength={80} onChange={(e) => setNewName(e.target.value)} autoFocus />
                </div>
                <DialogFooter>
                  <Button type="submit" disabled={!newName.trim() || create.isPending}>
                    Create
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        }
      />
      {wl.isLoading ? <LoadingBlock rows={5} /> : wl.isError ? <ErrorNote error={wl.error} onRetry={() => wl.refetch()} /> : wl.data!.length === 0 ? (
        <EmptyState icon={<BookMarked className="size-6" />} title="No watchlists" description="Create a watchlist to start tracking instruments." />
      ) : (
        <div className="grid gap-3 lg:grid-cols-[220px_minmax(0,1fr)]">
          <Panel title="Lists" bodyClassName="p-2">
            <ul className="space-y-0.5">
              {wl.data!.map((w) => (
                <li key={w.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(w.id)}
                    className={cn("flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent/50", w.id === selected && "bg-primary/10 text-foreground")}
                    aria-current={w.id === selected}
                  >
                    <span className="truncate">{w.name}</span>
                    <span className="num text-xs text-muted-foreground">{w.items.length}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {current && (
            <Panel
              title={current.name}
              subtitle={`${current.items.length} instruments`}
              actions={
                <div className="flex items-center gap-2">
                  <InstrumentPicker
                    value={null}
                    placeholder="Add instrument…"
                    includeIndices
                    onChange={(i) => addItem.mutate({ wid: current.id, iid: i.id })}
                    className="w-56"
                  />
                  <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
                    <DialogTrigger asChild>
                      <Button size="icon-sm" variant="ghost" aria-label="Delete watchlist">
                        <Trash2 />
                      </Button>
                    </DialogTrigger>
                    <DialogContent className="sm:max-w-sm">
                      <DialogHeader>
                        <DialogTitle>Delete “{current.name}”?</DialogTitle>
                        <DialogDescription>The watchlist and its {current.items.length} entries are removed. Instruments and data are not affected.</DialogDescription>
                      </DialogHeader>
                      <DialogFooter>
                        <Button variant="outline" onClick={() => setConfirmDelete(false)}>
                          Cancel
                        </Button>
                        <Button variant="destructive" onClick={() => remove.mutate(current.id)} disabled={remove.isPending}>
                          Delete
                        </Button>
                      </DialogFooter>
                    </DialogContent>
                  </Dialog>
                </div>
              }
            >
              <DataTable
                rows={current.items}
                rowKey={(r) => r.instrument.id}
                onRowClick={(r) => router.push(`/research/${r.instrument.id}`)}
                empty={<EmptyState title="Empty watchlist" description="Use “Add instrument” to track a stock, ETF or index." />}
                columns={[
                  { key: "symbol", header: "Symbol", sort: (r) => r.instrument.symbol, cell: (r) => <span className="font-mono font-semibold">{r.instrument.symbol}</span> },
                  { key: "name", header: "Name", cell: (r) => <span className="block max-w-56 truncate text-muted-foreground">{r.instrument.company_name}</span> },
                  { key: "ex", header: "Exch.", sort: (r) => r.instrument.exchange, cell: (r) => r.instrument.exchange },
                  { key: "ccy", header: "Ccy", cell: (r) => <span className="text-muted-foreground">{r.instrument.asset_type === "index" ? "pts" : r.instrument.currency}</span> },
                  {
                    key: "close",
                    header: "Last close",
                    align: "right",
                    sort: (r) => r.snapshot.last_close ?? null,
                    cell: (r) => (r.instrument.asset_type === "index" ? fmtNum(r.snapshot.last_close) : fmtMoney(r.snapshot.last_close, r.instrument.currency)),
                  },
                  { key: "chg", header: "1D", align: "right", sort: (r) => r.snapshot.change_pct ?? null, cell: (r) => <Signed value={r.snapshot.change_pct} /> },
                  { key: "vol", header: "Volume", align: "right", cell: (r) => fmtCompact(r.snapshot.volume) },
                  {
                    key: "asof",
                    header: "As of",
                    align: "right",
                    cell: (r) => (r.snapshot.has_data ? <span className={r.snapshot.is_stale ? "text-warning" : "text-muted-foreground"}>{fmtDate(r.snapshot.last_session)}{r.snapshot.is_stale ? " · stale" : ""}</span> : <span className="text-muted-foreground">no data</span>),
                  },
                  {
                    key: "rm",
                    header: <span className="sr-only">Remove</span>,
                    align: "right",
                    cell: (r) => (
                      <Button
                        size="icon-xs"
                        variant="ghost"
                        aria-label={`Remove ${r.instrument.symbol}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          removeItem.mutate({ wid: current.id, iid: r.instrument.id });
                        }}
                      >
                        <Trash2 />
                      </Button>
                    ),
                  },
                ]}
              />
              <p className="mt-2 text-[11px] text-muted-foreground">Mixed-currency lists are shown per instrument currency; no FX conversion is applied.</p>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}
