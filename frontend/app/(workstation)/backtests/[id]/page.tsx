import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { BacktestResultView } from "./view";

export const metadata: Metadata = { title: "Backtest results" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={10} />}>
      <BacktestResultView />
    </Suspense>
  );
}
