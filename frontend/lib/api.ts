import type { Check, Finding, Ledger, Preview, Run, Signal, Step, Verdict } from "@/lib/types";

export const apiBase = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5001").replace(/\/+$/, "");

interface RunEventMap {
  "run.started": { run_id: string; url: string };
  "page.captured": {
    screenshot: string;
    mobile_screenshot: string | null;
    page_width: number;
    page_height: number;
    title: string;
  };
  status: { text: string };
  step: Step;
  check: Check;
  evidence: { image: string };
  pin: Finding;
  signal: Signal;
  verdict: Verdict;
  "run.finished": Ledger;
  "run.failed": { message: string };
  "run.cancelled": Record<string, never>;
}

export type RunEventName = keyof RunEventMap;

export type RunEvent = {
  [Name in RunEventName]: { name: Name; data: RunEventMap[Name] };
}[RunEventName];

interface RunHandlers {
  onEvent: (event: RunEvent) => void;
  onDisconnect: () => void;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const runEventNames: readonly RunEventName[] = [
  "run.started",
  "page.captured",
  "status",
  "step",
  "check",
  "evidence",
  "pin",
  "signal",
  "verdict",
  "run.finished",
  "run.failed",
  "run.cancelled",
];

const terminalEventNames: ReadonlySet<RunEventName> = new Set(["run.finished", "run.failed", "run.cancelled"]);

export function assetUrl(path: string): string {
  if (/^(https?:|data:|blob:)/i.test(path)) return path;
  return `${apiBase}${path.startsWith("/") ? path : `/${path}`}`;
}

const previews = new Map<string, Promise<Preview | null>>();
const settledPreviews = new Map<string, Preview | null>();
const previewQueue: (() => void)[] = [];
let previewsInFlight = 0;

export function settledPreview(url: string): Preview | null | undefined {
  return settledPreviews.get(url);
}

export function loadPreview(url: string): Promise<Preview | null> {
  const known = previews.get(url);
  if (known) return known;
  const pending = new Promise<Preview | null>((resolve) => {
    previewQueue.push(() => {
      previewsInFlight += 1;
      fetch(`${apiBase}/api/preview?url=${encodeURIComponent(url)}`)
        .then((response) => (response.ok ? (response.json() as Promise<Preview>) : null))
        .catch(() => null)
        .then((preview) => {
          settledPreviews.set(url, preview);
          resolve(preview);
          previewsInFlight -= 1;
          drainPreviews();
        });
    });
    drainPreviews();
  });
  previews.set(url, pending);
  return pending;
}

function drainPreviews() {
  while (previewsInFlight < 4 && previewQueue.length > 0) previewQueue.shift()?.();
}

export async function startRun(url: string, fresh = false): Promise<string> {
  const response = await fetch(`${apiBase}/api/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, fresh }),
  });
  if (!response.ok) throw await errorFrom(response);
  const body = (await response.json()) as { run_id: string };
  return body.run_id;
}

export async function getRun(id: string, signal?: AbortSignal): Promise<Run> {
  const response = await fetch(`${apiBase}/api/runs/${encodeURIComponent(id)}`, {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Run;
}

export async function cancelRun(id: string): Promise<void> {
  const response = await fetch(`${apiBase}/api/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
  if (!response.ok) throw await errorFrom(response);
}

function reportUrl(id: string): string {
  return `${apiBase}/api/runs/${encodeURIComponent(id)}/report.pdf`;
}

export async function downloadReport(id: string): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(reportUrl(id), { cache: "no-store" });
  if (!response.ok) throw await errorFrom(response);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const named = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition)?.[1];
  return { blob: await response.blob(), filename: named ? decodeURIComponent(named) : `vetted-${id}.pdf` };
}

export function subscribe(id: string, handlers: RunHandlers): () => void {
  const source = new EventSource(`${apiBase}/api/runs/${encodeURIComponent(id)}/events`);
  let active = true;

  const stop = () => {
    active = false;
    source.close();
  };

  for (const name of runEventNames) {
    source.addEventListener(name, (message: MessageEvent<string>) => {
      if (!active) return;
      const data = parseEventData(message.data);
      if (data === undefined) return;
      if (terminalEventNames.has(name)) stop();
      handlers.onEvent({ name, data } as RunEvent);
    });
  }

  source.addEventListener("error", () => {
    if (!active || source.readyState !== EventSource.CLOSED) return;
    stop();
    handlers.onDisconnect();
  });

  return stop;
}

function parseEventData(raw: string): unknown {
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return undefined;
  }
}

async function errorFrom(response: Response): Promise<ApiError> {
  const fallback = `The agent answered with ${response.status}.`;
  try {
    const body = (await response.json()) as { error?: unknown; message?: unknown };
    const message = typeof body.error === "string" ? body.error : body.message;
    return new ApiError(typeof message === "string" && message ? message : fallback, response.status);
  } catch {
    return new ApiError(fallback, response.status);
  }
}
