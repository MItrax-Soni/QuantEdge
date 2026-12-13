"use client";

import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  /** Sort accessor; omit for unsortable columns. */
  sort?: (row: T) => number | string | null | undefined;
  align?: "left" | "right" | "center";
  className?: string;
}

/** Compact, sortable data table used for all tabular data in the workstation. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  empty,
  onRowClick,
  dense = true,
  maxHeight,
  initialSort,
  className,
  caption,
}: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T, i: number) => string | number;
  empty?: ReactNode;
  onRowClick?: (row: T) => void;
  dense?: boolean;
  maxHeight?: number;
  initialSort?: { key: string; dir: "asc" | "desc" };
  className?: string;
  caption?: string;
}) {
  const [sort, setSort] = useState(initialSort ?? null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col?.sort) return rows;
    const acc = col.sort;
    return [...rows].sort((a, b) => {
      const va = acc(a);
      const vb = acc(b);
      if (va === vb) return 0;
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      const r = va < vb ? -1 : 1;
      return sort.dir === "asc" ? r : -r;
    });
  }, [rows, sort, columns]);

  if (rows.length === 0 && empty) return <>{empty}</>;
  return (
    <div className={cn("overflow-auto rounded-md border", className)} style={maxHeight ? { maxHeight } : undefined}>
      <Table className="text-xs">
        {caption && <caption className="sr-only">{caption}</caption>}
        <TableHeader className="sticky top-0 z-10 bg-panel">
          <TableRow className="hover:bg-transparent">
            {columns.map((c) => {
              const active = sort?.key === c.key;
              const Icon = !c.sort ? null : active ? (sort!.dir === "asc" ? ArrowUp : ArrowDown) : ArrowUpDown;
              return (
                <TableHead
                  key={c.key}
                  className={cn("h-8 whitespace-nowrap text-[11px] font-medium text-muted-foreground uppercase tracking-wide", c.align === "right" && "text-right", c.align === "center" && "text-center", c.className)}
                  aria-sort={active ? (sort!.dir === "asc" ? "ascending" : "descending") : undefined}
                >
                  {c.sort ? (
                    <button
                      type="button"
                      className={cn("inline-flex items-center gap-1 uppercase tracking-wide hover:text-foreground", c.align === "right" && "flex-row-reverse")}
                      onClick={() => setSort(active && sort!.dir === "desc" ? { key: c.key, dir: "asc" } : { key: c.key, dir: "desc" })}
                    >
                      {c.header}
                      {Icon && <Icon className="size-3 opacity-60" aria-hidden />}
                    </button>
                  ) : (
                    c.header
                  )}
                </TableHead>
              );
            })}
          </TableRow>
        </TableHeader>
        <TableBody>
          {sorted.map((r, i) => (
            <TableRow
              key={rowKey(r, i)}
              className={cn(onRowClick && "cursor-pointer")}
              onClick={onRowClick ? () => onRowClick(r) : undefined}
              tabIndex={onRowClick ? 0 : undefined}
              onKeyDown={onRowClick ? (e) => (e.key === "Enter" ? onRowClick(r) : undefined) : undefined}
            >
              {columns.map((c) => (
                <TableCell key={c.key} className={cn(dense ? "py-1.5" : "py-2.5", c.align === "right" && "num text-right", c.align === "center" && "text-center", c.className)}>
                  {c.cell(r)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
