"use client";

import { motion } from "motion/react";
import { Citations } from "@/components/SourceChip";
import { axisNames } from "@/lib/labels";
import type { AxisName, Signal, Verdict } from "@/lib/types";

const axes: AxisName[] = ["real", "alive", "trust"];

const rubric: { source: string; factor: string }[] = [
  { source: "The vendor’s own site", factor: "0.5x" },
  { source: "Time: domain age, archives, release history", factor: "1x" },
  { source: "Third-party records: registers, stores, databases", factor: "1.5x" },
  { source: "Independent people: customers, press, community", factor: "2x" },
];

export default function Scorecard({ verdict, signals }: { verdict: Verdict; signals: ReadonlyMap<string, Signal> }) {
  const score = verdict.score ?? null;
  const values: Record<AxisName, number> = {
    real: score ? score.real : percent(verdict.real.score),
    alive: score ? score.alive : percent(verdict.alive.score),
    trust: score ? score.trust : percent(verdict.trust.score),
  };
  const contributions = [...(score?.lines ?? [])]
    .sort((first, second) => Math.abs(second.points) - Math.abs(first.points))
    .slice(0, 8);

  return (
    <div>
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">Scores out of 100</caption>
        <tbody>
          {axes.map((axis, index) => (
            <tr key={axis} className="border-b border-line/10 last:border-b-0">
              <th scope="row" className="w-32 py-3 pr-4 align-top text-sm font-medium sm:w-36">
                {axisNames[axis]}
              </th>
              <td className="py-3 align-top">
                <div className="flex items-center gap-4">
                  <div
                    role="meter"
                    aria-label={`${axisNames[axis]} score`}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={values[axis]}
                    className="relative h-1 flex-1 overflow-hidden bg-line/10"
                  >
                    <motion.div
                      className="absolute inset-y-0 left-0 bg-ink"
                      initial={{ width: 0 }}
                      whileInView={{ width: `${values[axis]}%` }}
                      viewport={{ once: true }}
                      transition={{ duration: 0.6, delay: index * 0.08, ease: [0.22, 1, 0.36, 1] }}
                    />
                  </div>
                  <span className="w-8 text-right font-mono text-sm font-medium tabular-nums">{values[axis]}</span>
                </div>
                {verdict[axis].line ? (
                  <p className="mt-1.5 text-[13px] leading-relaxed text-muted">{verdict[axis].line}</p>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {score && score.caps.length > 0 ? (
        <ul className="mt-4 space-y-1.5">
          {score.caps.map((cap) => (
            <li key={cap} className="flex items-baseline gap-3 text-[13px] text-rust">
              <span className="label shrink-0">Cap</span>
              <span>{cap}</span>
            </li>
          ))}
        </ul>
      ) : null}
      <details className="group mt-5 border-t border-line/10 pt-4">
        <summary className="text-link w-fit cursor-pointer list-none text-sm font-medium text-accent [&::-webkit-details-marker]:hidden">
          <span className="group-open:hidden">How the score works</span>
          <span className="hidden group-open:inline">Hide how the score works</span>
        </summary>
        <div className="mt-4 space-y-4 text-[13px] leading-relaxed text-ink/80">
          <p>
            Every checked signal adds or removes points. How many depends on how hard the signal is to fake, times how
            much it matters (weight 1 to 3).
          </p>
          <table className="w-full border-collapse">
            <tbody>
              {rubric.map((row) => (
                <tr key={row.source} className="border-t border-line/10">
                  <td className="py-1.5 pr-4">{row.source}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{row.factor}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>
            A contradicted claim counts 1.5x. An unverified one counts 0.5x. The total blends the five lenses: Product
            25%, Security 25%, Reputation 20%, Technology 15% and Business 15%. Deal-breakers, like a dead site or an
            insolvent company, cap the total.
          </p>
          <p className="font-mono text-xs">70 and up: Green. 45 to 69: Yellow. Under 45: Red.</p>
          {contributions.length > 0 ? (
            <div>
              <p className="label text-muted">Largest contributions to this score</p>
              <ol className="mt-2">
                {contributions.map((line) => (
                  <li
                    key={`${line.signal_id}-${line.axis}`}
                    className="grid grid-cols-[3.5rem_2.25rem_minmax(0,1fr)] gap-x-3 border-t border-line/10 py-1.5"
                  >
                    <span
                      className="text-right font-mono tabular-nums"
                      style={{ color: line.points >= 0 ? "var(--moss)" : "var(--rust)" }}
                    >
                      {signed(line.points)}
                    </span>
                    <span className="font-mono text-muted">{line.tier}</span>
                    <span>
                      {line.text}
                      <Citations sources={signals.get(line.signal_id)?.sources ?? []} limit={2} />
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}
        </div>
      </details>
    </div>
  );
}

function percent(value: number): number {
  const scaled = value > 1 ? value : value * 100;
  return Math.round(Math.min(100, Math.max(0, scaled)));
}

function signed(points: number): string {
  const magnitude = Math.abs(points).toFixed(1).replace(/\.0$/, "");
  return `${points >= 0 ? "+" : "−"}${magnitude}`;
}
