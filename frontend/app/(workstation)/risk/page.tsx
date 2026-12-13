import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { RiskView } from "./view";

export const metadata: Metadata = { title: "Risk Analytics" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <RiskView />
    </Suspense>
  );
}
