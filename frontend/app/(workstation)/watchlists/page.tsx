import type { Metadata } from "next";

import { WatchlistsView } from "./view";

export const metadata: Metadata = { title: "Watchlists" };

export default function Page() {
  return <WatchlistsView />;
}
