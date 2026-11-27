"use client";

import { animate, AnimatePresence, motion, useMotionValue, useReducedMotion, useTransform } from "motion/react";
import { useEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import type { PinBox } from "@/components/Pin";
import { pinColors } from "@/lib/labels";
import type { Finding } from "@/lib/types";

const storageKey = "vetted.crawler";
const listeners = new Set<() => void>();

interface CrawlerPin {
  finding: Finding;
  box: PinBox;
}

interface CrawlerProps {
  pins: CrawlerPin[];
  plateRef: RefObject<HTMLDivElement | null>;
  frameRef: RefObject<HTMLDivElement | null>;
}

export default function Crawler({ pins, plateRef, frameRef }: CrawlerProps) {
  const x = useMotionValue(50);
  const y = useMotionValue(0);
  const heading = useMotionValue(90);
  const left = useTransform(x, (value) => `${value}%`);
  const top = useTransform(y, (value) => `${value}%`);
  const silk = useTransform(y, (value) => `${Math.max(0, value)}%`);
  const rotate = useTransform(heading, (value) => `rotate(${value}deg)`);
  const [visited, setVisited] = useState<readonly string[]>([]);
  const [walking, setWalking] = useState(false);
  const busy = useRef(false);
  const next = pins.find((pin) => !visited.includes(pin.finding.id));

  useEffect(() => {
    const plate = plateRef.current;
    if (!next || busy.current || !plate) return;
    busy.current = true;
    const targetX = Math.min(98, next.box.left + Math.min(next.box.width, 4) / 2);
    const targetY = next.box.top;
    const width = plate.offsetWidth;
    const height = plate.offsetHeight;
    const dx = ((targetX - x.get()) / 100) * width;
    const dy = ((targetY - y.get()) / 100) * height;
    const distance = Math.hypot(dx, dy);
    const duration = Math.min(2.6, Math.max(0.7, distance / 520));
    heading.set((Math.atan2(dy, dx) * 180) / Math.PI);

    const follow = (value: number) => {
      const frame = frameRef.current;
      if (!frame) return;
      const spiderTop = plate.offsetTop + (value / 100) * plate.offsetHeight;
      const margin = 96;
      if (spiderTop < frame.scrollTop + margin || spiderTop > frame.scrollTop + frame.clientHeight - margin) {
        frame.scrollTop = Math.max(0, spiderTop - frame.clientHeight / 2);
      }
    };

    const ease = [0.45, 0, 0.3, 1] as const;
    const moveX = animate(x, targetX, { duration, ease, onPlay: () => setWalking(true) });
    const moveY = animate(y, targetY, {
      duration,
      ease,
      onUpdate: follow,
      onComplete: () => {
        busy.current = false;
        setWalking(false);
        setVisited((current) => [...current, next.finding.id]);
      },
    });
    return () => {
      moveX.stop();
      moveY.stop();
      busy.current = false;
    };
  }, [next, x, y, heading, plateRef, frameRef]);

  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[25]">
      <motion.span className="absolute top-0 w-px bg-ink/30" style={{ left, height: silk }} />
      <AnimatePresence>
        {pins
          .filter((pin) => visited.includes(pin.finding.id))
          .map((pin) => (
            <motion.span
              key={pin.finding.id}
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
              className="absolute mt-1 max-w-48 truncate rounded-[3px] border bg-card px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-[0.06em] shadow-soft transition-colors duration-500"
              style={{
                left: `${pin.box.left}%`,
                top: `${pin.box.top + pin.box.height}%`,
                color: tagColor(pin.finding),
                borderColor: tagColor(pin.finding),
              }}
            >
              {pin.finding.label}
            </motion.span>
          ))}
      </AnimatePresence>
      <motion.span className="absolute -ml-[14px] -mt-[14px] block size-7" style={{ left, top }}>
        <motion.span className="block size-7" style={{ transform: rotate }}>
          <Spider walking={walking} />
        </motion.span>
      </motion.span>
    </div>
  );
}

export function CrawlerToggle() {
  const stored = useSyncExternalStore(subscribe, readEnabled, enabledOnServer);
  const reduceMotion = useReducedMotion() ?? false;
  const on = stored && !reduceMotion;

  return (
    <button
      type="button"
      onClick={() => writeEnabled(!stored)}
      disabled={reduceMotion}
      aria-pressed={on}
      title={reduceMotion ? "The crawler is off while reduced motion is on" : undefined}
      className="cursor-pointer whitespace-nowrap rounded-full px-3 py-1.5 text-[13px] font-medium text-muted transition-colors duration-200 hover:bg-ink/[0.05] hover:text-ink disabled:cursor-default disabled:opacity-50"
    >
      Crawler {on ? "on" : "off"}
    </button>
  );
}

export function useCrawlerEnabled(): boolean {
  const stored = useSyncExternalStore(subscribe, readEnabled, enabledOnServer);
  const reduceMotion = useReducedMotion() ?? false;
  return stored && !reduceMotion;
}

function Spider({ walking }: { walking: boolean }) {
  const gait = walking ? "animate-gait" : "";
  const counterGait = walking ? "animate-gait-counter" : "";
  return (
    <svg viewBox="0 0 28 28" className="size-7 overflow-visible text-ink">
      <g fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round">
        <g className={gait} style={{ transformOrigin: "13px 14px" }}>
          <path d="M10 12.2L7.5 7.5L4.5 6.5" />
          <path d="M14 12.6L13.5 7L11.5 4" />
          <path d="M12 15.8L9.5 20.5L6.5 21.5" />
          <path d="M16 15.4L16 21L18 24" />
        </g>
        <g className={counterGait} style={{ transformOrigin: "13px 14px" }}>
          <path d="M12 12.4L10.5 7L8 4.5" />
          <path d="M16 12.6L17.5 8L20.5 6.5" />
          <path d="M10 15.8L7.5 20.5L4.5 21.5" />
          <path d="M14 15.4L13.5 21L11.5 24" />
        </g>
        <ellipse cx="12.5" cy="14" rx="5.2" ry="3.4" className="fill-card" />
        <circle cx="19.6" cy="14" r="2.3" className="fill-card" />
        <path d="M21.6 13L23.4 12.2M21.6 15L23.4 15.8" />
      </g>
    </svg>
  );
}

function tagColor(finding: Finding): string {
  return finding.state === "looking" ? "var(--muted)" : pinColors[finding.state];
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function readEnabled(): boolean {
  try {
    return window.localStorage.getItem(storageKey) !== "off";
  } catch {
    return true;
  }
}

function writeEnabled(enabled: boolean) {
  try {
    window.localStorage.setItem(storageKey, enabled ? "on" : "off");
  } catch {}
  listeners.forEach((listener) => listener());
}

function enabledOnServer(): boolean {
  return false;
}
