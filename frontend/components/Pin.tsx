"use client";

import { motion } from "motion/react";
import { boxSourceWords, pinColors, pinWords } from "@/lib/labels";
import type { Finding } from "@/lib/types";

export interface PinBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface PinProps {
  finding: Finding;
  number: number;
  box: PinBox;
  highlighted: boolean;
  receded: boolean;
  onSelect: (findingId: string) => void;
}

export function pinBoxOf(finding: Finding): PinBox | null {
  const [x1, y1, x2, y2] = finding.bbox_2d;
  if (![x1, y1, x2, y2].every(Number.isFinite) || x2 <= x1 || y2 <= y1) return null;
  return { left: x1 / 10, top: y1 / 10, width: (x2 - x1) / 10, height: (y2 - y1) / 10 };
}

export default function Pin({ finding, number, box, highlighted, receded, onSelect }: PinProps) {
  const color = pinColors[finding.state];
  const looking = finding.state === "looking";
  const cardSide = box.left + box.width / 2 > 50 ? "right-0" : "left-0";
  const cardEdge = box.top + box.height > 78 ? "bottom-full mb-7" : "top-full mt-2";

  return (
    <motion.button
      type="button"
      onClick={() => onSelect(finding.id)}
      aria-label={`Finding ${number}: ${finding.label}, ${pinWords[finding.state].toLowerCase()}`}
      data-pin={number}
      initial={{ opacity: 0 }}
      animate={{ opacity: receded ? 0.3 : 1 }}
      transition={{ duration: 0.3, ease: "easeOut" }}
      className={`group absolute cursor-pointer rounded-[3px] transition-[color,box-shadow] duration-300 ease-out hover:z-30 focus-visible:z-30 ${
        highlighted ? "z-20" : "z-10"
      }`}
      style={{
        left: `${box.left}%`,
        top: `${box.top}%`,
        width: `${box.width}%`,
        height: `${box.height}%`,
        color,
        boxShadow: highlighted ? `0 0 0 4px color-mix(in srgb, ${color} 22%, transparent)` : "none",
      }}
    >
      <span
        className={`absolute inset-0 rounded-[3px] border-[1.5px] border-current shadow-[0_0_0_1px_rgb(255_255_255/0.55)] ${
          looking ? "border-dashed" : ""
        }`}
      />
      <span
        className="absolute -top-[17px] left-[-1px] rounded-t-[3px] px-1 font-mono text-[10px] font-medium leading-4 text-white"
        style={{ backgroundColor: looking ? "rgb(10 10 12 / 0.6)" : color }}
      >
        {String(number).padStart(2, "0")}
      </span>
      <span
        role="tooltip"
        className={`pointer-events-none absolute hidden w-64 max-w-[72vw] rounded-md border border-line/10 bg-card p-3.5 text-left shadow-float group-hover:block group-hover:animate-rise group-focus-visible:block ${cardSide} ${cardEdge}`}
      >
        <span className="label block" style={{ color: looking ? "var(--muted)" : color }}>
          {pinWords[finding.state]}
        </span>
        <span className="mt-1.5 block text-sm font-medium leading-snug text-ink">{finding.label}</span>
        {finding.observation ? (
          <span className="mt-1 block text-[13px] leading-relaxed text-muted">{finding.observation}</span>
        ) : null}
        {finding.box_by ? (
          <span className="mt-2 block font-mono text-[10px] text-muted">
            Box: {boxSourceWords[finding.box_by]}, reason: Claude
          </span>
        ) : null}
        <span className="mt-2 block text-xs text-accent">Open the evidence</span>
      </span>
    </motion.button>
  );
}
