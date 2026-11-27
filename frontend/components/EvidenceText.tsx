"use client";

import { motion, type Variants } from "motion/react";
import type { ReactNode } from "react";
import Marked from "@/components/Marked";
import { Citations, SourceCard } from "@/components/SourceChip";
import Tag, { FlagTag } from "@/components/Tag";
import type { EvidenceItem } from "@/lib/evidence";
import { cleanQuote, flagWords, importanceWords } from "@/lib/labels";
import type { Highlight } from "@/lib/types";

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
        <div className="flex flex-wrap items-center gap-2">
          {item.state ? (
            <Tag tone={item.state.tone}>{item.state.word}</Tag>
          ) : item.flag ? (
            <FlagTag flag={item.flag}>{flagWords[item.flag]}</FlagTag>
          ) : (
            <Tag tone={item.direction === 1 ? "good" : "bad"}>{item.direction === 1 ? "For" : "Against"}</Tag>
          )}
          {item.importance ? <Tag tone="neutral">{importanceWords[item.importance]} importance</Tag> : null}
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
          <div className="mt-6 border-t border-line/10 pt-4">
            <p className="label mb-3 text-muted">
              {item.sources.length === 1 ? "Source" : `${item.sources.length} sources`}
            </p>
            <ul className="grid gap-2">
              {item.sources.slice(0, 4).map((source) => (
                <li key={source.url}>
                  <SourceCard source={source} />
                </li>
              ))}
            </ul>
            {item.sources.length > 4 ? (
              <p className="mt-2 flex flex-wrap items-center gap-x-1 text-xs text-muted">
                And
                <Citations sources={item.sources.slice(4)} limit={6} />
              </p>
            ) : null}
          </div>
        </Line>
      ) : null}
    </motion.div>
  );
}

function Line({ children }: { children: ReactNode }) {
  return <motion.div variants={line}>{children}</motion.div>;
}
