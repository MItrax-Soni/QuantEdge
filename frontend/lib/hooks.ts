"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from "react";

import { api } from "@/lib/api";
import type { Instrument, Job, User } from "@/lib/types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("/auth/me"), staleTime: 60_000 });
}

/** Instrument metadata cache keyed by id (used to label ids in tables). */
export function useInstrumentMap(ids: number[]) {
  const unique = Array.from(new Set(ids)).sort((a, b) => a - b);
  return useQuery({
    queryKey: ["instrument-map", unique],
    enabled: unique.length > 0,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const rows = await api.get<Instrument[]>("/instruments/batch", { ids: unique.join(",") });
      return Object.fromEntries(rows.map((i) => [i.id, i])) as Record<number, Instrument>;
    },
  });
}

/** Poll a background job until it finishes; returns the latest job state. */
export function useJob(jobId: number | null | undefined, onDone?: (job: Job) => void) {
  const qc = useQueryClient();
  const done = useRef(false);
  const q = useQuery({
    queryKey: ["job", jobId],
    enabled: Boolean(jobId),
    queryFn: () => api.get<Job>(`/jobs/${jobId}`),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s === "succeeded" || s === "failed" ? false : 1200;
    },
  });
  useEffect(() => {
    done.current = false;
  }, [jobId]);
  useEffect(() => {
    const job = q.data;
    if (job && (job.status === "succeeded" || job.status === "failed") && !done.current) {
      done.current = true;
      qc.invalidateQueries({ queryKey: ["jobs"] });
      onDone?.(job);
    }
  }, [q.data, onDone, qc]);
  return q;
}

const LOCAL_EVENT = "qe:local-state";

function subscribeLocal(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(LOCAL_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(LOCAL_EVENT, onChange);
  };
}

/** UI preference persisted in localStorage (never used for financial data). SSR renders ``initial``. */
export function useLocalState<T>(key: string, initial: T): [T, (v: T) => void] {
  const raw = useSyncExternalStore(
    subscribeLocal,
    () => {
      try {
        return window.localStorage.getItem(key);
      } catch {
        return null;
      }
    },
    () => null,
  );
  const value = useMemo(() => {
    if (raw === null) return initial;
    try {
      return JSON.parse(raw) as T;
    } catch {
      return initial;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `initial` is a constant default per call site
  }, [raw]);
  const set = useCallback(
    (v: T) => {
      try {
        window.localStorage.setItem(key, JSON.stringify(v));
      } catch {
        /* storage unavailable */
      }
      window.dispatchEvent(new Event(LOCAL_EVENT));
    },
    [key],
  );
  return [value, set];
}
