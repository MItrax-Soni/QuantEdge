"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { useMarket } from "@/components/market-context";
import { ErrorNote, LoadingBlock, PageHeader, Panel, Signed } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { InstrumentPicker } from "@/components/qe/instrument-picker";
import { api } from "@/lib/api";
import { fmtDate, fmtMoney, fmtNum } from "@/lib/format";
import type { InstrumentRow } from "@/lib/types";

export function ResearchIndexView() {
  const { market, currency } = useMarket();
  const router = useRouter();
  const uni = useQuery({ queryKey: ["universe", market, "all", "all", ""], queryFn: () => api.get<InstrumentRow[]>("/markets/universe", { market }) });
  return (
    <div className="space-y-4">
      <PageHeader
        title="Instrument Research"
        description="Select an instrument for price charts, technical indicators, return and risk analytics, benchmark comparison and data provenance."
        actions={<InstrumentPicker value={null} market={market} includeIndices onChange={(i) => router.push(`/research/${i.id}`)} placeholder="Search instrument…" className="w-72" />}
      />
      <Panel title={`${market} universe`} subtitle={`Prices in ${currency}; indices in points`}>
        {uni.isLoading ? <LoadingBlock rows={8} /> : uni.isError ? <ErrorNote error={uni.error} onRetry={() => uni.refetch()} /> : (
          <DataTable
            rows={uni.data!}
            rowKey={(r) => r.instrument.id}
            maxHeight={640}
            onRowClick={(r) => router.push(`/research/${r.instrument.id}`)}
            columns={[
              { key: "symbol", header: "Symbol", sort: (r) => r.instrument.symbol, cell: (r) => <span className="font-mono font-semibold">{r.instrument.symbol}</span> },
              { key: "name", header: "Name", sort: (r) => r.instrument.company_name, cell: (r) => r.instrument.company_name },
              { key: "ex", header: "Exch.", sort: (r) => r.instrument.exchange, cell: (r) => r.instrument.exchange },
              { key: "sector", header: "Sector", sort: (r) => r.instrument.sector ?? "", cell: (r) => <span className="text-muted-foreground">{r.instrument.sector ?? (r.instrument.asset_type === "index" ? "Index" : "—")}</span> },
              { key: "close", header: "Last close", align: "right", sort: (r) => r.snapshot.last_close ?? null, cell: (r) => (r.instrument.asset_type === "index" ? fmtNum(r.snapshot.last_close) : fmtMoney(r.snapshot.last_close, r.instrument.currency)) },
              { key: "chg", header: "1D", align: "right", sort: (r) => r.snapshot.change_pct ?? null, cell: (r) => <Signed value={r.snapshot.change_pct} /> },
              { key: "asof", header: "As of", align: "right", cell: (r) => <span className={r.snapshot.is_stale ? "text-warning" : "text-muted-foreground"}>{r.snapshot.has_data ? fmtDate(r.snapshot.last_session) : "no data"}</span> },
            ]}
          />
        )}
      </Panel>
    </div>
  );
}
