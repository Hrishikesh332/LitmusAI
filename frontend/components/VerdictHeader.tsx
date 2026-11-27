"use client";

import type { ReactNode } from "react";
import Lenses from "@/components/Lenses";
import Marked from "@/components/Marked";
import Reveal from "@/components/Reveal";
import Scorecard from "@/components/Scorecard";
import {
  decisionColors,
  decisionWords,
  domainOf,
  flagColors,
  flagGroupWords,
  flagOf,
  flagOrder,
  labelColorWords,
  labelDecisions,
  twoDigits,
} from "@/lib/labels";
import type { Verdict } from "@/lib/types";

const dateFormat = new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric" });

interface VerdictHeaderProps {
  verdict: Verdict;
  url: string;
  runId: string;
  createdAt: string;
}

export default function VerdictHeader({ verdict, url, runId, createdAt }: VerdictHeaderProps) {
  const decision = verdict.score?.decision ?? labelDecisions[verdict.label];
  const highlights = verdict.highlights ?? [];
  const nextSteps = verdict.next_steps ?? [];
  const lenses = verdict.lenses ?? [];
  const flagged = flagOrder.map((flag) => ({
    flag,
    reasons: verdict.reasons.filter((reason) => flagOf(reason) === flag),
  }));
  const owner = verdict.vendor && verdict.vendor !== verdict.product ? verdict.vendor : "";
  const date = createdAt ? dateFormat.format(new Date(createdAt)) : "";

  return (
    <section aria-labelledby="decision-word" className="border-t-2 border-ink">
      <div className="label flex flex-wrap justify-between gap-x-6 gap-y-1 py-3 text-muted">
        <span>Inspection report</span>
        <span className="flex gap-5 tabular-nums">
          {date ? <span>{date}</span> : null}
          <span>Run {runId.slice(0, 8)}</span>
        </span>
      </div>
      <Row label="Vendor">
        <p className="text-lg font-medium">{verdict.product || verdict.company || domainOf(url)}</p>
        {owner ? <p className="mt-0.5 text-[15px] text-muted">by {owner}</p> : null}
        <p className="mt-0.5 font-mono text-[13px] text-muted">{domainOf(url)}</p>
      </Row>
      <Row label="Decision">
        <Reveal className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
          <div>
            <h1
              id="decision-word"
              className="text-[44px] font-semibold leading-none tracking-[-0.03em] sm:text-[64px]"
              style={{ color: decisionColors[decision] }}
            >
              {decisionWords[decision]}
            </h1>
            <p className="mt-3 flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted">
              <span>
                Confidence <span className="tabular-nums text-ink">{Math.round(unit(verdict.confidence) * 100)}%</span>
              </span>
              <span className="flex items-center gap-1.5">
                Stackgini label
                <span
                  aria-hidden="true"
                  className="size-2 rounded-full"
                  style={{ background: decisionColors[decision] }}
                />
                <span className="text-ink">{labelColorWords[verdict.label]}</span>
              </span>
            </p>
          </div>
          {verdict.score ? (
            <p className="font-mono tabular-nums" aria-label={`Score ${verdict.score.overall} out of 100`}>
              <span className="text-[44px] font-medium leading-none tracking-[-0.02em] sm:text-[56px]">
                {verdict.score.overall}
              </span>
              <span className="ml-2 text-lg text-muted">/ 100</span>
            </p>
          ) : null}
        </Reveal>
      </Row>
      <Row label="Summary">
        <p className="max-w-3xl text-xl leading-snug tracking-[-0.01em] sm:text-[22px]">
          <Marked text={verdict.summary} highlights={highlights} />
        </p>
        {verdict.reasoning ? (
          <p className="mt-4 max-w-3xl text-[15px] leading-relaxed text-muted">
            <Marked text={verdict.reasoning} highlights={highlights} />
          </p>
        ) : null}
      </Row>
      {lenses.length > 0 ? (
        <Row label="Five lenses">
          <Lenses lenses={lenses} highlights={highlights} />
        </Row>
      ) : null}
      <Row label="Scorecard">
        <Scorecard verdict={verdict} />
      </Row>
      {nextSteps.length > 0 ? (
        <Row label="Before you buy">
          <ol className="space-y-3">
            {nextSteps.map((step, index) => (
              <li key={step} className="grid grid-cols-[2rem_minmax(0,1fr)] text-base leading-relaxed">
                <span className="pt-0.5 font-mono text-sm tabular-nums text-accent">{twoDigits(index + 1)}</span>
                <span>
                  <Marked text={step} highlights={highlights} />
                </span>
              </li>
            ))}
          </ol>
        </Row>
      ) : null}
      <Row label="Flags">
        <div className="grid gap-x-8 gap-y-6 sm:grid-cols-3">
          {flagged.map(({ flag, reasons }) => (
            <div key={flag} className="min-w-0">
              <p className="flex items-baseline gap-2 border-b border-line/15 pb-2">
                <span
                  className="font-mono text-2xl font-medium tabular-nums"
                  style={{ color: reasons.length > 0 ? flagColors[flag] : "var(--muted)" }}
                >
                  {reasons.length}
                </span>
                <span className="text-sm text-muted">{flagGroupWords[flag]}</span>
              </p>
              {reasons.length > 0 ? (
                <ul className="mt-3 space-y-2.5">
                  {reasons.map((reason) => (
                    <li key={reason.signal_id} className="flex gap-2.5 text-[14px] leading-snug">
                      <span
                        aria-hidden="true"
                        className="mt-[7px] size-1.5 shrink-0 rounded-full"
                        style={{ background: flagColors[flag] }}
                      />
                      <span>
                        <Marked text={reason.text} highlights={highlights} />
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-[14px] text-muted">None identified.</p>
              )}
            </div>
          ))}
        </div>
      </Row>
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-x-8 gap-y-2 border-t border-line/15 py-6 sm:grid-cols-[9rem_minmax(0,1fr)]">
      <p className="label pt-1 text-muted">{label}</p>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

function unit(value: number): number {
  const scaled = value > 1 ? value / 100 : value;
  return Math.min(1, Math.max(0, scaled));
}
