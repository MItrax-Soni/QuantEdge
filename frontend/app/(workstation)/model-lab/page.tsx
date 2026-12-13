import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { ModelLabView } from "./view";

export const metadata: Metadata = { title: "Model Lab" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <ModelLabView />
    </Suspense>
  );
}
