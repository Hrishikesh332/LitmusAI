"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { CheckArchive, tallyOf } from "@/components/Checks";
import Pipeline from "@/components/Pipeline";
import { formatSeconds } from "@/lib/labels";
import type { Check, Step } from "@/lib/types";

interface ResearchTrailProps {
  steps: ReadonlyMap<string, Step>;
  checks: ReadonlyMap<string, Check>;
  seconds: number | null;
}

export default function ResearchTrail({ steps, checks, seconds }: ResearchTrailProps) {
  const [open, setOpen] = useState(false);
  const tally = tallyOf(checks.values());
  const figures: { value: string; label: string }[] = [
    { value: String(steps.size), label: "steps" },
    { value: String(tally.checks), label: "checks" },
    { value: String(tally.sources), label: "sources read" },
  ];
  if (seconds) figures.push({ value: formatSeconds(seconds), label: "in total" });

  if (steps.size === 0 && checks.size === 0) return null;

  return (
    <div className="border-y border-line/15">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="research-trail"
        onClick={() => setOpen((current) => !current)}
        className="group flex w-full cursor-pointer flex-wrap items-end justify-between gap-x-6 gap-y-3 py-6 text-left"
      >
        <span>
          <span className="block text-2xl font-semibold tracking-[-0.02em]">How the agent got here</span>
          <span className="mt-2 flex flex-wrap gap-x-5 gap-y-1">
            {figures.map((figure) => (
              <span key={figure.label} className="text-[13px] text-muted">
                <span className="mr-1.5 font-mono font-medium tabular-nums text-ink">{figure.value}</span>
                {figure.label}
              </span>
            ))}
          </span>
        </span>
        <span className="text-link text-sm font-medium text-accent">{open ? "Hide the trail" : "Show the trail"}</span>
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            id="research-trail"
            key="trail"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="grid gap-10 pb-8 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
              <div>
                <p className="label mb-3 text-muted">Steps</p>
                <Pipeline steps={steps} />
              </div>
              <div>
                <p className="label mb-3 text-muted">Every check</p>
                <CheckArchive checks={checks} />
              </div>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
