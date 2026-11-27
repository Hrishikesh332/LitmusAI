"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import EvidenceImage from "@/components/EvidenceImage";
import EvidenceText from "@/components/EvidenceText";
import type { EvidenceItem } from "@/lib/evidence";
import { twoDigits } from "@/lib/labels";
import type { Highlight } from "@/lib/types";

interface EvidenceViewerProps {
  items: EvidenceItem[];
  index: number | null;
  highlights: Highlight[];
  onIndexChange: (index: number) => void;
  onClose: () => void;
}

export default function EvidenceViewer({ items, index, highlights, onIndexChange, onClose }: EvidenceViewerProps) {
  const open = index !== null && items.length > 0;
  const current = open ? items[Math.min(index, items.length - 1)] : null;
  const position = open ? Math.min(index, items.length - 1) : 0;

  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowRight" && items.length > 1) onIndexChange((position + 1) % items.length);
      if (event.key === "ArrowLeft" && items.length > 1) onIndexChange((position - 1 + items.length) % items.length);
    };
    const root = document.documentElement;
    const previousOverflow = root.style.overflow;
    root.style.overflow = "hidden";
    window.addEventListener("keydown", handleKey);
    return () => {
      root.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKey);
    };
  }, [open, items.length, position, onIndexChange, onClose]);

  return (
    <AnimatePresence>
      {current ? (
        <motion.div
          key="viewer"
          role="dialog"
          aria-modal="true"
          aria-labelledby="viewer-title"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.25, ease: "easeOut" }}
          className="fixed inset-0 z-50 flex flex-col bg-bg"
        >
          <div className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-line/10 px-4 sm:px-8">
            <p className="flex items-baseline gap-4">
              <span className="label text-muted">Evidence</span>
              <span className="font-mono text-sm tabular-nums">
                {twoDigits(position + 1)} / {twoDigits(items.length)}
              </span>
            </p>
            <div className="flex items-center gap-1">
              {items.length > 1 ? (
                <>
                  <BarButton onClick={() => onIndexChange((position - 1 + items.length) % items.length)}>
                    Previous
                  </BarButton>
                  <BarButton onClick={() => onIndexChange((position + 1) % items.length)}>Next</BarButton>
                  <span aria-hidden="true" className="mx-2 h-4 w-px bg-line/15" />
                </>
              ) : null}
              <BarButton onClick={onClose} autoFocus>
                Close
              </BarButton>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
            <div
              key={current.key}
              className="mx-auto grid max-w-[1400px] gap-8 px-4 py-6 sm:px-8 sm:py-10 lg:grid-cols-[minmax(0,1fr)_400px] lg:gap-12"
            >
              <EvidenceImage item={current} size="large" />
              <EvidenceText item={current} highlights={highlights} titleId="viewer-title" />
            </div>
          </div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

function BarButton({
  onClick,
  children,
  autoFocus = false,
}: {
  onClick: () => void;
  children: string;
  autoFocus?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      autoFocus={autoFocus}
      className="h-9 cursor-pointer rounded-md px-3 text-sm font-medium transition-colors duration-200 hover:bg-ink/[0.05]"
    >
      {children}
    </button>
  );
}
