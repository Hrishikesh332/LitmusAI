"use client";

import { ScanBar } from "@/components/StatusLine";
import { formatSeconds, twoDigits } from "@/lib/labels";
import type { Step, StepState } from "@/lib/types";

const parallelGroups: readonly (readonly string[])[] = [
  ["read", "look"],
  ["facts", "probe", "stack", "comply", "verify"],
];

const railColors: Record<StepState, string> = {
  waiting: "transparent",
  running: "var(--accent)",
  done: "rgb(10 10 12 / 0.55)",
  failed: "var(--rust)",
};

export default function Pipeline({ steps }: { steps: ReadonlyMap<string, Step> }) {
  const ordered = Array.from(steps.values());
  const stages = stagesOf(ordered);
  if (stages.length === 0) return null;
  const numberOf = (step: Step) => ordered.indexOf(step) + 1;

  return (
    <ol aria-label="Research steps" className="border-l border-line/10">
      {stages.map((stage) => (
        <li key={stage[0].id} className="relative">
          <span
            aria-hidden="true"
            className="absolute -left-px inset-y-0 w-[2px] transition-colors duration-500"
            style={{ backgroundColor: railColors[stageState(stage)] }}
          />
          {stage.length > 1 ? (
            <div className="relative my-2.5 ml-3 rounded-md border border-line/10 py-0.5">
              <span className="label absolute -top-2 right-3 bg-[var(--surface)] px-1.5 leading-4 text-muted">
                In parallel
              </span>
              {stage.map((step) => (
                <StepRow key={step.id} step={step} number={numberOf(step)} inset />
              ))}
            </div>
          ) : (
            <StepRow step={stage[0]} number={numberOf(stage[0])} />
          )}
        </li>
      ))}
    </ol>
  );
}

function StepRow({ step, number, inset = false }: { step: Step; number: number; inset?: boolean }) {
  const waiting = step.state === "waiting";

  return (
    <div
      className={`grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-baseline gap-x-2 py-2 ${inset ? "pl-3 pr-3" : "pl-4"}`}
    >
      <span className={`font-mono text-[11px] tabular-nums ${waiting ? "text-muted/60" : "text-muted"}`}>
        {twoDigits(number)}
      </span>
      <p className="truncate text-sm">
        <span className={waiting ? "text-muted/70" : "font-medium text-ink"}>{step.label}</span>
        {step.detail ? <span className="ml-2.5 text-[13px] text-muted">{step.detail}</span> : null}
      </p>
      <StepOutcome step={step} />
    </div>
  );
}

function StepOutcome({ step }: { step: Step }) {
  if (step.state === "running") {
    return (
      <span className="flex items-center gap-2 self-center">
        <ScanBar className="w-10" />
        <span className="sr-only">Running</span>
      </span>
    );
  }
  if (step.state === "failed") return <span className="label text-rust">Failed</span>;
  if (step.state === "waiting") return <span className="label text-muted/60">Waiting</span>;
  return (
    <span className="inline-flex items-center gap-1.5 font-mono text-[11px] tabular-nums text-muted">
      <svg viewBox="0 0 12 12" aria-hidden="true" className="size-3 text-moss">
        <path
          d="M2.5 6.2l2.2 2.2 4.8-4.9"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      {step.seconds > 0 ? formatSeconds(step.seconds) : "Done"}
    </span>
  );
}

function stageState(stage: Step[]): StepState {
  if (stage.some((step) => step.state === "failed")) return "failed";
  if (stage.some((step) => step.state === "running")) return "running";
  if (stage.every((step) => step.state === "done")) return "done";
  return "waiting";
}

function stagesOf(steps: Step[]): Step[][] {
  const placed = new Set<string>();
  const stages: Step[][] = [];
  for (const step of steps) {
    if (placed.has(step.id)) continue;
    const group = parallelGroups.find((members) => members.includes(step.id));
    const stage = group ? steps.filter((candidate) => group.includes(candidate.id)) : [step];
    stage.forEach((member) => placed.add(member.id));
    stages.push(stage);
  }
  return stages;
}
