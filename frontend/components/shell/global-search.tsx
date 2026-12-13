"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { ALL_NAV } from "@/components/shell/nav";
import { Badge } from "@/components/ui/badge";
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { api } from "@/lib/api";
import type { Instrument } from "@/lib/types";

export function GlobalSearch({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q);
  const res = useQuery({
    queryKey: ["global-search", dq],
    enabled: open && dq.trim().length > 0,
    queryFn: () => api.get<Instrument[]>("/instruments/search", { q: dq, limit: 12 }),
    staleTime: 60_000,
  });
  const go = (href: string) => {
    onOpenChange(false);
    setQ("");
    router.push(href);
  };
  const pages = ALL_NAV.filter((n) => !q || n.label.toLowerCase().includes(q.toLowerCase()));
  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title="Search QuantEdge" description="Search instruments and pages">
      <Command shouldFilter={false}>
      <CommandInput placeholder="Symbol, company or page…" value={q} onValueChange={setQ} />
      <CommandList>
        <CommandEmpty>{res.isFetching ? "Searching…" : "No matches."}</CommandEmpty>
        {(res.data?.length ?? 0) > 0 && (
          <CommandGroup heading="Instruments">
            {res.data!.map((i) => (
              <CommandItem key={i.id} value={`inst-${i.id}-${i.symbol}-${i.company_name}`} onSelect={() => go(`/research/${i.id}`)}>
                <span className="font-mono text-xs font-semibold">{i.symbol}</span>
                <span className="truncate text-xs text-muted-foreground">{i.company_name}</span>
                <Badge variant="outline" className="ml-auto px-1 py-0 text-[10px] font-normal">
                  {i.exchange}
                </Badge>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {pages.length > 0 && (
          <CommandGroup heading="Pages">
            {pages.map((p) => (
              <CommandItem key={p.href} value={`page-${p.label}`} onSelect={() => go(p.href)}>
                <p.icon className="size-4" />
                {p.label}
                <span className="ml-auto text-[11px] text-muted-foreground">{p.description}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
      </CommandList>
      </Command>
    </CommandDialog>
  );
}
