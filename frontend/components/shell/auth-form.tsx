"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, errorMessage } from "@/lib/api";
import { safeNext } from "@/lib/safe-next";
import type { Market, User } from "@/lib/types";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [market, setMarket] = useState<Market>("IN");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        mode === "login"
          ? await api.post<{ user: User }>("/auth/login", { email, password })
          : await api.post<{ user: User }>("/auth/register", { email, password, display_name: name, default_market: market });
      qc.setQueryData(["me"], res.user);
      try {
        window.localStorage.setItem("qe.market", JSON.stringify(res.user.default_market));
      } catch {
        /* storage unavailable */
      }
      router.replace(safeNext(params.get("next")));
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel space-y-4 p-6" noValidate={false}>
      <div>
        <h1 className="text-base font-semibold">{mode === "login" ? "Sign in" : "Create your workspace"}</h1>
        <p className="mt-1 text-xs text-muted-foreground">
          {mode === "login" ? "Access your research workstation." : "Strategies, models and paper accounts are private to your account."}
        </p>
      </div>
      {mode === "register" && (
        <div className="space-y-1.5">
          <Label htmlFor="name">Display name</Label>
          <Input id="name" required maxLength={120} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="email">Email</Label>
        <Input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="password">Password</Label>
        <Input
          id="password"
          type="password"
          required
          minLength={mode === "register" ? 8 : 1}
          maxLength={128}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {mode === "register" && <p className="text-[11px] text-muted-foreground">At least 8 characters.</p>}
      </div>
      {mode === "register" && (
        <div className="space-y-1.5">
          <Label>Default market</Label>
          <Select value={market} onValueChange={(v) => setMarket(v as Market)}>
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="IN">India — NSE / BSE (INR)</SelectItem>
              <SelectItem value="US">United States — NYSE / NASDAQ (USD)</SelectItem>
            </SelectContent>
          </Select>
        </div>
      )}
      {error && (
        <Alert variant="destructive" className="py-2">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <Button type="submit" className="w-full" disabled={busy}>
        {busy && <Loader2 className="animate-spin" />}
        {mode === "login" ? "Sign in" : "Create account"}
      </Button>
      <p className="text-center text-xs text-muted-foreground">
        {mode === "login" ? (
          <>
            New to QuantEdge?{" "}
            <Link className="text-primary hover:underline" href={`/register${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}>
              Create an account
            </Link>
          </>
        ) : (
          <>
            Already registered?{" "}
            <Link className="text-primary hover:underline" href="/login">
              Sign in
            </Link>
          </>
        )}
      </p>
    </form>
  );
}
