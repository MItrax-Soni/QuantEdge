"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, ChevronsUpDown, Search, X } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { api } from "@/lib/api";
import type { Instrument, Market } from "@/lib/types";
import { cn } from "@/lib/utils";

function useSearch(q: string, market?: Market, includeIndices = false, assetType?: string) {
  return useQuery({
    queryKey: ["instrument-search", q, market, includeIndices, assetType],
    queryFn: async () => {
      const rows = await api.get<Instrument[]>("/instruments/search", { q, market, asset_type: assetType, limit: 40 });
      return includeIndices ? rows : rows.filter((r) => r.asset_type !== "index");
    },
    staleTime: 60_000,
  });
}

function InstrumentItemLabel({ i }: { i: Instrument }) {
  return (
    <div className="flex w-full min-w-0 items-center gap-2">
      <span className="font-mono text-xs font-semibold">{i.symbol}</span>
      <span className="truncate text-xs text-muted-foreground">{i.company_name}</span>
      <Badge variant="outline" className="ml-auto shrink-0 px-1 py-0 text-[10px] font-normal">
        {i.exchange}
      </Badge>
    </div>
  );
}

export function InstrumentPicker({
  value,
  onChange,
  market,
  includeIndices = false,
  assetType,
  placeholder = "Select instrument",
  className,
}: {
  value: Instrument | null;
  onChange: (i: Instrument) => void;
  market?: Market;
  includeIndices?: boolean;
  assetType?: string;
  placeholder?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q);
  const res = useSearch(dq, market, includeIndices, assetType);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" role="combobox" aria-expanded={open} className={cn("w-full justify-between font-normal", className)}>
          {value ? (
            <span className="truncate">
              <span className="font-mono font-semibold">{value.symbol}</span> <span className="text-muted-foreground">· {value.exchange}</span>
            </span>
          ) : (
            <span className="text-muted-foreground">{placeholder}</span>
          )}
          <ChevronsUpDown className="opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[360px] p-0" align="start">
        <Command shouldFilter={false}>
          <CommandInput placeholder="Search symbol or company…" value={q} onValueChange={setQ} />
          <CommandList>
            {res.isLoading && <div className="p-3 text-xs text-muted-foreground">Searching…</div>}
            {res.isError && <div className="p-3 text-xs text-negative">Search failed</div>}
            <CommandEmpty>No instruments found.</CommandEmpty>
            <CommandGroup>
              {(res.data ?? []).map((i) => (
                <CommandItem
                  key={i.id}
                  value={String(i.id)}
                  onSelect={() => {
                    onChange(i);
                    setOpen(false);
                  }}
                >
                  <InstrumentItemLabel i={i} />
                  {value?.id === i.id && <Check className="size-3.5" />}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

export function InstrumentMultiPicker({
  value,
  onChange,
  market,
  max = 10,
  className,
}: {
  value: Instrument[];
  onChange: (v: Instrument[]) => void;
  market?: Market;
  max?: number;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q);
  const res = useSearch(dq, market);
  const ids = new Set(value.map((v) => v.id));
  return (
    <div className={cn("space-y-2", className)}>
      <div className="flex min-h-8 flex-wrap gap-1.5">
        {value.map((i) => (
          <Badge key={i.id} variant="secondary" className="gap-1 pr-1 font-mono">
            {i.symbol}
            <span className="font-sans text-[10px] text-muted-foreground">{i.exchange}</span>
            <button type="button" aria-label={`Remove ${i.symbol}`} onClick={() => onChange(value.filter((v) => v.id !== i.id))} className="rounded p-0.5 hover:bg-muted">
              <X className="size-3" />
            </button>
          </Badge>
        ))}
        {value.length === 0 && <span className="text-xs text-muted-foreground">No instruments selected</span>}
      </div>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm" disabled={value.length >= max}>
            <Search /> Add instrument {value.length >= max && `(max ${max})`}
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-[360px] p-0" align="start">
          <Command shouldFilter={false}>
            <CommandInput placeholder="Search symbol or company…" value={q} onValueChange={setQ} />
            <CommandList>
              <CommandEmpty>No instruments found.</CommandEmpty>
              <CommandGroup>
                {(res.data ?? []).map((i) => (
                  <CommandItem
                    key={i.id}
                    value={String(i.id)}
                    disabled={ids.has(i.id)}
                    onSelect={() => {
                      if (!ids.has(i.id) && value.length < max) onChange([...value, i]);
                    }}
                  >
                    <InstrumentItemLabel i={i} />
                    {ids.has(i.id) && <Check className="size-3.5" />}
                  </CommandItem>
                ))}
              </CommandGroup>
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
    </div>
  );
}
