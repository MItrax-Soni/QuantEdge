import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { StrategiesView } from "./view";

export const metadata: Metadata = { title: "Strategy Lab" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <StrategiesView />
    </Suspense>
  );
}
