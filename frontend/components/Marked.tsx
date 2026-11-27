"use client";

import { motion } from "motion/react";
import { Fragment } from "react";
import type { Highlight, HighlightTone } from "@/lib/types";

const toneStyles: Record<HighlightTone, { color: string; background: string }> = {
  danger: { color: "var(--rust)", background: "color-mix(in srgb, var(--rust) 7%, var(--card))" },
  warning: { color: "var(--amber)", background: "color-mix(in srgb, var(--amber) 8%, var(--card))" },
  good: { color: "var(--moss)", background: "color-mix(in srgb, var(--moss) 7%, var(--card))" },
};

export default function Marked({ text, highlights }: { text: string; highlights: Highlight[] }) {
  const parts = splitByPhrases(text, highlights);
  return (
    <>
      {parts.map((part, index) =>
        part.tone ? (
          <Stamp key={index} tone={part.tone}>
            {part.text}
          </Stamp>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </>
  );
}

function Stamp({ tone, children }: { tone: HighlightTone; children: string }) {
  const style = toneStyles[tone];
  return (
    <motion.mark
      data-tone={tone}
      initial={{ scale: 1.06, opacity: 0.4 }}
      whileInView={{ scale: 1, opacity: 1 }}
      viewport={{ once: true }}
      transition={{ duration: 0.35, ease: [0.2, 1.4, 0.4, 1] }}
      className="mx-px inline-flex items-center gap-1 whitespace-nowrap rounded-[3px] border px-1.5 py-px align-[0.08em] font-mono text-[0.78em] font-medium uppercase leading-[1.35] tracking-[0.06em]"
      style={{
        color: style.color,
        backgroundColor: style.background,
        borderColor: `color-mix(in srgb, ${style.color} 45%, transparent)`,
      }}
    >
      <ToneGlyph tone={tone} />
      {children}
    </motion.mark>
  );
}

function ToneGlyph({ tone }: { tone: HighlightTone }) {
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true" className="size-[0.85em] shrink-0">
      {tone === "danger" ? (
        <path
          d="M3.2 3.2l5.6 5.6M8.8 3.2l-5.6 5.6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
        />
      ) : null}
      {tone === "warning" ? (
        <path
          d="M6 1.8l4.6 8.2H1.4L6 1.8z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.4"
          strokeLinejoin="round"
        />
      ) : null}
      {tone === "good" ? (
        <path
          d="M2.4 6.3l2.3 2.3 4.9-5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : null}
    </svg>
  );
}

function splitByPhrases(text: string, highlights: Highlight[]): { text: string; tone: HighlightTone | null }[] {
  const usable = highlights
    .filter((highlight) => highlight.phrase.trim().length > 1)
    .sort((first, second) => second.phrase.length - first.phrase.length);
  if (usable.length === 0 || !text) return [{ text, tone: null }];
  const tones = new Map(usable.map((highlight) => [normalise(highlight.phrase), highlight.tone]));
  const pattern = new RegExp(
    `(?<![\\p{L}\\p{N}])(${usable.map((highlight) => toPattern(highlight.phrase)).join("|")})(?![\\p{L}\\p{N}])`,
    "giu",
  );
  const parts: { text: string; tone: HighlightTone | null }[] = [];
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0;
    if (start > cursor) parts.push({ text: text.slice(cursor, start), tone: null });
    parts.push({ text: match[0], tone: tones.get(normalise(match[0])) ?? usable[0].tone });
    cursor = start + match[0].length;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor), tone: null });
  return parts;
}

function toPattern(phrase: string): string {
  return phrase
    .trim()
    .split(/\s+/)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/['’]/g, "['’]"))
    .join("\\s+");
}

function normalise(phrase: string): string {
  return phrase.trim().toLowerCase().replace(/’/g, "'").replace(/\s+/g, " ");
}
