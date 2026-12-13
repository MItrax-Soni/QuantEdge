"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Save } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { useMarket } from "@/components/market-context";
import { ErrorNote, KeyValues, LoadingBlock, PageHeader, Panel, StatusBadge } from "@/components/qe/common";
import { DataTable } from "@/components/qe/data-table";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { fmtDateTime, relTime } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { Market, ProviderHealth, RiskThresholds, User } from "@/lib/types";

const THRESHOLD_FIELDS: { key: keyof RiskThresholds; label: string; hint: string; max: number }[] = [
  { key: "var_95_1d", label: "1-day 95% VaR", hint: "Alert when historical VaR exceeds this loss fraction", max: 0.99 },
  { key: "max_drawdown", label: "Max drawdown", hint: "Alert when the historical maximum drawdown is deeper", max: 0.99 },
  { key: "annualized_volatility", label: "Annualized volatility", hint: "Alert above this volatility", max: 4.99 },
  { key: "max_position_weight", label: "Largest position weight", hint: "Concentration alert", max: 1 },
];

const DEFAULTS: RiskThresholds = { var_95_1d: 0.03, max_drawdown: 0.2, annualized_volatility: 0.35, max_position_weight: 0.4 };

function useSaveMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<{ display_name: string; default_market: Market; risk_thresholds: RiskThresholds }>) => api.patch<User>("/auth/me", body),
    onSuccess: (u) => {
      qc.setQueryData(["me"], u);
      qc.invalidateQueries({ queryKey: ["overview"] });
      toast.success("Settings saved");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

function ProfileForm({ user }: { user: User }) {
  const { setMarket } = useMarket();
  const save = useSaveMe();
  const [name, setName] = useState(user.display_name);
  const [defMarket, setDefMarket] = useState<Market>(user.default_market);
  return (
    <Panel title="Profile">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ display_name: name.trim(), default_market: defMarket });
          setMarket(defMarket);
        }}
      >
        <div className="space-y-1">
          <Label htmlFor="settings-email" className="text-xs">Email</Label>
          <Input id="settings-email" className="h-8" value={user.email} disabled />
        </div>
        <div className="space-y-1">
          <Label htmlFor="dn" className="text-xs">
            Display name
          </Label>
          <Input id="dn" className="h-8" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="st-default-market" className="text-xs">Default market</Label>
          <Select value={defMarket} onValueChange={(v) => setDefMarket(v as Market)}>
            <SelectTrigger id="st-default-market" className="h-8 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="IN">India: NSE / BSE (INR)</SelectItem>
              <SelectItem value="US">United States: NYSE / NASDAQ (USD)</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-[11px] text-muted-foreground">Member since {fmtDateTime(user.created_at)}</span>
          <Button type="submit" size="sm" disabled={!name.trim() || save.isPending}>
            <Save /> Save profile
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ThresholdsForm({ user }: { user: User }) {
  const save = useSaveMe();
  const [th, setTh] = useState<RiskThresholds>({ ...DEFAULTS, ...(user.preferences.risk_thresholds ?? {}) });
  const thValid = THRESHOLD_FIELDS.every((f) => th[f.key] > 0 && th[f.key] <= f.max);
  return (
    <Panel title="Risk alert thresholds" subtitle="Used by Risk Analytics and the Overview alerts (fractions, e.g. 0.03 = 3%)">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ risk_thresholds: th });
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {THRESHOLD_FIELDS.map((f) => (
            <div key={f.key} className="space-y-1">
              <Label htmlFor={f.key} className="text-xs">
                {f.label}
              </Label>
              <Input id={f.key} type="number" step={0.005} min={0.001} max={f.max} className="num h-8" value={th[f.key]} onChange={(e) => setTh({ ...th, [f.key]: Number(e.target.value) })} />
              <p className="text-[11px] text-muted-foreground">{f.hint}</p>
            </div>
          ))}
        </div>
        <div className="flex justify-end gap-2">
          <Button type="button" size="sm" variant="ghost" onClick={() => setTh(DEFAULTS)}>
            Restore defaults
          </Button>
          <Button type="submit" size="sm" disabled={!thValid || save.isPending}>
            <Save /> Save thresholds
          </Button>
        </div>
      </form>
    </Panel>
  );
}

export function SettingsView() {
  const me = useMe();
  const qc = useQueryClient();
  const router = useRouter();
  const providers = useQuery({ queryKey: ["provider-health"], queryFn: () => api.get<ProviderHealth[]>("/health/data-providers") });
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.get<{ status: string; database: string; time: string }>("/health") });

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
    <div className="space-y-4">
      <PageHeader title="Settings" description="Profile, defaults, risk alert thresholds and data-provider status." />
      {me.isLoading ? (
        <LoadingBlock rows={6} />
      ) : me.isError ? (
        <ErrorNote error={me.error} />
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          <ProfileForm key={`p-${me.data!.id}`} user={me.data!} />
          <ThresholdsForm key={`t-${me.data!.id}`} user={me.data!} />
        </div>
      )}
      <Panel title="Data providers" subtitle="QuantEdge stores provider data with provenance; failures are recorded, never hidden">
        {providers.isLoading ? (
          <LoadingBlock />
        ) : providers.isError ? (
          <ErrorNote error={providers.error} />
        ) : (
          <DataTable
            rows={providers.data!}
            rowKey={(p) => p.provider}
            columns={[
              { key: "p", header: "Provider", cell: (p) => <span className="font-mono">{p.provider}</span> },
              { key: "s", header: "Status", cell: (p) => <StatusBadge status={p.status} /> },
              { key: "a", header: "Adjustment", cell: (p) => <span className="text-muted-foreground">{p.adjustment_policy}</span> },
              { key: "ok", header: "Last success", cell: (p) => relTime(p.last_success_at) },
              { key: "f", header: "Failures", align: "right", cell: (p) => p.consecutive_failures },
              { key: "e", header: "Last error", cell: (p) => <span className="block max-w-72 truncate text-muted-foreground" title={p.last_error ?? ""}>{p.last_error ?? "—"}</span> },
              { key: "n", header: "Notes", cell: (p) => <span className="block max-w-80 text-[11px] text-muted-foreground">{p.notes}</span> },
            ]}
          />
        )}
      </Panel>
      <div className="grid gap-3 lg:grid-cols-2">
        <Panel title="System">
          {health.isError ? (
            <ErrorNote error={health.error} />
          ) : (
            <KeyValues
              items={[
                ["API", health.data ? <StatusBadge key="a" status={health.data.status} /> : "…"],
                ["Database", health.data?.database ?? "…"],
                ["Server time (UTC)", health.data ? fmtDateTime(health.data.time, "UTC") : "…"],
                ["Brokerage connectivity", "None. Paper trading is simulated only"],
              ]}
            />
          )}
        </Panel>
        <Panel title="Session">
          <p className="mb-3 text-xs text-muted-foreground">Your session is an httpOnly cookie; signing out clears it on this device.</p>
          <Button variant="outline" size="sm" onClick={logout}>
            <LogOut /> Sign out
          </Button>
        </Panel>
      </div>
    </div>
  );
}
