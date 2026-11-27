import { useSyncExternalStore } from "react";

interface RecentCheck {
  runId: string;
  url: string;
  at: number;
}

const storageKey = "vetted.recent";
const limit = 5;
const nothing: RecentCheck[] = [];
const listeners = new Set<() => void>();
let cached: { raw: string | null; list: RecentCheck[] } = { raw: null, list: nothing };

export function rememberCheck(check: RecentCheck) {
  try {
    const next = [check, ...readChecks().filter((item) => item.runId !== check.runId)].slice(0, limit);
    window.localStorage.setItem(storageKey, JSON.stringify(next));
    listeners.forEach((listener) => listener());
  } catch {}
}

export function useRecentChecks(): RecentCheck[] {
  return useSyncExternalStore(subscribe, readChecks, () => nothing);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function readChecks(): RecentCheck[] {
  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(storageKey);
  } catch {
    return nothing;
  }
  if (raw === cached.raw) return cached.list;
  cached = { raw, list: parseChecks(raw) };
  return cached.list;
}

function parseChecks(raw: string | null): RecentCheck[] {
  if (!raw) return nothing;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return nothing;
    return parsed.filter(
      (item): item is RecentCheck =>
        typeof item === "object" &&
        item !== null &&
        typeof (item as RecentCheck).runId === "string" &&
        typeof (item as RecentCheck).url === "string" &&
        typeof (item as RecentCheck).at === "number",
    );
  } catch {
    return nothing;
  }
}
