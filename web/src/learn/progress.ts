"use client";

import { useMemo, useSyncExternalStore } from "react";

export type Saved = { lessons: string[]; answers: Record<string, number>; submitted: boolean; checklist: number[] };
export const EMPTY: Saved = { lessons: [], answers: {}, submitted: false, checklist: [] };

const listeners = new Set<() => void>();
const keyOf = (slug: string) => `tp-learn:${slug}`;
const read = (slug: string) => { try { return localStorage.getItem(keyOf(slug)) ?? ""; } catch { return ""; } };
const subscribe = (cb: () => void) => { listeners.add(cb); window.addEventListener("storage", cb); return () => { listeners.delete(cb); window.removeEventListener("storage", cb); }; };

export function save(slug: string, value: Saved) {
  try { localStorage.setItem(keyOf(slug), JSON.stringify(value)); } catch { /* private mode: progress simply is not kept */ }
  listeners.forEach((l) => l());
}

/** Progress for one course, saved in this browser only. */
export function useSaved(slug: string): Saved {
  const raw = useSyncExternalStore(subscribe, () => read(slug), () => "");
  return useMemo(() => {
    if (!raw) return EMPTY;
    try { return { ...EMPTY, ...(JSON.parse(raw) as Partial<Saved>) }; } catch { return EMPTY; }
  }, [raw]);
}
