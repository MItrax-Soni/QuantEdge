import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { InstrumentView } from "./view";

export const metadata: Metadata = { title: "Instrument Research" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={10} />}>
      <InstrumentView />
    </Suspense>
  );
}
