import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/qe/common";

import { PaperView } from "./view";

export const metadata: Metadata = { title: "Paper Trading" };

export default function Page() {
  return (
    <Suspense fallback={<LoadingBlock rows={8} />}>
      <PaperView />
    </Suspense>
  );
}
