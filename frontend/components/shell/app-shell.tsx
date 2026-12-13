"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bell,
  ChevronDown,
  CircleUser,
  Database,
  LogOut,
  Menu,
  Search,
  Settings,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { MarketProvider, useMarket } from "@/components/market-context";
import { LoadingBlock, StatusBadge } from "@/components/qe/common";
import { GlobalSearch } from "@/components/shell/global-search";
import { NAV_GROUPS } from "@/components/shell/nav";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { Job, Market, ProviderHealth } from "@/lib/types";
import { cn } from "@/lib/utils";

function NavLinks({ pathname, onNavigate }: { pathname: string | null; onNavigate?: () => void }) {
  return (
    <>
      {NAV_GROUPS.map((g) => (
        <div key={g.label}>
          <div className="label-caps mb-1 px-2">{g.label}</div>
          <ul className="space-y-0.5">
            {g.items.map((it) => {
              const active = pathname !== null && (pathname === it.href || pathname.startsWith(`${it.href}/`));
              const Icon = it.icon;
              return (
                <li key={it.href}>
                  <Link
                    href={it.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground",
                      active && "bg-primary/10 text-foreground shadow-[inset_2px_0_0_var(--primary)]",
                    )}
                  >
                    <Icon className={cn("size-4", active && "text-primary")} aria-hidden />
                    {it.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </>
  );
}

function ActiveNavLinks({ onNavigate }: { onNavigate?: () => void }) {
  return <NavLinks pathname={usePathname()} onNavigate={onNavigate} />;
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Primary" className="flex h-full flex-col gap-4 overflow-y-auto px-3 py-4">
      <Link href="/overview" className="flex items-center gap-2 px-2" onClick={onNavigate}>
        <span className="grid size-7 place-items-center rounded-md bg-primary/15 text-primary">
          <Activity className="size-4" aria-hidden />
        </span>
        <span className="font-semibold tracking-tight">QuantEdge</span>
        <Badge variant="outline" className="ml-auto px-1.5 py-0 text-[10px] font-normal text-muted-foreground">
          research
        </Badge>
      </Link>
      {/* The current path is runtime data on dynamic routes: stream the active state in. */}
      <Suspense fallback={<NavLinks pathname={null} onNavigate={onNavigate} />}>
        <ActiveNavLinks onNavigate={onNavigate} />
      </Suspense>
      <div className="mt-auto rounded-md border border-dashed px-2.5 py-2 text-[11px] leading-relaxed text-muted-foreground">
        Educational research &amp; simulation. Data is provider-delayed. Not investment advice.
      </div>
    </nav>
  );
}

function ProviderStatus() {
  const q = useQuery({ queryKey: ["provider-health"], queryFn: () => api.get<ProviderHealth[]>("/health/data-providers"), refetchInterval: 60_000 });
  const primary = q.data?.find((p) => p.provider === "yfinance");
  const status = q.isError ? "down" : (primary?.status ?? "unknown");
  const dot = status === "ok" ? "bg-positive" : status === "degraded" ? "bg-warning" : status === "down" ? "bg-negative" : "bg-muted-foreground";
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" className="gap-1.5 text-xs text-muted-foreground" aria-label={`Data provider status: ${status}`}>
          <Database className="size-3.5" />
          <span className={cn("size-1.5 rounded-full", dot)} aria-hidden />
          <span className="hidden lg:inline">Data</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 space-y-3 text-xs">
        <div className="font-medium">Market data providers</div>
        {q.isError && <div className="text-negative">Cannot reach the QuantEdge API.</div>}
        {q.data?.map((p) => (
          <div key={p.provider} className="space-y-1 rounded-md border p-2">
            <div className="flex items-center justify-between">
              <span className="font-mono">{p.provider}</span>
              <StatusBadge status={p.status} />
            </div>
            <div className="text-muted-foreground">{p.notes}</div>
            <div className="text-muted-foreground">
              Last success: {relTime(p.last_success_at)}
              {p.consecutive_failures > 0 && ` · ${p.consecutive_failures} consecutive failures`}
            </div>
            {p.last_error && <div className="break-words text-negative">Last error ({relTime(p.last_error_at)}): {p.last_error}</div>}
          </div>
        ))}
      </PopoverContent>
    </Popover>
  );
}

const JOB_LINK: Record<string, (j: Job) => string | null> = {
  backtest: (j) => (j.entity_id ? `/backtests/${j.entity_id}` : "/backtests"),
  train: (j) => (j.entity_id ? `/model-lab?model=${j.entity_id}` : "/model-lab"),
  ingest: () => "/markets",
};

function Notifications() {
  const q = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api.get<Job[]>("/jobs", { limit: 12 }),
    refetchInterval: (query) => (query.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 2500 : 30_000),
  });
  const active = q.data?.filter((j) => j.status === "queued" || j.status === "running").length ?? 0;
  const failed = q.data?.filter((j) => j.status === "failed").length ?? 0;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon-sm" className="relative" aria-label={`Background jobs: ${active} active`}>
          <Bell />
          {active > 0 && <span className="absolute -top-0.5 -right-0.5 grid size-4 place-items-center rounded-full bg-primary text-[9px] font-bold text-primary-foreground">{active}</span>}
          {active === 0 && failed > 0 && <span className="absolute top-0.5 right-0.5 size-2 rounded-full bg-negative" aria-hidden />}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-96 p-0 text-xs">
        <div className="border-b px-3 py-2 font-medium">Background jobs</div>
        <div className="max-h-96 overflow-y-auto">
          {q.data?.length === 0 && <div className="px-3 py-6 text-center text-muted-foreground">No jobs yet. Backtests, model training and data refreshes appear here.</div>}
          {q.data?.map((j) => {
            const href = JOB_LINK[j.kind]?.(j) ?? null;
            const body = (
              <div className="space-y-0.5 border-b px-3 py-2 last:border-0 hover:bg-accent/40">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium capitalize">
                    {j.kind} {j.entity_id ? `#${j.entity_id}` : ""}
                  </span>
                  <StatusBadge status={j.status} />
                </div>
                {(j.error || j.message) && <div className={cn("line-clamp-2", j.error ? "text-negative" : "text-muted-foreground")}>{j.error ?? j.message}</div>}
                <div className="text-muted-foreground">{relTime(j.created_at)}</div>
              </div>
            );
            return href ? (
              <Link key={j.id} href={href} className="block">
                {body}
              </Link>
            ) : (
              <div key={j.id}>{body}</div>
            );
          })}
        </div>
      </PopoverContent>
    </Popover>
  );
}

function MarketSelector() {
  const { market, setMarket, currency, exchanges } = useMarket();
  return (
    <div className="flex items-center gap-2">
      <Select value={market} onValueChange={(v) => setMarket(v as Market)}>
        <SelectTrigger size="sm" className="h-7 w-[92px] text-xs" aria-label="Active market">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="IN">🇮🇳 India</SelectItem>
          <SelectItem value="US">🇺🇸 US</SelectItem>
        </SelectContent>
      </Select>
      <span className="hidden text-[11px] text-muted-foreground md:inline">
        {exchanges.join(" · ")} · <span className="num">{currency}</span>
      </span>
    </div>
  );
}

function UserMenu() {
  const me = useMe();
  const router = useRouter();
  const qc = useQueryClient();
  async function logout() {
    try {
      await api.post("/auth/logout");
    } finally {
      qc.clear();
      router.replace("/login");
      router.refresh();
    }
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" className="gap-1.5" aria-label="Account menu">
          <CircleUser className="size-4" />
          <span className="hidden max-w-32 truncate text-xs sm:inline">{me.data?.display_name ?? "Account"}</span>
          <ChevronDown className="size-3 opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel className="text-xs font-normal">
          <div className="font-medium text-foreground">{me.data?.display_name}</div>
          <div className="truncate text-muted-foreground">{me.data?.email}</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href="/settings">
            <Settings /> Settings
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={logout} variant="destructive">
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function Header({ onMenu }: { onMenu: () => void }) {
  const [searchOpen, setSearchOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <header className="sticky top-0 z-30 flex h-12 items-center gap-2 border-b bg-background/85 px-3 backdrop-blur md:px-4">
      <Button variant="ghost" size="icon-sm" className="md:hidden" onClick={onMenu} aria-label="Open navigation">
        <Menu />
      </Button>
      <button
        type="button"
        onClick={() => setSearchOpen(true)}
        className="flex h-7 w-full max-w-sm items-center gap-2 rounded-md border bg-panel/60 px-2.5 text-xs text-muted-foreground transition-colors hover:border-primary/40"
      >
        <Search className="size-3.5" aria-hidden />
        <span className="truncate">Search instruments or pages…</span>
        <kbd className="ml-auto hidden rounded border px-1 font-mono text-[10px] sm:inline">Ctrl K</kbd>
      </button>
      <div className="ml-auto flex items-center gap-1 md:gap-2">
        <MarketSelector />
        <ProviderStatus />
        <Notifications />
        <UserMenu />
      </div>
      <GlobalSearch open={searchOpen} onOpenChange={setSearchOpen} />
    </header>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileNav, setMobileNav] = useState(false);
  return (
    <MarketProvider>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-56 shrink-0 border-r bg-panel/40 md:block">
          <Sidebar />
        </aside>
        {mobileNav && (
          <div className="fixed inset-0 z-50 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
            <div className="absolute inset-0 bg-black/60" onClick={() => setMobileNav(false)} />
            <aside className="absolute inset-y-0 left-0 w-64 border-r bg-background">
              <Button variant="ghost" size="icon-sm" className="absolute top-3 right-2" onClick={() => setMobileNav(false)} aria-label="Close navigation">
                <X />
              </Button>
              <Sidebar onNavigate={() => setMobileNav(false)} />
            </aside>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <Header onMenu={() => setMobileNav(true)} />
          <main className="min-w-0 flex-1 px-3 py-5 md:px-6">
            {/* Pages are client-rendered against the API and read the clock/URL: stream them after the static shell. */}
            <Suspense fallback={<LoadingBlock rows={8} />}>{children}</Suspense>
          </main>
        </div>
      </div>
    </MarketProvider>
  );
}
