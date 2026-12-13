import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { BacktestsView } from "./view";

export const metadata: Metadata = { title: "Backtesting" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <BacktestsView />
    </Suspense>
  );
}
