import { useEffect, useReducer } from "react";
import { ApiError, getRun, subscribe, type RunEvent } from "@/lib/api";
import type { Check, Finding, Ledger, Run, RunStatus, Signal, Step, Verdict } from "@/lib/types";

export interface RunState {
  status: RunStatus;
  createdAt: string;
  url: string;
  title: string;
  screenshot: string | null;
  mobileScreenshot: string | null;
  pageWidth: number;
  pageHeight: number;
  statusText: string;
  evidenceImage: string | null;
  steps: ReadonlyMap<string, Step>;
  checks: ReadonlyMap<string, Check>;
  findings: ReadonlyMap<string, Finding>;
  signals: ReadonlyMap<string, Signal>;
  verdict: Verdict | null;
  ledger: Ledger | null;
  error: string | null;
}

type RunAction =
  | { type: "hydrated"; run: Run }
  | { type: "event"; event: RunEvent }
  | { type: "disconnected" }
  | { type: "unavailable"; message: string };

export const emptyRunState: RunState = {
  status: "running",
  createdAt: "",
  url: "",
  title: "",
  screenshot: null,
  mobileScreenshot: null,
  pageWidth: 0,
  pageHeight: 0,
  statusText: "",
  evidenceImage: null,
  steps: new Map(),
  checks: new Map(),
  findings: new Map(),
  signals: new Map(),
  verdict: null,
  ledger: null,
  error: null,
};

export function useRun(runId: string): RunState {
  const [state, dispatch] = useReducer(reduceRun, emptyRunState);

  useEffect(() => {
    const controller = new AbortController();
    let unsubscribe: (() => void) | null = null;

    getRun(runId, controller.signal).then(
      (run) => {
        if (controller.signal.aborted) return;
        dispatch({ type: "hydrated", run });
        if (run.status !== "running") return;
        unsubscribe = subscribe(runId, {
          onEvent: (event) => dispatch({ type: "event", event }),
          onDisconnect: () => dispatch({ type: "disconnected" }),
        });
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        dispatch({ type: "unavailable", message: describeFailure(failure) });
      },
    );

    return () => {
      controller.abort();
      unsubscribe?.();
    };
  }, [runId]);

  return state;
}

function reduceRun(state: RunState, action: RunAction): RunState {
  switch (action.type) {
    case "hydrated":
      return hydrate(action.run);
    case "event":
      return applyEvent(state, action.event);
    case "disconnected":
      if (state.status !== "running") return state;
      return {
        ...state,
        status: "failed",
        error: "The connection to the agent dropped. Refresh to pick up where it left off.",
      };
    case "unavailable":
      return { ...state, status: "failed", error: action.message };
  }
}

function hydrate(run: Run): RunState {
  return {
    status: run.status,
    createdAt: run.created_at ?? "",
    url: run.url,
    title: run.title,
    screenshot: run.screenshot,
    mobileScreenshot: run.mobile_screenshot ?? null,
    pageWidth: run.page_width,
    pageHeight: run.page_height,
    statusText: "",
    evidenceImage: run.evidence_image ?? null,
    steps: byId(run.steps ?? []),
    checks: byId(run.checks ?? []),
    findings: byId(run.findings),
    signals: byId(run.signals),
    verdict: run.verdict,
    ledger: run.status === "done" ? run.ledger : null,
    error: run.error,
  };
}

function applyEvent(state: RunState, event: RunEvent): RunState {
  switch (event.name) {
    case "run.started":
      return { ...state, url: event.data.url || state.url };
    case "page.captured":
      return {
        ...state,
        screenshot: event.data.screenshot,
        mobileScreenshot: event.data.mobile_screenshot ?? null,
        pageWidth: event.data.page_width,
        pageHeight: event.data.page_height,
        title: event.data.title || state.title,
      };
    case "status":
      return { ...state, statusText: event.data.text };
    case "step":
      return { ...state, steps: upsert(state.steps, event.data) };
    case "check":
      return { ...state, checks: upsert(state.checks, event.data) };
    case "evidence":
      return { ...state, evidenceImage: event.data.image };
    case "pin":
      return { ...state, findings: upsert(state.findings, event.data) };
    case "signal":
      return { ...state, signals: upsert(state.signals, event.data) };
    case "verdict":
      return { ...state, verdict: event.data };
    case "run.finished":
      return { ...state, status: "done", ledger: event.data };
    case "run.failed":
      return { ...state, status: "failed", error: event.data.message };
    case "run.cancelled":
      return { ...state, status: "cancelled" };
  }
}

function byId<Item extends { id: string }>(items: Item[]): ReadonlyMap<string, Item> {
  return new Map(items.map((item) => [item.id, item]));
}

function upsert<Item extends { id: string }>(items: ReadonlyMap<string, Item>, item: Item): ReadonlyMap<string, Item> {
  const next = new Map(items);
  next.set(item.id, item);
  return next;
}

function describeFailure(failure: unknown): string {
  if (failure instanceof ApiError && failure.status === 404) {
    return "This run doesn’t exist, or it is no longer kept.";
  }
  if (failure instanceof ApiError) return failure.message;
  return "The agent isn’t answering. Check that it is running, then refresh.";
}
