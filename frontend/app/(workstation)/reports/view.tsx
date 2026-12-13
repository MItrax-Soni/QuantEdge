"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, FileSpreadsheet, Printer } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState, ErrorNote, LoadingBlock, PageHeader, Panel, Signed, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { Button } from "@/components/ui/button";
import { api, downloadUrl, errorMessage } from "@/lib/api";
import { fmtDate, fmtNum, fmtPct, relTime } from "@/lib/format";
import { MODEL_LABEL } from "@/lib/models";
import type { BacktestRun, LedgerEntry, ModelRow, PaperAccount, PaperTrade, Prediction } from "@/lib/types";

/** Serialize API rows to CSV verbatim (no recomputation) and trigger a download. */
const stamp = () => new Date().toISOString().slice(0, 10);

function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (rows.length === 0) {
    toast.info("Nothing to export yet");
    return;
  }
  const cols = Object.keys(rows[0]);
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function ExportButton({ label, run }: { label: string; run: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  return (
    <Button
      size="xs"
      variant="outline"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await run();
        } catch (e) {
          toast.error(errorMessage(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <FileSpreadsheet /> {label}
    </Button>
  );
}

export function ReportsView() {
  const runs = useQuery({ queryKey: ["backtests"], queryFn: () => api.get<BacktestRun[]>("/backtests", { limit: 100 }) });
  const accounts = useQuery({ queryKey: ["paper-accounts"], queryFn: () => api.get<PaperAccount[]>("/paper/accounts") });
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelRow[]>("/models", { limit: 100 }) });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Reports"
        description="Export the records behind your research. CSV exports contain the values returned by the API, unmodified. Printable reports use the browser's print dialog (save as PDF)."
      />
      <Panel title="Backtest reports" subtitle="Trades CSV is generated server-side; the results page prints as a report">
        {runs.isLoading ? (
          <LoadingBlock />
        ) : runs.isError ? (
          <ErrorNote error={runs.error} />
        ) : (
          <DataTable
            rows={runs.data!}
            rowKey={(r) => r.id}
            maxHeight={380}
            empty={<EmptyState title="No backtests" action={<Button asChild size="sm" variant="outline"><Link href="/backtests">Run a backtest</Link></Button>} />}
            columns={[
              { key: "n", header: "Run", cell: (r) => <span className="block max-w-72 truncate">{r.name}</span> },
              { key: "s", header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
              { key: "p", header: "Period", cell: (r) => `${fmtDate(r.start_date)} → ${fmtDate(r.end_date)}` },
              { key: "ret", header: "Total ret.", align: "right", cell: (r) => <Signed value={r.metrics?.total_return} /> },
              { key: "sh", header: "Sharpe", align: "right", cell: (r) => fmtNum(r.metrics?.sharpe) },
              { key: "when", header: "Created", align: "right", cell: (r) => <span className="text-muted-foreground">{relTime(r.created_at)}</span> },
              {
                key: "x",
                header: <span className="sr-only">Exports</span>,
                align: "right",
                cell: (r) =>
                  r.status === "succeeded" ? (
                    <span className="flex justify-end gap-1.5">
                      <Button asChild size="xs" variant="outline">
                        <a href={downloadUrl(`/backtests/${r.id}/export.csv`)} download>
                          <Download /> Trades CSV
                        </a>
                      </Button>
                      <ExportButton
                        label="Equity CSV"
                        run={async () => {
                          const d = await api.get<{ points: Record<string, unknown>[] }>(`/backtests/${r.id}/equity-curve`);
                          downloadCsv(`quantedge-backtest-${r.id}-equity.csv`, d.points.map((p) => ({ ...p, currency: r.currency })));
                        }}
                      />
                      <Button asChild size="xs" variant="ghost">
                        <Link href={`/backtests/${r.id}`}>
                          <Printer /> Report
                        </Link>
                      </Button>
                    </span>
                  ) : null,
              },
            ]}
          />
        )}
      </Panel>
      <Panel title="Paper trading records" subtitle="Simulated accounts only: ledger and fills of the current epoch">
        {accounts.isLoading ? (
          <LoadingBlock />
        ) : accounts.isError ? (
          <ErrorNote error={accounts.error} />
        ) : (
          <DataTable
            rows={accounts.data!}
            rowKey={(a) => a.id}
            empty={<div className="py-4 text-center text-xs text-muted-foreground">No paper accounts.</div>}
            columns={[
              { key: "n", header: "Account", cell: (a) => a.name },
              { key: "c", header: "Currency", cell: (a) => a.base_currency },
              { key: "e", header: "Epoch", align: "right", cell: (a) => a.epoch },
              { key: "p", header: "Total P&L", align: "right", cell: (a) => <Signed value={a.total_pnl} kind="money" currency={a.base_currency} /> },
              {
                key: "x",
                header: <span className="sr-only">Exports</span>,
                align: "right",
                cell: (a) => (
                  <span className="flex justify-end gap-1.5">
                    <ExportButton
                      label="Ledger CSV"
                      run={async () => {
                        const rows = await api.get<LedgerEntry[]>(`/paper/accounts/${a.id}/ledger`, { limit: 500, all_epochs: true });
                        downloadCsv(`quantedge-paper-${a.id}-ledger-${stamp()}.csv`, rows.map((r) => ({ ...r, currency: a.base_currency, simulation: true })));
                      }}
                    />
                    <ExportButton
                      label="Fills CSV"
                      run={async () => {
                        const rows = await api.get<PaperTrade[]>("/paper/trades", { account_id: a.id, limit: 500 });
                        downloadCsv(`quantedge-paper-${a.id}-fills-${stamp()}.csv`, rows.map((r) => ({ ...r, currency: a.base_currency, simulation: true })));
                      }}
                    />
                  </span>
                ),
              },
            ]}
          />
        )}
      </Panel>
      <Panel title="Model evaluation & predictions" subtitle="Predictions include realized outcomes once matured">
        {models.isLoading ? (
          <LoadingBlock />
        ) : models.isError ? (
          <ErrorNote error={models.error} />
        ) : (
          <DataTable
            rows={models.data!.filter((m) => m.status === "ready")}
            rowKey={(m) => m.id}
            empty={<div className="py-4 text-center text-xs text-muted-foreground">No trained models.</div>}
            columns={[
              { key: "n", header: "Model", cell: (m) => <span className="block max-w-72 truncate">{m.name}</span> },
              { key: "t", header: "Type", cell: (m) => MODEL_LABEL[m.model_type] ?? m.model_type },
              { key: "tg", header: "Target", cell: (m) => `${m.target} · h${m.horizon}` },
              { key: "pr", header: "Promoted", cell: (m) => (m.is_promoted ? "yes" : "no") },
              {
                key: "x",
                header: <span className="sr-only">Exports</span>,
                align: "right",
                cell: (m) => (
                  <span className="flex justify-end gap-1.5">
                    <ExportButton
                      label="Predictions CSV"
                      run={async () => {
                        const rows = await api.get<Prediction[]>(`/models/${m.id}/predictions`, { limit: 500 });
                        downloadCsv(`quantedge-model-${m.id}-predictions-${stamp()}.csv`, rows as unknown as Record<string, unknown>[]);
                      }}
                    />
                    <ExportButton
                      label="Fold metrics CSV"
                      run={async () => {
                        const d = await api.get<{ metrics: { folds: { fold: number; metrics: Record<string, number | null> }[] } | null }>(`/models/${m.id}/metrics`);
                        downloadCsv(
                          `quantedge-model-${m.id}-folds.csv`,
                          (d.metrics?.folds ?? []).map((f) => ({ ...f, metrics: undefined, ...Object.fromEntries(Object.entries(f.metrics).map(([k, v]) => [`oos_${k}`, v])) })),
                        );
                      }}
                    />
                    <Button asChild size="xs" variant="ghost">
                      <Link href={`/model-lab?model=${m.id}`}>
                        <Printer /> Report
                      </Link>
                    </Button>
                  </span>
                ),
              },
            ]}
          />
        )}
        <p className="mt-2 text-[11px] text-muted-foreground">
          Model metrics in exports are out-of-sample walk-forward values. Direction accuracy {fmtPct(0.5, 0)} is the coin-flip reference; compare against the recorded baselines.
        </p>
      </Panel>
    </div>
  );
}
