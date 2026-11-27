"use client";

import { motion } from "motion/react";
import type { ReactNode } from "react";
import FlagIcon from "@/components/FlagIcon";
import Lenses from "@/components/Lenses";
import Marked from "@/components/Marked";
import Scorecard from "@/components/Scorecard";
import { Citations } from "@/components/SourceChip";
import Tag, { FlagTag } from "@/components/Tag";
import {
  domainOf,
  flagColors,
  flagGroupWords,
  flagOf,
  flagOrder,
  labelColorWords,
  labelFlags,
  twoDigits,
} from "@/lib/labels";
import type { Flag, Signal, Verdict } from "@/lib/types";

const dateFormat = new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric" });

const softBackgrounds: Record<Flag, string> = {
  green: "bg-moss-soft",
  yellow: "bg-amber-soft",
  red: "bg-rust-soft",
};

const scoreBands: { flag: Flag; span: number; className: string }[] = [
  { flag: "red", span: 45, className: "bg-rust-edge" },
  { flag: "yellow", span: 25, className: "bg-amber-edge" },
  { flag: "green", span: 30, className: "bg-moss-edge" },
];

interface VerdictHeaderProps {
  verdict: Verdict;
  url: string;
  createdAt: string;
  signals: ReadonlyMap<string, Signal>;
  actions?: ReactNode;
}

export default function VerdictHeader({ verdict, url, createdAt, signals, actions }: VerdictHeaderProps) {
  const overall = labelFlags[verdict.label];
  const highlights = verdict.highlights ?? [];
  const nextSteps = verdict.next_steps ?? [];
  const lenses = verdict.lenses ?? [];
  const flagged = flagOrder.map((flag) => ({
    flag,
    reasons: verdict.reasons.filter((reason) => flagOf(reason) === flag),
  }));
  const domain = domainOf(url);
  const name = verdict.company || domain;
  const product = verdict.product && verdict.product !== name ? verdict.product : "";
  const date = createdAt ? dateFormat.format(new Date(createdAt)) : "";
  const score = verdict.score ? Math.round(Math.min(100, Math.max(0, verdict.score.overall))) : null;

  return (
    <section aria-labelledby="vendor-name">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="label text-accent">Diligence report</p>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {verdict.provisional ? <Tag tone="unsure">Provisional</Tag> : null}
          {date ? <span className="font-mono text-xs tabular-nums text-muted">Checked {date}</span> : null}
          {actions}
        </div>
      </div>
      <h1
        id="vendor-name"
        className="mt-4 break-words text-[2.5rem] font-semibold leading-[1.05] tracking-[-0.025em] sm:text-[56px]"
      >
        {name}
      </h1>
      {domain !== name ? <p className="mt-3 font-mono text-sm text-muted">{domain}</p> : null}
      {product ? <p className="mt-2 line-clamp-2 max-w-3xl text-lg text-muted">{product}</p> : null}

      <div
        className={`frame mt-10 grid gap-px bg-line/10 shadow-soft sm:grid-cols-2 ${
          score !== null ? "lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,0.9fr)]" : ""
        }`}
      >
        <div
          className={`p-6 sm:p-8 ${score !== null ? "sm:col-span-2 lg:col-span-1" : ""} ${softBackgrounds[overall]}`}
        >
          <p className="label" style={{ color: flagColors[overall] }}>
            Verdict
          </p>
          <div className="mt-4 flex items-center gap-4">
            <motion.span
              data-verdict-flag
              className="origin-bottom-left"
              initial={{ rotate: -14, scale: 0.8 }}
              animate={{ rotate: 0, scale: 1 }}
              transition={{ type: "spring", stiffness: 180, damping: 11, delay: 0.15 }}
            >
              <FlagIcon color={flagColors[overall]} className="size-11 sm:size-14" />
            </motion.span>
            <p
              id="overall-word"
              className="text-[48px] font-semibold leading-none tracking-[-0.03em] sm:text-[60px]"
              style={{ color: flagColors[overall] }}
            >
              {labelColorWords[verdict.label]}
            </p>
          </div>
          <p className="mt-5 font-mono text-xs tabular-nums text-ink/65">
            {Math.round(unit(verdict.confidence) * 100)}% confidence
          </p>
        </div>
        {score !== null ? (
          <div className="bg-card p-6 sm:p-8">
            <p className="label text-muted">Score</p>
            <p className="mt-4 flex items-baseline gap-2 font-mono tabular-nums">
              <span className="text-[48px] font-medium leading-none tracking-[-0.02em] sm:text-[56px]">{score}</span>
              <span className="text-base text-muted">/ 100</span>
            </p>
            <div aria-hidden="true" className="mt-6">
              <div className="relative">
                <div className="flex h-1.5 gap-0.5 overflow-hidden rounded-full">
                  {scoreBands.map((band) => (
                    <span key={band.flag} className={band.className} style={{ flex: band.span }} />
                  ))}
                </div>
                <motion.span
                  className="absolute -top-[6px] h-[18px] w-[3px] -translate-x-1/2 rounded-full bg-ink ring-2 ring-card"
                  initial={{ left: "0%" }}
                  animate={{ left: `${score}%` }}
                  transition={{ duration: 0.9, delay: 0.2, ease: [0.22, 1, 0.36, 1] }}
                />
              </div>
              <div className="relative mt-2 h-3 font-mono text-[10px] tabular-nums text-muted">
                <span className="absolute left-[45%] -translate-x-1/2">45</span>
                <span className="absolute left-[70%] -translate-x-1/2">70</span>
              </div>
            </div>
          </div>
        ) : null}
        <div className="bg-card p-6 sm:p-8">
          <p className="label text-muted">Flags</p>
          <ul className="mt-4 space-y-3" aria-label="Flag count">
            {flagged.map(({ flag, reasons }) => (
              <li
                key={flag}
                className={`flex items-center justify-between gap-4 ${reasons.length > 0 ? "" : "opacity-45"}`}
              >
                <FlagTag flag={flag} />
                <span className="font-mono text-xl font-medium tabular-nums">
                  {reasons.length}
                  <span className="sr-only"> {flagGroupWords[flag].toLowerCase()}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <p className="mt-10 max-w-3xl text-xl leading-relaxed tracking-[-0.01em] sm:text-[24px]">
        <Marked text={verdict.summary} highlights={highlights} />
      </p>

      {verdict.reasons.length > 0 || nextSteps.length > 0 ? (
        <div className="mt-14 grid gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          {verdict.reasons.length > 0 ? (
            <Block label="Why this verdict">
              <ul className="border-t border-line/10">
                {flagged.flatMap(({ flag, reasons }) =>
                  reasons.map((reason) => (
                    <li
                      key={reason.signal_id}
                      className="grid gap-x-4 gap-y-2 border-b border-line/10 py-4 sm:grid-cols-[5.75rem_minmax(0,1fr)]"
                    >
                      <span>
                        <FlagTag flag={flag} />
                      </span>
                      <p className="text-[15px] leading-relaxed">
                        {reason.text}
                        <Citations
                          sources={
                            reason.sources.length > 0 ? reason.sources : (signals.get(reason.signal_id)?.sources ?? [])
                          }
                        />
                      </p>
                    </li>
                  )),
                )}
              </ul>
            </Block>
          ) : null}
          {nextSteps.length > 0 ? (
            <Block label="What to check next">
              <ol className="border-t border-line/10">
                {nextSteps.map((step, index) => (
                  <li
                    key={step}
                    className="grid grid-cols-[2.25rem_minmax(0,1fr)] border-b border-line/10 py-4 text-[15px] leading-relaxed"
                  >
                    <span className="pt-0.5 font-mono text-xs tabular-nums text-accent">{twoDigits(index + 1)}</span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </Block>
          ) : null}
        </div>
      ) : null}

      {lenses.length > 0 ? (
        <Block label="Five lenses" className="mt-14">
          <Lenses lenses={lenses} signals={signals} />
        </Block>
      ) : null}

      <Block label="In depth" className="mt-14">
        <details className="group/depth border-t border-line/10 pt-4">
          <summary className="text-link w-fit cursor-pointer list-none text-[15px] font-medium text-accent [&::-webkit-details-marker]:hidden">
            <span className="group-open/depth:hidden">Show the reasoning and scorecard</span>
            <span className="hidden group-open/depth:inline">Hide the reasoning and scorecard</span>
          </summary>
          {verdict.reasoning ? (
            <p className="mt-5 max-w-3xl text-[15px] leading-relaxed">
              <Marked text={verdict.reasoning} highlights={highlights} />
            </p>
          ) : null}
          <div className="mt-6 max-w-3xl">
            <Scorecard verdict={verdict} signals={signals} />
          </div>
        </details>
      </Block>
    </section>
  );
}

function Block({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className={className}>
      <p className="label text-muted">{label}</p>
      <div className="mt-3">{children}</div>
    </div>
  );
}

function unit(value: number): number {
  const scaled = value > 1 ? value / 100 : value;
  return Math.min(1, Math.max(0, scaled));
}
