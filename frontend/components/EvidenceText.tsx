"use client";

import { motion, type Variants } from "motion/react";
import type { ReactNode } from "react";
import Marked from "@/components/Marked";
import { SourceMark } from "@/components/SourceChip";
import type { EvidenceItem } from "@/lib/evidence";
import { axisNames, cleanQuote, flagColors, flagWords, importanceWords, sourceKindWords, tierNames } from "@/lib/labels";
import type { Highlight, Importance } from "@/lib/types";

const importanceStyles: Record<Importance, string> = {
  high: "border-ink bg-ink text-bg",
  medium: "border-ink/40 text-ink",
  low: "border-line/15 text-muted",
};

const container: Variants = {
  hidden: {},
  shown: { transition: { staggerChildren: 0.09, delayChildren: 0.2 } },
};

const line: Variants = {
  hidden: { opacity: 0, y: 10 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } },
};

export default function EvidenceText({
  item,
  highlights,
  reveal = false,
  titleId,
}: {
  item: EvidenceItem;
  highlights: Highlight[];
  reveal?: boolean;
  titleId?: string;
}) {
  const quote = item.quote ? cleanQuote(item.quote.quote) : "";

  return (
    <motion.div variants={container} initial={reveal ? "hidden" : false} animate="shown" className="min-w-0">
      {item.kind === "problem" ? (
        <Line>
          <p className="label text-accent">Problems spotted on the site</p>
        </Line>
      ) : null}
      <Line>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {item.importance ? (
            <span className={`label rounded-[3px] border px-1.5 py-0.5 ${importanceStyles[item.importance]}`}>
              {importanceWords[item.importance]}
            </span>
          ) : null}
          {item.state ? (
            <span className="label" style={{ color: item.state.color }}>
              {item.state.word}
            </span>
          ) : item.flag ? (
            <span className="label flex items-center gap-1.5" style={{ color: flagColors[item.flag] }}>
              <span aria-hidden="true" className="size-2 rounded-full" style={{ background: flagColors[item.flag] }} />
              {flagWords[item.flag]}
            </span>
          ) : (
            <span className="label" style={{ color: item.direction === 1 ? "var(--moss)" : "var(--rust)" }}>
              {item.direction === 1 ? "For" : "Against"}
            </span>
          )}
          {item.axis ? (
            <span className="flex items-center gap-3 font-mono text-[11px] uppercase tracking-[0.06em] text-muted">
              {axisNames[item.axis]}
              {item.tier ? (
                <>
                  <span aria-hidden="true" className="h-3 w-px bg-line/20" />
                  {tierNames[item.tier]}
                </>
              ) : null}
            </span>
          ) : null}
        </div>
      </Line>
      <Line>
        <h3 id={titleId} className="mt-4 text-2xl font-medium leading-snug tracking-[-0.015em] sm:text-[26px]">
          <Marked text={item.title} highlights={highlights} />
        </h3>
      </Line>
      {item.observation ? (
        <Line>
          <p className="mt-3 text-[15px] leading-relaxed text-muted">{item.observation}</p>
        </Line>
      ) : null}
      {item.note ? (
        <Line>
          <p className="mt-4 text-[15px] leading-relaxed">
            <span className="label mr-2 text-muted">In the verdict</span>
            <Marked text={item.note} highlights={highlights} />
          </p>
        </Line>
      ) : null}
      {quote ? (
        <Line>
          <blockquote
            data-verbatim
            className="mt-6 border-l-2 border-line/25 pl-4 text-[15px] leading-relaxed text-ink/85"
          >
            {quote}
          </blockquote>
        </Line>
      ) : null}
      {item.sources.length > 0 ? (
        <Line>
          <ul className="mt-6 space-y-3 border-t border-line/10 pt-4">
            {item.sources.slice(0, 3).map((source) => (
              <li key={source.url} className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                <span className="text-[13px] text-muted">
                  <SourceMark url={source.url} favicon={source.favicon} />
                </span>
                <span className="label text-muted/80">{sourceKindWords[source.kind]}</span>
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-link text-sm font-medium text-accent"
                >
                  Open source
                </a>
                {source.archived_url ? (
                  <a
                    href={source.archived_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-link text-sm font-medium text-accent"
                  >
                    Archived copy
                  </a>
                ) : null}
              </li>
            ))}
          </ul>
        </Line>
      ) : null}
    </motion.div>
  );
}

function Line({ children }: { children: ReactNode }) {
  return <motion.div variants={line}>{children}</motion.div>;
}
