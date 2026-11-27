"use client";

import { AnimatePresence, motion, useMotionValue, useReducedMotion } from "motion/react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type TouchEvent,
} from "react";
import EvidenceImage from "@/components/EvidenceImage";
import EvidenceText from "@/components/EvidenceText";
import EvidenceViewer from "@/components/EvidenceViewer";
import type { EvidenceItem } from "@/lib/evidence";
import { twoDigits } from "@/lib/labels";
import type { Highlight } from "@/lib/types";

const revealMs = 1200;
const fillMs = 9000;

type PlayMode = "auto" | "playing" | "paused";

export default function Walkthrough({ items, highlights }: { items: EvidenceItem[]; highlights: Highlight[] }) {
  const reduceMotion = useReducedMotion() ?? false;
  const [index, setIndex] = useState(0);
  const [direction, setDirection] = useState(1);
  const [mode, setMode] = useState<PlayMode>("auto");
  const [hovered, setHovered] = useState(false);
  const [keyboardFocus, setKeyboardFocus] = useState(false);
  const [viewerIndex, setViewerIndex] = useState<number | null>(null);
  const hidden = useDocumentHidden();
  const progress = useMotionValue(0);
  const elapsed = useRef(0);
  const touchStart = useRef<number | null>(null);
  const count = items.length;
  const position = Math.min(index, Math.max(0, count - 1));
  const playing = mode === "playing" || (mode === "auto" && !reduceMotion);
  const running = playing && !hovered && !keyboardFocus && !hidden && viewerIndex === null && count > 1;

  const go = useCallback(
    (step: number) => {
      if (count < 2) return;
      elapsed.current = 0;
      progress.set(0);
      setDirection(step >= 0 ? 1 : -1);
      setIndex((current) => (current + step + count) % count);
    },
    [count, progress],
  );

  const jump = useCallback(
    (target: number) => {
      elapsed.current = 0;
      progress.set(0);
      setDirection(target >= position ? 1 : -1);
      setIndex(target);
    },
    [position, progress],
  );

  useEffect(() => {
    if (!running) return;
    let frame = 0;
    let last = performance.now();
    const tick = (now: number) => {
      elapsed.current += now - last;
      last = now;
      const filled = Math.min(1, Math.max(0, (elapsed.current - revealMs) / fillMs));
      progress.set(filled);
      if (filled >= 1) go(1);
      else frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [running, position, go, progress]);

  if (count === 0) return null;
  const current = items[position];

  function handleKey(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      go(1);
    }
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      go(-1);
    }
  }

  function handleTouchEnd(event: TouchEvent<HTMLElement>) {
    const start = touchStart.current;
    touchStart.current = null;
    if (start === null) return;
    const distance = event.changedTouches[0].clientX - start;
    if (Math.abs(distance) > 50) go(distance < 0 ? 1 : -1);
  }

  return (
    <>
      <section
        aria-roledescription="carousel"
        aria-label="Walkthrough of the evidence"
        tabIndex={0}
        onKeyDown={handleKey}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onFocus={(event) => setKeyboardFocus(event.target.matches(":focus-visible"))}
        onBlur={() => setKeyboardFocus(false)}
        onTouchStart={(event) => {
          touchStart.current = event.touches[0].clientX;
        }}
        onTouchEnd={handleTouchEnd}
        className="rounded-sm focus-visible:outline-offset-8"
      >
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <p
            className="font-mono text-sm tabular-nums"
            aria-live={running ? "off" : "polite"}
            data-testid="walkthrough-counter"
          >
            {twoDigits(position + 1)} / {twoDigits(count)}
          </p>
          <div className="flex items-center gap-1">
            <ControlButton onClick={() => go(-1)} disabled={count < 2}>
              Previous
            </ControlButton>
            <ControlButton
              onClick={() => setMode(playing ? "paused" : "playing")}
              pressed={playing}
              disabled={count < 2}
            >
              {playing ? "Pause" : "Play"}
            </ControlButton>
            <ControlButton onClick={() => go(1)} disabled={count < 2}>
              Next
            </ControlButton>
          </div>
        </div>
        <div aria-hidden="true" className="relative mt-3 h-px overflow-hidden bg-line/15">
          <motion.div className="absolute inset-0 origin-left bg-ink" style={{ scaleX: progress }} />
        </div>
        <div className="relative mt-8 overflow-hidden">
          <AnimatePresence mode="wait" initial={false} custom={direction}>
            <motion.div
              key={current.key}
              custom={direction}
              role="group"
              aria-roledescription="slide"
              aria-label={`${position + 1} of ${count}`}
              data-testid="walkthrough-card"
              initial={reduceMotion ? false : { opacity: 0, x: 56 * direction }}
              animate={{ opacity: 1, x: 0 }}
              exit={reduceMotion ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, x: -56 * direction }}
              transition={{ duration: reduceMotion ? 0 : 0.45, ease: [0.22, 1, 0.36, 1] }}
              className="grid gap-8 lg:min-h-[480px] lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:gap-14"
            >
              <EvidenceImage key={current.key} item={current} size="card" onOpen={() => setViewerIndex(position)} />
              <EvidenceText item={current} highlights={highlights} reveal={!reduceMotion} />
            </motion.div>
          </AnimatePresence>
        </div>
        {count > 1 ? (
          <ol className="mt-8 flex flex-wrap gap-x-1 gap-y-1 border-t border-line/10 pt-3" aria-label="Jump to a card">
            {items.map((item, itemIndex) => (
              <li key={item.key}>
                <button
                  type="button"
                  onClick={() => jump(itemIndex)}
                  aria-current={itemIndex === position ? "step" : undefined}
                  aria-label={`Card ${itemIndex + 1}: ${item.title}`}
                  className={`h-8 min-w-9 cursor-pointer rounded-md px-2 font-mono text-xs tabular-nums transition-colors duration-200 ${
                    itemIndex === position
                      ? "bg-ink text-bg"
                      : item.direction === -1
                        ? "text-rust hover:bg-ink/[0.05]"
                        : "text-muted hover:bg-ink/[0.05]"
                  }`}
                >
                  {twoDigits(itemIndex + 1)}
                </button>
              </li>
            ))}
          </ol>
        ) : null}
      </section>
      <EvidenceViewer
        items={items}
        index={viewerIndex}
        highlights={highlights}
        onIndexChange={(next) => {
          setViewerIndex(next);
          jump(next);
        }}
        onClose={() => setViewerIndex(null)}
      />
    </>
  );
}

function ControlButton({
  onClick,
  disabled = false,
  pressed,
  children,
}: {
  onClick: () => void;
  disabled?: boolean;
  pressed?: boolean;
  children: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      className="h-9 min-w-16 cursor-pointer rounded-md border border-line/15 px-3 text-sm font-medium transition-colors duration-200 hover:border-ink disabled:cursor-default disabled:opacity-40"
    >
      {children}
    </button>
  );
}

function useDocumentHidden(): boolean {
  return useSyncExternalStore(subscribeToVisibility, isDocumentHidden, isNeverHidden);
}

function subscribeToVisibility(listener: () => void) {
  document.addEventListener("visibilitychange", listener);
  return () => document.removeEventListener("visibilitychange", listener);
}

function isDocumentHidden(): boolean {
  return document.hidden;
}

function isNeverHidden(): boolean {
  return false;
}
