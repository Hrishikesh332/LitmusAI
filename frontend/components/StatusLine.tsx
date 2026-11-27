"use client";

import { AnimatePresence, motion } from "motion/react";

export default function StatusLine({ text, active = true }: { text: string; active?: boolean }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 text-sm text-muted">
      {active ? <ScanBar className="w-8" /> : null}
      <span className="grid min-w-0 flex-1">
        <AnimatePresence initial={false}>
          <motion.span
            key={text}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
            className="truncate [grid-area:1/1]"
          >
            {text}
          </motion.span>
        </AnimatePresence>
      </span>
    </div>
  );
}

export function ScanBar({ className = "" }: { className?: string }) {
  return (
    <span aria-hidden="true" className={`relative block h-px shrink-0 overflow-hidden bg-line/15 ${className}`}>
      <span className="absolute inset-y-0 left-0 w-2/5 animate-scan bg-accent" />
    </span>
  );
}
