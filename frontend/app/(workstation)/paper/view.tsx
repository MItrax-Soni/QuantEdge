"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Info, Loader2, Plus, RefreshCw, RotateCcw, Scale, Send, Wallet, X, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { TimeSeriesChart } from "@/components/qe/charts";
import { EmptyState, ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel, Signed, SimulationBanner, Stat, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentPicker } from "@/components/qe/instrument-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtMoney, fmtNum, fmtPct, relTime } from "@/lib/format";
import { useInstrumentMap, useLocalState } from "@/lib/hooks";
import type { Instrument, LedgerEntry, MarketStatus, PaperAccount, PaperOrder, PaperTrade, Snapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Performance {
  points: { date: string; equity: number; cash: number }[];
  total_return: number | null;
  max_drawdown: number | null;
  valuation: string;
}

interface Reconcile {
  ok: boolean;
  cash_from_ledger: string;
  cash_cached: string;
  position_differences: unknown[];
  negative_positions: unknown[];
}

function CreateAccountDialog({ onCreated }: { onCreated: (a: PaperAccount) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("India Paper");
  const [ccy, setCcy] = useState<"INR" | "USD">("INR");
  const [capital, setCapital] = useState(1_000_000);
  const [feeBps, setFeeBps] = useState(5);
  const [minFee, setMinFee] = useState(0);
  const [slip, setSlip] = useState(5);
  const create = useMutation({
    mutationFn: () =>
      api.post<PaperAccount>("/paper/accounts", { name: name.trim(), base_currency: ccy, initial_capital: capital, fee_bps: feeBps, min_fee: minFee, slippage_bps: slip }),
    onSuccess: (a) => {
      setOpen(false);
      onCreated(a);
      toast.success(`Paper account “${a.name}” created with virtual ${fmtMoney(a.initial_capital, a.base_currency, 0)}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline">
          <Plus /> New account
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>New paper account</DialogTitle>
          <DialogDescription>Virtual capital only. One currency per account: INR accounts trade NSE/BSE, USD accounts trade NYSE/NASDAQ.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2 space-y-1">
            <Label htmlFor="paper-name" className="text-xs">Name</Label>
            <Input id="paper-name" className="h-8" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="pa-currency" className="text-xs">Currency</Label>
            <Select
              value={ccy}
              onValueChange={(v) => {
                setCcy(v as "INR" | "USD");
                setCapital(v === "INR" ? 1_000_000 : 100_000);
                setName(v === "INR" ? "India Paper" : "US Paper");
              }}
            >
              <SelectTrigger id="pa-currency" className="h-8 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="INR">INR (India)</SelectItem>
                <SelectItem value="USD">USD (US)</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="paper-virtual-capital" className="text-xs">Virtual capital</Label>
            <Input id="paper-virtual-capital" type="number" className="num h-8" min={1} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="paper-fee-bps" className="text-xs">Fee (bps)</Label>
            <Input id="paper-fee-bps" type="number" className="num h-8" min={0} max={200} step={0.5} value={feeBps} onChange={(e) => setFeeBps(Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="paper-minimum-fee" className="text-xs">Minimum fee</Label>
            <Input id="paper-minimum-fee" type="number" className="num h-8" min={0} max={1000} value={minFee} onChange={(e) => setMinFee(Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="paper-slippage-bps" className="text-xs">Slippage (bps)</Label>
            <Input id="paper-slippage-bps" type="number" className="num h-8" min={0} max={200} step={0.5} value={slip} onChange={(e) => setSlip(Number(e.target.value))} />
          </div>
        </div>
        <DialogFooter>
          <Button onClick={() => create.mutate()} disabled={!name.trim() || capital <= 0 || create.isPending}>
            Create
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function OrderTicket({ acct, preset }: { acct: PaperAccount; preset: Instrument | null }) {
  const qc = useQueryClient();
  // Keyed by account + preset in the parent, so this initial value is re-applied when either changes.
  const [inst, setInst] = useState<Instrument | null>(preset && preset.country === acct.market ? preset : null);
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [type, setType] = useState<"MARKET" | "LIMIT">("MARKET");
  const [qty, setQty] = useState(1);
  const [limit, setLimit] = useState<number | "">("");
  const [confirm, setConfirm] = useState(false);
  const detail = useQuery({
    queryKey: ["instrument", inst?.id],
    enabled: Boolean(inst),
    queryFn: () => api.get<{ snapshot: Snapshot; market_status: MarketStatus }>(`/instruments/${inst!.id}`),
  });
  const held = acct.positions.find((p) => p.instrument_id === inst?.id);
  const submit = useMutation({
    mutationFn: () =>
      api.post<PaperOrder>("/paper/orders", {
        account_id: acct.id,
        instrument_id: inst!.id,
        side,
        order_type: type,
        quantity: qty,
        limit_price: type === "LIMIT" ? Number(limit) : null,
        idempotency_key: crypto.randomUUID(),
      }),
    onSuccess: (o) => {
      setConfirm(false);
      qc.invalidateQueries({ queryKey: ["paper"] });
      qc.invalidateQueries({ queryKey: ["paper-accounts"] });
      if (o.status === "REJECTED") toast.error(`Order rejected: ${o.reject_reason}`);
      else if (o.status === "FILLED") toast.success(`Simulated fill: ${o.side} ${fmtNum(o.quantity, 0)} ${inst?.symbol}`);
      else toast.info(o.status_note ?? "Order queued for the next eligible session");
    },
    onError: (e) => {
      setConfirm(false);
      toast.error(errorMessage(e));
    },
  });
  const ms = detail.data?.market_status;
  const ref = detail.data?.snapshot.last_close;
  const valid = Boolean(inst) && qty > 0 && Number.isInteger(qty) && (type === "MARKET" || (typeof limit === "number" && limit > 0));
  return (
    <Panel title="Order ticket" subtitle={`${acct.name} · ${acct.base_currency} · buying power ${fmtMoney(acct.buying_power, acct.base_currency)}`}>
      <div className="space-y-3">
        <InstrumentPicker value={inst} onChange={setInst} market={acct.market} className="w-full" />
        {inst && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <span>
              Last close {fmtMoney(ref, inst.currency)} ({fmtDate(detail.data?.snapshot.last_session)})
            </span>
            {ms && (
              <Badge variant="outline" className={cn("font-normal", ms.is_open ? "text-positive" : "text-muted-foreground")}>
                {ms.exchange} {ms.is_open ? "open" : "closed"}
              </Badge>
            )}
            {held && <span>· holding {fmtNum(held.quantity, 0)}</span>}
          </div>
        )}
        <div className="grid grid-cols-2 gap-2" role="group" aria-label="Side">
          {(["BUY", "SELL"] as const).map((s) => (
            <Button
              key={s}
              type="button"
              variant={side === s ? "default" : "outline"}
              className={cn(side === s && s === "SELL" && "bg-negative text-white hover:bg-negative/90", side === s && s === "BUY" && "bg-positive text-black hover:bg-positive/90")}
              onClick={() => setSide(s)}
              aria-pressed={side === s}
            >
              {s}
            </Button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <Label htmlFor="pa-order-type" className="text-xs">Order type</Label>
            <Select value={type} onValueChange={(v) => setType(v as "MARKET" | "LIMIT")}>
              <SelectTrigger id="pa-order-type" className="h-8 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="MARKET">Market</SelectItem>
                <SelectItem value="LIMIT">Limit</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="paper-quantity-shares" className="text-xs">Quantity (shares)</Label>
            <Input id="paper-quantity-shares" type="number" className="num h-8" min={1} step={1} value={qty} onChange={(e) => setQty(Math.floor(Number(e.target.value)))} />
          </div>
        </div>
        {type === "LIMIT" && (
          <div className="space-y-1">
            <Label htmlFor="paper-limit-price" className="text-xs">Limit price ({acct.base_currency})</Label>
            <Input id="paper-limit-price" type="number" className="num h-8" min={0.01} step={0.05} value={limit} onChange={(e) => setLimit(e.target.value === "" ? "" : Number(e.target.value))} />
          </div>
        )}
        <Dialog open={confirm} onOpenChange={setConfirm}>
          <DialogTrigger asChild>
            <Button className="w-full" disabled={!valid}>
              <Send /> Review simulated order
            </Button>
          </DialogTrigger>
          <DialogContent className="sm:max-w-sm">
            <DialogHeader>
              <DialogTitle>Confirm simulated order</DialogTitle>
              <DialogDescription>Virtual capital only. Nothing is sent to a broker or exchange.</DialogDescription>
            </DialogHeader>
            <KeyValues
              items={[
                ["Account", acct.name],
                ["Order", `${side} ${qty} ${inst?.symbol} · ${type}${type === "LIMIT" ? ` @ ${fmtMoney(limit, acct.base_currency)}` : ""}`],
                ["Reference (last close)", fmtMoney(ref, acct.base_currency)],
                ["Costs", `${acct.fee_bps} bps fee (min ${acct.min_fee}) · ${acct.slippage_bps} bps slippage`],
                ["Execution", ms?.is_open ? "Fresh delayed quote if available; otherwise next session open" : "Market closed: evaluated at the next session's open"],
              ]}
            />
            <DialogFooter>
              <Button variant="outline" onClick={() => setConfirm(false)}>
                Back
              </Button>
              <Button onClick={() => submit.mutate()} disabled={submit.isPending}>
                {submit.isPending && <Loader2 className="animate-spin" />} Submit
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
        <div className="flex gap-2 rounded-md border bg-panel/60 p-2.5 text-[11px] text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span>
            Market orders fill at a provider quote no older than 30 minutes while the exchange is open, otherwise at the next session&apos;s open, with slippage. Limit orders fill when the
            next bar trades through the limit. Whole shares, no shorting, no leverage; buying power is reserved for pending buys.
          </span>
        </div>
      </div>
    </Panel>
  );
}

function ResetDialog({ acct }: { acct: PaperAccount }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const reset = useMutation({
    mutationFn: () => api.post<PaperAccount>(`/paper/accounts/${acct.id}/reset`, { confirm_name: typed }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["paper"] });
      qc.invalidateQueries({ queryKey: ["paper-accounts"] });
      setOpen(false);
      setTyped("");
      toast.success("Account reset. A new epoch started; history is preserved in the ledger");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="ghost" className="text-negative">
          <RotateCcw /> Reset
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Reset “{acct.name}”?</DialogTitle>
          <DialogDescription>
            Positions and pending orders are cleared and cash returns to {fmtMoney(acct.initial_capital, acct.base_currency, 0)}. Prior ledger entries are kept under epoch {acct.epoch}.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-1">
          <Label htmlFor="paper-type-the-account-name-to-confi" className="text-xs">Type the account name to confirm</Label>
          <Input id="paper-type-the-account-name-to-confi" className="h-8" value={typed} onChange={(e) => setTyped(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button variant="destructive" disabled={typed !== acct.name || reset.isPending} onClick={() => reset.mutate()}>
            Reset account
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AccountTabs({ acct }: { acct: PaperAccount }) {
  const qc = useQueryClient();
  const ccy = acct.base_currency;
  const orders = useQuery({ queryKey: ["paper", "orders", acct.id], queryFn: () => api.get<PaperOrder[]>("/paper/orders", { account_id: acct.id, limit: 200 }) });
  const trades = useQuery({ queryKey: ["paper", "trades", acct.id], queryFn: () => api.get<PaperTrade[]>("/paper/trades", { account_id: acct.id, limit: 200 }) });
  const ledger = useQuery({ queryKey: ["paper", "ledger", acct.id], queryFn: () => api.get<LedgerEntry[]>(`/paper/accounts/${acct.id}/ledger`, { limit: 200 }) });
  const perf = useQuery({ queryKey: ["paper", "performance", acct.id], queryFn: () => api.get<Performance>("/paper/performance", { account_id: acct.id }) });
  const recon = useQuery({ queryKey: ["paper", "reconcile", acct.id], queryFn: () => api.get<Reconcile>(`/paper/accounts/${acct.id}/reconcile`) });
  const imap = useInstrumentMap([...(orders.data?.map((o) => o.instrument_id) ?? []), ...(trades.data?.map((t) => t.instrument_id) ?? [])]);
  const sym = (id: number) => imap.data?.[id]?.symbol ?? acct.positions.find((p) => p.instrument_id === id)?.symbol ?? `#${id}`;
  const cancel = useMutation({
    mutationFn: (id: number) => api.del<PaperOrder>(`/paper/orders/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["paper"] });
      qc.invalidateQueries({ queryKey: ["paper-accounts"] });
      toast.success("Order cancelled; reserved cash released");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const pending = orders.data?.filter((o) => o.status === "PENDING").length ?? 0;
  return (
    <Tabs defaultValue="positions">
      <TabsList className="flex-wrap">
        <TabsTrigger value="positions">Positions ({acct.positions.length})</TabsTrigger>
        <TabsTrigger value="orders">Orders{pending ? ` (${pending} pending)` : ""}</TabsTrigger>
        <TabsTrigger value="trades">Fills</TabsTrigger>
        <TabsTrigger value="equity">Equity</TabsTrigger>
        <TabsTrigger value="ledger">Ledger</TabsTrigger>
      </TabsList>
      <TabsContent value="positions" className="mt-3">
        <DataTable
          rows={acct.positions}
          rowKey={(p) => p.instrument_id}
          empty={<EmptyState title="No open positions" description="Submit a simulated order from the ticket." />}
          columns={[
            {
              key: "s",
              header: "Symbol",
              cell: (p) => (
                <Link className="font-mono hover:text-primary" href={`/research/${p.instrument_id}`}>
                  {p.symbol}
                </Link>
              ),
            },
            { key: "q", header: "Qty", align: "right", cell: (p) => fmtNum(p.quantity, 0) },
            { key: "c", header: "Avg cost", align: "right", cell: (p) => fmtMoney(p.average_cost, ccy) },
            { key: "px", header: "Last close", align: "right", cell: (p) => fmtMoney(p.last_price, ccy) },
            { key: "mv", header: "Market value", align: "right", sort: (p) => Number(p.market_value ?? 0), cell: (p) => fmtMoney(p.market_value, ccy) },
            { key: "u", header: "Unrealized", align: "right", sort: (p) => Number(p.unrealized_pnl), cell: (p) => <Signed value={p.unrealized_pnl} kind="money" currency={ccy} /> },
            { key: "r", header: "Realized", align: "right", cell: (p) => <Signed value={p.realized_pnl} kind="money" currency={ccy} /> },
            { key: "asof", header: "Price as of", align: "right", cell: (p) => <span className="text-muted-foreground">{fmtDate(p.price_as_of)}</span> },
          ]}
        />
        {acct.positions.length > 0 && <p className="mt-2 text-[11px] text-muted-foreground">Valued at the last stored session close ({acct.positions[0].price_basis.replace(/_/g, " ")}).</p>}
      </TabsContent>
      <TabsContent value="orders" className="mt-3">
        {orders.isError ? (
          <ErrorNote error={orders.error} />
        ) : (
          <DataTable
            rows={orders.data ?? []}
            rowKey={(o) => o.id}
            maxHeight={420}
            empty={<div className="py-6 text-center text-xs text-muted-foreground">No orders in this epoch.</div>}
            columns={[
              { key: "id", header: "#", cell: (o) => <span className="font-mono text-muted-foreground">{o.id}</span> },
              { key: "t", header: "Submitted", sort: (o) => o.created_at, cell: (o) => fmtDateTime(o.created_at) },
              { key: "s", header: "Symbol", cell: (o) => <span className="font-mono">{sym(o.instrument_id)}</span> },
              { key: "side", header: "Side", cell: (o) => <span className={o.side === "BUY" ? "text-positive" : "text-negative"}>{o.side}</span> },
              { key: "type", header: "Type", cell: (o) => (o.order_type === "LIMIT" ? `LIMIT ${fmtNum(o.limit_price)}` : "MARKET") },
              { key: "q", header: "Qty", align: "right", cell: (o) => fmtNum(o.quantity, 0) },
              { key: "st", header: "Status", cell: (o) => <StatusBadge status={o.status} /> },
              {
                key: "note",
                header: "Note",
                cell: (o) => (
                  <span className="block max-w-72 truncate text-muted-foreground" title={o.reject_reason ?? o.status_note ?? ""}>
                    {o.reject_reason ?? o.status_note ?? "—"}
                  </span>
                ),
              },
              {
                key: "x",
                header: <span className="sr-only">Cancel</span>,
                align: "right",
                cell: (o) =>
                  o.status === "PENDING" ? (
                    <Button size="xs" variant="ghost" onClick={() => cancel.mutate(o.id)} disabled={cancel.isPending}>
                      <X /> Cancel
                    </Button>
                  ) : null,
              },
            ]}
          />
        )}
      </TabsContent>
      <TabsContent value="trades" className="mt-3">
        {trades.isError ? (
          <ErrorNote error={trades.error} />
        ) : (
          <DataTable
            rows={trades.data ?? []}
            rowKey={(t) => t.id}
            maxHeight={420}
            empty={<div className="py-6 text-center text-xs text-muted-foreground">No simulated fills yet.</div>}
            columns={[
              { key: "t", header: "Executed", sort: (t) => t.executed_at, cell: (t) => fmtDateTime(t.executed_at) },
              { key: "s", header: "Symbol", cell: (t) => <span className="font-mono">{sym(t.instrument_id)}</span> },
              { key: "side", header: "Side", cell: (t) => <span className={t.side === "BUY" ? "text-positive" : "text-negative"}>{t.side}</span> },
              { key: "q", header: "Qty", align: "right", cell: (t) => fmtNum(t.quantity, 0) },
              { key: "ref", header: "Reference", align: "right", cell: (t) => fmtNum(t.reference_price) },
              { key: "px", header: "Fill", align: "right", cell: (t) => fmtNum(t.execution_price) },
              { key: "f", header: "Fees", align: "right", cell: (t) => fmtNum(t.fees) },
              { key: "sl", header: "Slippage", align: "right", cell: (t) => fmtNum(t.slippage) },
              { key: "pnl", header: "Realized", align: "right", cell: (t) => (t.realized_pnl === null ? "—" : <Signed value={t.realized_pnl} kind="money" currency={ccy} />) },
              {
                key: "src",
                header: "Price source",
                cell: (t) => (
                  <span className="text-muted-foreground" title={t.price_timestamp ?? ""}>
                    {t.price_source.replace(/_/g, " ")}
                  </span>
                ),
              },
            ]}
          />
        )}
      </TabsContent>
      <TabsContent value="equity" className="mt-3">
        {perf.isLoading ? (
          <LoadingBlock rows={6} />
        ) : perf.isError ? (
          <ErrorNote error={perf.error} />
        ) : (perf.data?.points.length ?? 0) < 2 ? (
          <EmptyState title="Not enough history yet" description="The equity curve is valued at session closes and appears once the account spans two completed sessions." />
        ) : (
          <div className="space-y-2">
            <div className="flex gap-4 text-xs">
              <span>
                Total return <Signed value={perf.data!.total_return} />
              </span>
              <span>
                Max drawdown <span className="num text-negative">{fmtPct(perf.data!.max_drawdown)}</span>
              </span>
            </div>
            <TimeSeriesChart
              height={260}
              lines={[
                { name: "Equity", area: true, points: perf.data!.points.map((p) => ({ time: p.date, value: p.equity })) },
                { name: "Cash", dashed: true, points: perf.data!.points.map((p) => ({ time: p.date, value: p.cash })) },
              ]}
              ariaLabel="Paper equity and cash"
            />
            <p className="text-[11px] text-muted-foreground">{perf.data!.valuation}</p>
          </div>
        )}
      </TabsContent>
      <TabsContent value="ledger" className="mt-3 space-y-2">
        {recon.data && (
          <div className={cn("flex items-center gap-2 rounded-md border px-3 py-2 text-xs", recon.data.ok ? "border-positive/25 bg-positive/5" : "border-negative/30 bg-negative/5")}>
            {recon.data.ok ? <CheckCircle2 className="size-3.5 text-positive" aria-hidden /> : <XCircle className="size-3.5 text-negative" aria-hidden />}
            Reconciliation {recon.data.ok ? "passed" : "FAILED"}: ledger cash {fmtMoney(recon.data.cash_from_ledger, ccy)} vs account cash {fmtMoney(recon.data.cash_cached, ccy)}
            {recon.data.position_differences.length > 0 && ` · ${recon.data.position_differences.length} position differences`}
          </div>
        )}
        {recon.isError && <ErrorNote error={recon.error} title="Reconciliation unavailable" />}
        {ledger.isError ? (
          <ErrorNote error={ledger.error} />
        ) : (
          <DataTable
            rows={ledger.data ?? []}
            rowKey={(l) => l.id}
            maxHeight={420}
            columns={[
              { key: "id", header: "#", cell: (l) => <span className="font-mono text-muted-foreground">{l.id}</span> },
              { key: "t", header: "Time", cell: (l) => fmtDateTime(l.created_at) },
              {
                key: "type",
                header: "Entry",
                cell: (l) => (
                  <Badge variant="outline" className="font-mono text-[10px] font-normal">
                    {l.entry_type}
                  </Badge>
                ),
              },
              { key: "amt", header: "Amount", align: "right", cell: (l) => <Signed value={l.amount} kind="money" currency={ccy} /> },
              { key: "bal", header: "Balance", align: "right", cell: (l) => fmtMoney(l.balance_after, ccy) },
              { key: "d", header: "Description", cell: (l) => <span className="text-muted-foreground">{l.description ?? "—"}</span> },
            ]}
          />
        )}
        <p className="text-[11px] text-muted-foreground">The ledger is append-only. Current epoch {acct.epoch}; earlier epochs are retained after resets.</p>
      </TabsContent>
    </Tabs>
  );
}

export function PaperView() {
  const params = useSearchParams();
  const qc = useQueryClient();
  const accounts = useQuery({ queryKey: ["paper-accounts"], queryFn: () => api.get<PaperAccount[]>("/paper/accounts") });
  const [stored, setStored] = useLocalState<number | null>("qe.paper.account", null);
  const [userPicked, setUserPicked] = useState<number | null>(null);
  const pre = params.get("instrument");
  const presetQ = useQuery({ queryKey: ["instrument-batch", pre], enabled: Boolean(pre), queryFn: () => api.get<Instrument[]>("/instruments/batch", { ids: pre! }) });
  const preset = presetQ.data?.[0] ?? null;
  const valid = (id: number | null | undefined) => (id != null && accounts.data?.some((a) => a.id === id) ? id : null);
  // Priority: explicit pick on this page → account matching the ?instrument= market → last used → first.
  const selected =
    valid(userPicked) ?? valid(preset ? accounts.data?.find((a) => a.market === preset.country)?.id : null) ?? valid(stored) ?? accounts.data?.[0]?.id ?? null;
  const setSelected = (id: number) => {
    setUserPicked(id);
    setStored(id);
  };
  const acct = useQuery({
    queryKey: ["paper", "account", selected],
    enabled: selected !== null,
    queryFn: () => api.get<PaperAccount>(`/paper/accounts/${selected}`),
    refetchInterval: 60_000,
  });
  const process = useMutation({
    mutationFn: () => api.post<{ filled: number }>(`/paper/accounts/${selected}/process`),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["paper"] });
      qc.invalidateQueries({ queryKey: ["paper-accounts"] });
      toast.info(r.filled ? `${r.filled} pending order(s) filled` : "No pending orders were eligible to fill yet");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const a = acct.data;

  return (
    <div className="space-y-4">
      <SimulationBanner />
      <PageHeader
        title="Paper Trading"
        description="Practise execution with virtual capital under documented fill rules. Every cash movement is recorded in an append-only ledger."
        actions={
          <>
            {accounts.data && accounts.data.length > 0 && (
              <Select value={selected ? String(selected) : ""} onValueChange={(v) => setSelected(Number(v))}>
                <SelectTrigger size="sm" className="w-52 text-xs" aria-label="Paper account">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {accounts.data.map((x) => (
                    <SelectItem key={x.id} value={String(x.id)}>
                      {x.name} · {x.base_currency}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            <CreateAccountDialog
              onCreated={(x) => {
                qc.invalidateQueries({ queryKey: ["paper-accounts"] });
                setSelected(x.id);
              }}
            />
          </>
        }
      />
      {accounts.isLoading ? (
        <LoadingBlock rows={6} />
      ) : accounts.isError ? (
        <ErrorNote error={accounts.error} onRetry={() => accounts.refetch()} />
      ) : accounts.data!.length === 0 ? (
        <EmptyState icon={<Wallet className="size-6" />} title="No paper accounts" description="Create an INR or USD account with virtual capital to start simulated trading." />
      ) : acct.isError ? (
        <ErrorNote error={acct.error} />
      ) : acct.isLoading || !a ? (
        <LoadingBlock rows={8} />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-8">
            <Stat label="Equity" value={fmtMoney(a.equity, a.base_currency, 0)} tone="accent" />
            <Stat
              label="Total P&L"
              value={<Signed value={a.total_pnl} kind="money" currency={a.base_currency} digits={0} />}
              sub={fmtPct(Number(a.total_pnl) / Number(a.initial_capital), 2, true)}
            />
            <Stat label="Cash" value={fmtMoney(a.cash_balance, a.base_currency, 0)} />
            <Stat label="Buying power" value={fmtMoney(a.buying_power, a.base_currency, 0)} sub={`reserved ${fmtMoney(a.reserved_cash, a.base_currency, 0)}`} />
            <Stat label="Positions value" value={fmtMoney(a.positions_value, a.base_currency, 0)} />
            <Stat label="Realized" value={<Signed value={a.realized_pnl} kind="money" currency={a.base_currency} digits={0} />} />
            <Stat label="Unrealized" value={<Signed value={a.unrealized_pnl} kind="money" currency={a.base_currency} digits={0} />} />
            <Stat label="Fees paid" value={fmtMoney(a.fees_paid, a.base_currency, 0)} sub={`epoch ${a.epoch} · since ${relTime(a.last_reset_at ?? a.created_at)}`} />
          </div>
          <div className="grid gap-3 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
            <OrderTicket key={`${a.id}-${preset?.id ?? 0}`} acct={a} preset={preset} />
            <Panel
              title="Account activity"
              actions={
                <>
                  <Button size="sm" variant="outline" onClick={() => process.mutate()} disabled={process.isPending}>
                    <RefreshCw className={process.isPending ? "animate-spin" : undefined} /> Process pending
                  </Button>
                  <Button asChild size="sm" variant="ghost">
                    <Link href={`/risk?account=${a.id}`}>
                      <Scale /> Risk
                    </Link>
                  </Button>
                  <ResetDialog acct={a} />
                </>
              }
            >
              <AccountTabs acct={a} />
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
