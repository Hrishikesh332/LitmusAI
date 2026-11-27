"use client";

import { Fragment } from "react";
import FlagIcon from "@/components/FlagIcon";
import type { Highlight, HighlightTone } from "@/lib/types";

const toneColors: Record<HighlightTone, string> = {
  danger: "var(--rust)",
  warning: "var(--amber)",
  good: "var(--moss)",
};

export default function Marked({ text, highlights }: { text: string; highlights: Highlight[] }) {
  const parts = splitByPhrases(text, highlights);
  return (
    <>
      {parts.map((part, index) =>
        part.tone ? (
          <Flagged key={index} tone={part.tone}>
            {part.text}
          </Flagged>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </>
  );
}

function Flagged({ tone, children }: { tone: HighlightTone; children: string }) {
  const color = toneColors[tone];
  const [first, ...rest] = children.split(" ");
  return (
    <mark
      data-tone={tone}
      className="box-decoration-clone bg-transparent font-medium"
      style={{
        color,
        backgroundImage: `linear-gradient(transparent 66%, color-mix(in srgb, ${color} 15%, transparent) 66%)`,
      }}
    >
      <span className="whitespace-nowrap">
        <FlagIcon color={color} className="mr-[0.25em] inline size-[0.8em] align-baseline" />
        {first}
      </span>
      {rest.length > 0 ? ` ${rest.join(" ")}` : null}
    </mark>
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
