import type { Metadata } from "next";

import { ResearchIndexView } from "./view";

export const metadata: Metadata = { title: "Instrument Research" };

export default function Page() {
  return <ResearchIndexView />;
}
