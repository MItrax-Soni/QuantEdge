import type { Metadata } from "next";

import { PortfolioView } from "./view";

export const metadata: Metadata = { title: "Portfolio Optimizer" };

export default function Page() {
  return <PortfolioView />;
}
