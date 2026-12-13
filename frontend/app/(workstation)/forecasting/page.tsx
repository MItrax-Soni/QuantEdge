import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { ForecastingView } from "./view";

export const metadata: Metadata = { title: "AI Forecasting" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <ForecastingView />
    </Suspense>
  );
}
