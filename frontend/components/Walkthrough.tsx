"use client";

import { AnimatePresence, motion, useMotionValue, useReducedMotion, type MotionValue } from "motion/react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type ReactNode,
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
        <div className="grid grid-cols-[1fr_auto] items-center gap-x-6 gap-y-3 sm:grid-cols-[auto_minmax(0,1fr)_auto]">
          <p
            className="col-start-1 row-start-1 font-mono text-sm tabular-nums"
            aria-live={running ? "off" : "polite"}
            data-testid="walkthrough-counter"
          >
            <span className="font-medium text-ink">{twoDigits(position + 1)}</span>
            <span className="text-muted/70"> / {twoDigits(count)}</span>
          </p>
          {count > 1 ? (
            <>
              <div className="col-start-2 row-start-1 flex items-center gap-2 sm:col-start-3">
                <button
                  type="button"
                  onClick={() => setMode(playing ? "paused" : "playing")}
                  aria-pressed={playing}
                  className="grid size-9 cursor-pointer place-items-center rounded-full text-muted transition-colors duration-200 hover:bg-ink/[0.05] hover:text-ink"
                >
                  <motion.span
                    key={playing ? "pause" : "play"}
                    initial={reduceMotion ? false : { opacity: 0, scale: 0.6 }}
                    animate={{ opacity: 1, scale: 1 }}
                    transition={{ duration: 0.2, ease: "easeOut" }}
                    className="grid place-items-center"
                  >
                    {playing ? <PauseIcon /> : <PlayIcon />}
                  </motion.span>
                  <span className="sr-only">{playing ? "Pause" : "Play"}</span>
                </button>
                <div className="flex items-center rounded-full border border-line/10 bg-card p-0.5 shadow-soft">
                  <StepButton label="Previous" onClick={() => go(-1)}>
                    <path d="M9.75 3.75 5.5 8l4.25 4.25" />
                  </StepButton>
                  <span aria-hidden="true" className="h-4 w-px bg-line/10" />
                  <StepButton label="Next" onClick={() => go(1)}>
                    <path d="M6.25 3.75 10.5 8l-4.25 4.25" />
                  </StepButton>
                </div>
              </div>
              <ol
                aria-label="Jump to a card"
                className="col-span-2 row-start-2 flex items-center gap-1 sm:col-span-1 sm:col-start-2 sm:row-start-1"
              >
                {items.map((item, itemIndex) => (
                  <Segment
                    key={item.key}
                    item={item}
                    index={itemIndex}
                    count={count}
                    position={position}
                    progress={progress}
                    onJump={() => jump(itemIndex)}
                  />
                ))}
              </ol>
            </>
          ) : null}
        </div>
        <div className="relative mt-10 overflow-hidden">
          <AnimatePresence mode="wait" initial={false} custom={direction}>
            <motion.div
              key={current.key}
              custom={direction}
              role="group"
              aria-roledescription="slide"
              aria-label={`${position + 1} of ${count}`}
              data-testid="walkthrough-card"
              initial={reduceMotion ? false : { opacity: 0, x: 32 * direction }}
              animate={{ opacity: 1, x: 0 }}
              exit={reduceMotion ? { opacity: 0, transition: { duration: 0 } } : { opacity: 0, x: -32 * direction }}
              transition={{ duration: reduceMotion ? 0 : 0.4, ease: [0.22, 1, 0.36, 1] }}
              className="grid gap-8 lg:min-h-[480px] lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:gap-14"
            >
              <EvidenceImage key={current.key} item={current} size="card" onOpen={() => setViewerIndex(position)} />
              <EvidenceText item={current} highlights={highlights} reveal={!reduceMotion} />
            </motion.div>
          </AnimatePresence>
        </div>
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

function Segment({
  item,
  index,
  count,
  position,
  progress,
  onJump,
}: {
  item: EvidenceItem;
  index: number;
  count: number;
  position: number;
  progress: MotionValue<number>;
  onJump: () => void;
}) {
  const [peek, setPeek] = useState(false);
  const against = item.direction === -1;
  const current = index === position;
  const fill = against ? "bg-rust" : "bg-ink";
  const track = against
    ? current
      ? "bg-rust/40"
      : "bg-rust/25 group-hover:bg-rust/45"
    : current
      ? "bg-ink/30"
      : "bg-ink/[0.12] group-hover:bg-ink/30";

  return (
    <li className="relative min-w-0 flex-1">
      <button
        type="button"
        onClick={onJump}
        onMouseEnter={() => setPeek(true)}
        onMouseLeave={() => setPeek(false)}
        onFocus={(event) => setPeek(event.currentTarget.matches(":focus-visible"))}
        onBlur={() => setPeek(false)}
        aria-current={current ? "step" : undefined}
        aria-label={`Card ${index + 1}: ${item.title}`}
        className="group flex h-7 w-full cursor-pointer items-center rounded-full focus-visible:outline-offset-1"
      >
        <span
          className={`relative h-1 w-full overflow-hidden rounded-full transition-colors duration-300 ${track}`}
        >
          {index < position ? <span className={`absolute inset-0 ${fill}`} /> : null}
          {current ? (
            <motion.span className={`absolute inset-0 origin-left ${fill}`} style={{ scaleX: progress }} />
          ) : null}
        </span>
      </button>
      {peek ? (
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute bottom-full z-20 mb-1.5 w-max max-w-[min(18rem,80vw)] animate-rise rounded-lg bg-ink px-3 py-2 shadow-float ${
            index < count / 2 ? "left-0" : "right-0"
          }`}
        >
          <span className="flex items-center gap-1.5 font-mono text-[11px] tabular-nums text-bg/60">
            <span className={`size-1.5 rounded-full ${against ? "bg-rust" : "bg-bg/70"}`} />
            {twoDigits(index + 1)}
          </span>
          <span className="mt-1 line-clamp-2 block text-[13px] leading-snug text-bg">{item.title}</span>
        </span>
      ) : null}
    </li>
  );
}

function StepButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="grid size-8 cursor-pointer place-items-center rounded-full text-ink transition-[background-color,transform] duration-200 hover:bg-ink/[0.06] active:scale-90"
    >
      <svg
        viewBox="0 0 16 16"
        aria-hidden="true"
        className="size-4"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {children}
      </svg>
      <span className="sr-only">{label}</span>
    </button>
  );
}

function PauseIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="size-4" fill="currentColor">
      <rect x="4" y="3" width="2.75" height="10" rx="1" />
      <rect x="9.25" y="3" width="2.75" height="10" rx="1" />
    </svg>
  );
}

function PlayIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="size-4" fill="currentColor">
      <path d="M5.25 3.4v9.2a.9.9 0 0 0 1.37.77l7.1-4.6a.9.9 0 0 0 0-1.54l-7.1-4.6a.9.9 0 0 0-1.37.77z" />
    </svg>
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
