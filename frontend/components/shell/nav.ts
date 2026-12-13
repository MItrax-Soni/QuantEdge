import {
  BarChart3,
  BookMarked,
  BrainCircuit,
  CandlestickChart,
  FileText,
  FlaskConical,
  Gauge,
  Globe2,
  LayoutDashboard,
  type LucideIcon,
  PieChart,
  Settings,
  ShieldAlert,
  Wallet,
  Workflow,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  description: string;
}

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Workspace",
    items: [
      { href: "/overview", label: "Overview", icon: LayoutDashboard, description: "Workstation summary" },
      { href: "/markets", label: "Markets", icon: Globe2, description: "Sessions, indices, universe" },
      { href: "/watchlists", label: "Watchlists", icon: BookMarked, description: "Tracked instruments" },
      { href: "/research", label: "Instrument Research", icon: CandlestickChart, description: "Charts, indicators, analytics" },
    ],
  },
  {
    label: "Quant",
    items: [
      { href: "/forecasting", label: "AI Forecasting", icon: BrainCircuit, description: "Model forecasts with intervals" },
      { href: "/model-lab", label: "Model Lab", icon: FlaskConical, description: "Train and evaluate models" },
      { href: "/strategies", label: "Strategy Lab", icon: Workflow, description: "Rule-based strategies" },
      { href: "/backtests", label: "Backtesting", icon: BarChart3, description: "Historical simulation" },
    ],
  },
  {
    label: "Portfolio",
    items: [
      { href: "/portfolio", label: "Portfolio Optimizer", icon: PieChart, description: "Allocation and frontier" },
      { href: "/risk", label: "Risk Analytics", icon: ShieldAlert, description: "VaR, CVaR, drawdown, beta" },
      { href: "/paper", label: "Paper Trading", icon: Wallet, description: "Simulated accounts" },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/reports", label: "Reports", icon: FileText, description: "Exports and printable reports" },
      { href: "/settings", label: "Settings", icon: Settings, description: "Profile, thresholds, providers" },
    ],
  },
];

export const ALL_NAV = NAV_GROUPS.flatMap((g) => g.items);
export const GaugeIcon = Gauge;
