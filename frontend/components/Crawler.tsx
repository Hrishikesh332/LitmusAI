"use client";

import {
  animate,
  AnimatePresence,
  motion,
  useMotionValue,
  useReducedMotion,
  useTransform,
  type MotionValue,
} from "motion/react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import { createPortal } from "react-dom";
import type { PinBox } from "@/components/Pin";
import { boxSourceWords, flagColors, flagWords, labelFlags, pinColors, pinWords } from "@/lib/labels";
import type { Finding, Flag, Verdict } from "@/lib/types";

const storageKey = "vetted.crawler";
const tourKey = "vetted.tour.";
const listeners = new Set<() => void>();

interface CrawlerPin {
  finding: Finding;
  box: PinBox;
}

interface CrawlerProps {
  pins: CrawlerPin[];
  plateRef: RefObject<HTMLDivElement | null>;
  frameRef: RefObject<HTMLDivElement | null>;
  focusId: string | null;
}

interface Vec {
  x: number;
  y: number;
}

interface Rect {
  id: string;
  left: number;
  top: number;
  right: number;
  bottom: number;
}

interface Leg {
  side: 1 | -1;
  order: number;
  hip: number;
  rest: number;
  reach: number;
  bend: number;
  foot: Vec;
  from: Vec;
  to: Vec;
  t: number;
  span: number;
  pin: string | null;
}

interface Body {
  p: Vec;
  v: Vec;
  heading: number;
  mode: "drop" | "walk" | "tag" | "rest";
  timer: number;
  goal: Vec | null;
  goalId: string | null;
  cap: number;
}

const legShape = [
  { hip: 0.5, rest: 0.62, reach: 37 },
  { hip: 1.15, rest: 1.2, reach: 32 },
  { hip: 1.95, rest: 2.02, reach: 30 },
  { hip: 2.6, rest: 2.6, reach: 36 },
];

const legIndexes = Array.from({ length: legShape.length * 2 }, (_, index) => index);
const trailFade = [0.3, 0.15, 0.06];

export default function Crawler({ pins, plateRef, frameRef, focusId }: CrawlerProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const live = useRef({ pins, focusId });
  const [tagged, setTagged] = useState<readonly string[]>([]);
  const [scanning, setScanning] = useState<string | null>(null);
  const tagsRef = useRef<HTMLDivElement>(null);
  const scanPin = scanning ? pins.find((pin) => pin.finding.id === scanning) : undefined;
  const tagPins = tagged.flatMap((id) => pins.filter((pin) => pin.finding.id === id));

  useEffect(() => {
    live.current = { pins, focusId };
  });

  useLayoutEffect(() => {
    const holder = tagsRef.current;
    if (!holder) return;
    const placed: { left: number; top: number; right: number; bottom: number }[] = [];
    for (const tag of Array.from(holder.querySelectorAll<HTMLElement>("[data-tag]"))) {
      const left = tag.offsetLeft;
      const right = left + tag.offsetWidth;
      const height = tag.offsetHeight;
      const step = (height + 3) * (tag.dataset.tag === "up" ? -1 : 1);
      let top = tag.offsetTop;
      const hits = () =>
        placed.some((box) => left < box.right && right > box.left && top < box.bottom && top + height > box.top);
      for (let lane = 0; lane < 6 && hits(); lane += 1) top += step;
      tag.style.translate = `0 ${top - tag.offsetTop}px`;
      placed.push({ left, right, top, bottom: top + height });
    }
  });

  useEffect(() => {
    const svg = svgRef.current;
    const plate = plateRef.current;
    const frame = frameRef.current;
    const spider = svg?.querySelector<SVGGElement>("[data-spider]");
    const bodyEl = svg?.querySelector<SVGGElement>("[data-body]");
    const anchorEl = svg?.querySelector<SVGPathElement>("[data-anchors]");
    if (!svg || !plate || !frame || !spider || !bodyEl || !anchorEl) return;
    const trailEls = Array.from(svg.querySelectorAll<SVGPathElement>("[data-trail]"));
    const legEls = Array.from(svg.querySelectorAll<SVGPathElement>("[data-leg]"));
    const haloEls = Array.from(svg.querySelectorAll<SVGPathElement>("[data-halo]"));
    const kneeEls = Array.from(svg.querySelectorAll<SVGCircleElement>("[data-knee]"));
    const footEls = Array.from(svg.querySelectorAll<SVGCircleElement>("[data-foot]"));

    let width = plate.offsetWidth;
    let height = plate.offsetHeight;
    let size = sizeFor(width);
    const view = () => ({ top: frame.scrollTop - plate.offsetTop, height: frame.clientHeight });
    const opening = view();
    const firstBox = live.current.pins[0]?.box;
    const dropX = firstBox
      ? Math.min(0.85, Math.max(0.15, (firstBox.left + firstBox.width / 2) / 100)) * width
      : width * 0.5;
    const dropFrom = opening.top - 70 * size;
    const landY = opening.top + Math.min(opening.height * 0.3, 96 * size);
    const trail: Vec[] = [{ x: dropX, y: Math.max(0, opening.top) }];
    const done = new Set<string>();
    const legs: Leg[] = ([-1, 1] as const).flatMap((side) =>
      legShape.map((shape, order) => ({
        side,
        order,
        ...shape,
        bend: side * (shape.rest < Math.PI / 2 ? 1 : -1),
        foot: { x: dropX, y: dropFrom },
        from: { x: dropX, y: dropFrom },
        to: { x: dropX, y: dropFrom },
        t: 1,
        span: 0.15,
        pin: null,
      })),
    );
    const body: Body = {
      p: { x: dropX, y: dropFrom },
      v: { x: 0, y: 0 },
      heading: Math.PI / 2,
      mode: "drop",
      timer: 0,
      goal: null,
      goalId: null,
      cap: 0,
    };
    let anchors: { rect: Rect; grow: number; fade: number } | null = null;
    let exploreDir = 1;
    let settled = false;
    let lastFocus = live.current.focusId;
    let pendingFocus: string | null = null;
    let quietUntil = 0;
    let camera: number | null = null;
    let shown = false;
    let last = performance.now();
    let clock = 0;
    let raf = 0;

    const local = (x: number, y: number): Vec => {
      const cos = Math.cos(body.heading);
      const sin = Math.sin(body.heading);
      return { x: body.p.x + x * cos - y * sin, y: body.p.y + x * sin + y * cos };
    };
    const hipOf = (leg: Leg) => local(Math.cos(leg.hip) * 3.4 * size, leg.side * Math.sin(leg.hip) * 3.4 * size);
    const restOf = (leg: Leg, tuck = 1) =>
      local(Math.cos(leg.rest) * leg.reach * size * tuck, leg.side * Math.sin(leg.rest) * leg.reach * size * tuck);
    const lengthsOf = (leg: Leg) => [leg.reach * size * 0.6, leg.reach * size * 0.66] as const;
    const rects = (): Rect[] =>
      live.current.pins.map(({ finding, box }) => ({
        id: finding.id,
        left: (box.left / 100) * width,
        top: (box.top / 100) * height,
        right: ((box.left + box.width) / 100) * width,
        bottom: ((box.top + box.height) / 100) * height,
      }));
    const colorOf = (id: string) => {
      const pin = live.current.pins.find((item) => item.finding.id === id);
      return pin ? pinColors[pin.finding.state] : "var(--ink)";
    };
    const perch = (rect: Rect): Vec => ({
      x: rect.left + Math.min((rect.right - rect.left) / 2, 64 * size),
      y: rect.top - 2 * size,
    });

    const go = (goal: Vec, id: string | null, cap?: number) => {
      const distance = Math.hypot(goal.x - body.p.x, goal.y - body.p.y);
      body.goal = goal;
      body.goalId = id;
      body.mode = "walk";
      body.cap = cap ?? Math.min(480, Math.max(150, distance * 0.8)) * size;
    };

    const pick = () => {
      const all = rects();
      if (pendingFocus) {
        const wanted = all.find((rect) => rect.id === pendingFocus);
        pendingFocus = null;
        if (wanted) return go(perch(wanted), wanted.id);
      }
      const open = all.filter((rect) => !done.has(rect.id)).sort((a, b) => a.top - b.top || a.left - b.left);
      if (open.length > 0) return go(perch(open[0]), open[0].id);
      const seen = view();
      const margin = 48 * size;
      if (all.length > 0 && !settled) {
        settled = true;
        return go({ x: clamp(body.p.x, margin, width - margin), y: margin * 1.4 }, null);
      }
      if (all.length === 0) {
        let y = body.p.y + exploreDir * seen.height * 0.42;
        if (y > height - margin) {
          y = height - margin;
          exploreDir = -1;
        } else if (y < margin) {
          y = margin;
          exploreDir = 1;
        }
        return go({ x: width * (0.15 + Math.random() * 0.7), y }, null);
      }
      const x = clamp(body.p.x + (Math.random() - 0.5) * 240 * size, margin, width - margin);
      const top = Math.max(margin, seen.top + margin);
      const bottom = Math.min(height - margin, seen.top + seen.height - margin);
      const y = clamp(body.p.y + (Math.random() - 0.5) * 180 * size, top, Math.max(top, bottom));
      go({ x, y }, null, 70 * size);
    };

    const arrive = () => {
      const id = body.goalId;
      const rect = id ? rects().find((item) => item.id === id) : undefined;
      body.goal = null;
      body.goalId = null;
      if (id && rect) {
        const finding = live.current.pins.find((item) => item.finding.id === id)?.finding;
        const words = finding ? finding.label.length + finding.observation.length : 0;
        body.mode = "tag";
        body.timer = clamp(1.4 + words * 0.02, 1.8, 4.6);
        anchors = { rect, grow: 0, fade: 1 };
        setScanning(id);
        return;
      }
      body.mode = "rest";
      body.timer = live.current.pins.length === 0 ? 0.3 + Math.random() * 0.8 : 1.4 + Math.random() * 2.6;
    };

    const finishTag = () => {
      const id = anchors?.rect.id;
      if (id && !done.has(id)) {
        done.add(id);
        settled = false;
        trail.push(local(-15 * size, 0));
        setTagged((current) => (current.includes(id) ? current : [...current, id]));
      }
      setScanning(null);
      body.mode = "rest";
      body.timer = 0.25;
    };

    const snap = (point: Vec, hip: Vec, reachLimit: number, radius: number, pool: Rect[]) => {
      let best: { point: Vec; id: string; distance: number } | null = null;
      for (const rect of pool) {
        const inside = point.x > rect.left && point.x < rect.right && point.y > rect.top && point.y < rect.bottom;
        let candidate: Vec;
        if (inside) {
          const edges = [
            { gap: point.x - rect.left, at: { x: rect.left, y: point.y } },
            { gap: rect.right - point.x, at: { x: rect.right, y: point.y } },
            { gap: point.y - rect.top, at: { x: point.x, y: rect.top } },
            { gap: rect.bottom - point.y, at: { x: point.x, y: rect.bottom } },
          ];
          candidate = edges.reduce((a, b) => (b.gap < a.gap ? b : a)).at;
        } else {
          candidate = { x: clamp(point.x, rect.left, rect.right), y: clamp(point.y, rect.top, rect.bottom) };
        }
        const distance = Math.hypot(candidate.x - point.x, candidate.y - point.y);
        const fromHip = Math.hypot(candidate.x - hip.x, candidate.y - hip.y);
        if (distance < radius && fromHip < reachLimit && (!best || distance < best.distance)) {
          best = { point: candidate, id: rect.id, distance };
        }
      }
      return best;
    };

    const moveLegs = (dt: number) => {
      for (const leg of legs) {
        if (leg.t >= 1) continue;
        leg.t = Math.min(1, leg.t + dt / leg.span);
        const eased = leg.t < 0.5 ? 2 * leg.t * leg.t : 1 - Math.pow(-2 * leg.t + 2, 2) / 2;
        leg.foot = { x: leg.from.x + (leg.to.x - leg.from.x) * eased, y: leg.from.y + (leg.to.y - leg.from.y) * eased };
      }
      if (body.mode === "drop") {
        for (const leg of legs) leg.foot = restOf(leg, 0.36);
        return;
      }
      const speed = Math.hypot(body.v.x, body.v.y);
      const grabbing = body.mode === "tag" && anchors !== null;
      const pool = grabbing && anchors ? [anchors.rect] : rects();
      const plans = legs.map((leg) => {
        const hip = hipOf(leg);
        const [upper, lower] = lengthsOf(leg);
        const rest = restOf(leg);
        const ideal = { x: rest.x + body.v.x * 0.13, y: rest.y + body.v.y * 0.13 };
        const grip = snap(ideal, hip, (upper + lower) * 0.97, leg.reach * size * (grabbing ? 0.9 : 0.3), pool);
        const target = grip ? grip.point : ideal;
        return {
          leg,
          target,
          pin: grip ? grip.id : null,
          error: Math.hypot(leg.foot.x - target.x, leg.foot.y - target.y),
          stretched: Math.hypot(leg.foot.x - hip.x, leg.foot.y - hip.y) > (upper + lower) * 0.98,
        };
      });
      let stepping = legs.filter((leg) => leg.t < 1).length;
      const busy = (side: number, order: number) =>
        legs.some((leg) => leg.t < 1 && leg.side === side && leg.order === order);
      for (const plan of plans.sort((a, b) => b.error - a.error)) {
        const { leg } = plan;
        if (leg.t < 1) continue;
        const limit = grabbing ? 1.5 * size : leg.reach * size * (speed > 12 ? 0.4 : 0.22);
        if (plan.error < limit && !plan.stretched) continue;
        if (!plan.stretched) {
          const neighbour =
            busy(leg.side, leg.order - 1) || busy(leg.side, leg.order + 1) || busy(-leg.side, leg.order);
          if (neighbour || stepping >= 4) continue;
          if (speed < 12 && !grabbing && stepping >= 1) continue;
        }
        leg.from = { ...leg.foot };
        leg.to = plan.target;
        leg.pin = plan.pin;
        leg.t = 0;
        leg.span = clamp(0.19 - speed / 3200, 0.085, 0.19);
        stepping += 1;
      }
    };

    const moveBody = (dt: number) => {
      const latest = live.current;
      if (latest.focusId !== lastFocus) {
        lastFocus = latest.focusId;
        if (latest.focusId) {
          pendingFocus = latest.focusId;
          quietUntil = performance.now() + 2600;
          camera = null;
        }
      }
      if (body.mode === "drop") {
        body.timer += dt;
        const t = Math.min(1, body.timer / 1.3);
        body.p.y = dropFrom + (landY - dropFrom) * (1 - Math.pow(1 - t, 3));
        if (t >= 1) {
          body.mode = "rest";
          body.timer = 0.45;
        }
        return;
      }
      if (body.mode === "tag") {
        body.timer -= dt;
        if (body.timer <= 0) finishTag();
      } else if (body.mode === "rest") {
        body.timer -= dt;
        const waiting = pendingFocus !== null || rects().some((rect) => !done.has(rect.id));
        if (body.timer <= 0 || waiting) pick();
      } else if (body.goal) {
        const retarget =
          (pendingFocus !== null && pendingFocus !== body.goalId) ||
          (body.goalId === null && rects().some((rect) => !done.has(rect.id)));
        if (retarget) pick();
      }
      if (body.mode === "walk" && body.goal) {
        const dx = body.goal.x - body.p.x;
        const dy = body.goal.y - body.p.y;
        const distance = Math.hypot(dx, dy);
        const pace = Math.hypot(body.v.x, body.v.y);
        if (distance < 3 * size && pace < 25 * size) {
          arrive();
        } else {
          const desired = Math.min(body.cap, distance * 2.6);
          const angle = Math.atan2(dy, dx) + (distance > 50 * size ? Math.sin(clock * 2.1) * 0.22 : 0);
          const ease = 1 - Math.exp(-dt * 6);
          body.v.x += (Math.cos(angle) * desired - body.v.x) * ease;
          body.v.y += (Math.sin(angle) * desired - body.v.y) * ease;
        }
      } else {
        const decay = Math.exp(-dt * 10);
        body.v.x *= decay;
        body.v.y *= decay;
      }
      body.p.x += body.v.x * dt;
      body.p.y += body.v.y * dt;
      const speed = Math.hypot(body.v.x, body.v.y);
      if (speed > 10 * size) {
        const turn = Math.atan2(body.v.y, body.v.x) - body.heading;
        body.heading += Math.atan2(Math.sin(turn), Math.cos(turn)) * Math.min(1, dt * 7);
      }
    };

    const follow = (dt: number) => {
      const now = performance.now();
      const max = frame.scrollHeight - frame.clientHeight;
      if (now < quietUntil || max < 4) return;
      const seen = view();
      const y = body.p.y;
      if (camera === null && (y < seen.top + seen.height * 0.22 || y > seen.top + seen.height * 0.7)) {
        camera = frame.scrollTop;
      }
      if (camera === null) return;
      const want = clamp(plate.offsetTop + y - seen.height * 0.42, 0, max);
      camera += (want - camera) * (1 - Math.exp(-dt * 3.2));
      frame.scrollTop = camera;
      if (Math.abs(want - camera) < 0.75 && body.mode !== "walk") camera = null;
    };

    const draw = () => {
      legs.forEach((leg, index) => {
        const hip = hipOf(leg);
        const [upper, lower] = lengthsOf(leg);
        const lift = leg.t < 1 ? Math.sin(Math.PI * leg.t) : 0;
        const pull = lift * leg.reach * size * 0.12;
        const along = Math.atan2(leg.foot.y - hip.y, leg.foot.x - hip.x);
        const foot = { x: leg.foot.x - Math.cos(along) * pull, y: leg.foot.y - Math.sin(along) * pull };
        const knee = kneeOf(hip, foot, upper, lower, leg.bend);
        const d = `M${fix(hip.x)} ${fix(hip.y)}L${fix(knee.x)} ${fix(knee.y)}L${fix(foot.x)} ${fix(foot.y)}`;
        legEls[index]?.setAttribute("d", d);
        haloEls[index]?.setAttribute("d", d);
        kneeEls[index]?.setAttribute("cx", fix(knee.x));
        kneeEls[index]?.setAttribute("cy", fix(knee.y));
        const footEl = footEls[index];
        if (footEl) {
          footEl.setAttribute("cx", fix(foot.x));
          footEl.setAttribute("cy", fix(foot.y));
          footEl.setAttribute("r", fix((lift > 0 ? 1.1 : leg.pin ? 2.3 : 1.7) * size));
          footEl.style.fill = leg.pin && lift === 0 ? colorOf(leg.pin) : "var(--ink)";
        }
      });
      bodyEl.setAttribute(
        "transform",
        `translate(${fix(body.p.x)} ${fix(body.p.y)}) rotate(${fix((body.heading * 180) / Math.PI)}) scale(${fix(size)})`,
      );
      const spinneret = local(-15 * size, 0);
      trailEls.forEach((strand, age) => {
        const end = age === 0 ? spinneret : trail[trail.length - age];
        const start = trail[trail.length - 1 - age];
        if (!start || !end) {
          strand.setAttribute("d", "");
          return;
        }
        const sag = age === 0 ? 0 : Math.hypot(end.x - start.x, end.y - start.y) * 0.1;
        strand.setAttribute(
          "d",
          `M${fix(start.x)} ${fix(start.y)}Q${fix((start.x + end.x) / 2)} ${fix((start.y + end.y) / 2 + sag)} ${fix(end.x)} ${fix(end.y)}`,
        );
      });
      if (anchors) {
        const { rect, grow } = anchors;
        const corners = [
          { x: rect.left, y: rect.top },
          { x: rect.right, y: rect.top },
          { x: rect.right, y: rect.bottom },
          { x: rect.left, y: rect.bottom },
        ];
        anchorEl.setAttribute(
          "d",
          corners
            .map(
              (corner) =>
                `M${fix(spinneret.x)} ${fix(spinneret.y)}L${fix(spinneret.x + (corner.x - spinneret.x) * grow)} ${fix(spinneret.y + (corner.y - spinneret.y) * grow)}`,
            )
            .join(""),
        );
        anchorEl.style.opacity = String(anchors.fade);
      } else {
        anchorEl.setAttribute("d", "");
      }
      if (!shown) {
        shown = true;
        spider.style.opacity = "1";
      }
    };

    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      clock += dt;
      moveBody(dt);
      moveLegs(dt);
      if (anchors) {
        if (body.mode === "tag") anchors.grow = Math.min(1, anchors.grow + dt / 0.4);
        else anchors.fade -= dt / 0.6;
        if (anchors.fade <= 0) anchors = null;
      }
      follow(dt);
      draw();
      raf = window.requestAnimationFrame(tick);
    };

    const rescale = () => {
      const nextWidth = plate.offsetWidth;
      const nextHeight = plate.offsetHeight;
      if (!nextWidth || !nextHeight || (nextWidth === width && nextHeight === height)) return;
      const sx = nextWidth / width;
      const sy = nextHeight / height;
      const fit = (point: Vec) => {
        point.x *= sx;
        point.y *= sy;
      };
      fit(body.p);
      if (body.goal) fit(body.goal);
      trail.forEach(fit);
      legs.forEach((leg) => [leg.foot, leg.from, leg.to].forEach(fit));
      anchors = null;
      width = nextWidth;
      height = nextHeight;
      size = sizeFor(width);
    };

    const hush = () => {
      quietUntil = performance.now() + 4000;
      camera = null;
    };
    const observer = new ResizeObserver(rescale);
    observer.observe(plate);
    frame.addEventListener("wheel", hush, { passive: true });
    frame.addEventListener("touchstart", hush, { passive: true });
    frame.addEventListener("pointerdown", hush);
    frame.addEventListener("keydown", hush);
    raf = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(raf);
      observer.disconnect();
      frame.removeEventListener("wheel", hush);
      frame.removeEventListener("touchstart", hush);
      frame.removeEventListener("pointerdown", hush);
      frame.removeEventListener("keydown", hush);
    };
  }, [plateRef, frameRef]);

  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 z-[25]">
      <AnimatePresence>{scanPin ? <Scan key={scanPin.finding.id} {...scanPin} /> : null}</AnimatePresence>
      <svg ref={svgRef} className="absolute inset-0 size-full overflow-visible">
        {trailFade.map((opacity) => (
          <path key={opacity} data-trail="" fill="none" stroke="var(--ink)" strokeOpacity={opacity} strokeWidth={0.8} />
        ))}
        <path data-anchors="" fill="none" stroke="var(--ink)" strokeOpacity={0.45} strokeWidth={0.7} />
        <g data-spider="" style={{ opacity: 0 }} strokeLinecap="round" strokeLinejoin="round">
          {legIndexes.map((index) => (
            <path
              key={`halo-${index}`}
              data-halo=""
              fill="none"
              stroke="var(--card)"
              strokeOpacity={0.8}
              strokeWidth={3.2}
            />
          ))}
          {legIndexes.map((index) => (
            <path key={`leg-${index}`} data-leg="" fill="none" stroke="var(--ink)" strokeWidth={1.15} />
          ))}
          {legIndexes.map((index) => (
            <circle
              key={`knee-${index}`}
              data-knee=""
              r={1.3}
              fill="var(--ink)"
              stroke="var(--card)"
              strokeWidth={0.8}
            />
          ))}
          {legIndexes.map((index) => (
            <circle key={`foot-${index}`} data-foot="" r={1.7} stroke="var(--card)" strokeWidth={0.9} />
          ))}
          <g data-body="">
            <ellipse cx={-9} cy={0} rx={7.2} ry={5.2} fill="var(--ink)" stroke="var(--card)" strokeWidth={1.4} />
            <path d="M-13.6 0H-5.4" stroke="var(--card)" strokeOpacity={0.35} strokeWidth={0.9} />
            <circle cx={0} cy={0} r={4} fill="var(--ink)" stroke="var(--card)" strokeWidth={1.4} />
            <path d="M3.4 -1.6L6.3 -2.7M3.4 1.6L6.3 2.7" fill="none" stroke="var(--ink)" strokeWidth={1.1} />
            <circle cx={2.2} cy={-1.1} r={0.65} fill="var(--card)" />
            <circle cx={2.2} cy={1.1} r={0.65} fill="var(--card)" />
          </g>
        </g>
      </svg>
      <div ref={tagsRef} className="absolute inset-0">
        {tagPins.map((pin) => (
          <Tag key={pin.finding.id} {...pin} />
        ))}
      </div>
      <AnimatePresence>{scanPin ? <Inspect key={scanPin.finding.id} {...scanPin} /> : null}</AnimatePresence>
    </div>
  );
}

const cardRoom = "calc(100% - min(18rem, 78%) - 4px)";

function Inspect({ finding, box }: CrawlerPin) {
  const flip = box.left + box.width / 2 > 55;
  const edge = box.top + box.height;
  const above = edge > 86;
  return (
    <motion.div
      initial={{ opacity: 0, y: above ? 6 : -6, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, scale: 0.98, transition: { duration: 0.2 } }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
      className="absolute w-72 max-w-[78%] rounded-md border border-l-[3px] border-line/10 bg-card px-3 py-2.5 shadow-float"
      style={{
        left: flip ? undefined : `min(${box.left}%, ${cardRoom})`,
        right: flip ? `min(${100 - box.left - box.width}%, ${cardRoom})` : undefined,
        top: above ? undefined : `calc(${edge}% + 6px)`,
        bottom: above ? `calc(${100 - box.top}% + 22px)` : undefined,
        borderLeftColor: pinColors[finding.state],
      }}
    >
      <p className="label text-muted">{pinWords[finding.state]}</p>
      <p className="mt-1 font-mono text-[12px] font-medium leading-snug text-ink">
        <Decode text={finding.label} />
      </p>
      {finding.observation ? (
        <p className="mt-1 line-clamp-3 text-[12.5px] leading-snug text-muted">{finding.observation}</p>
      ) : null}
      <p className="mt-2 flex flex-wrap gap-x-3 gap-y-0.5 border-t border-line/10 pt-1.5 font-mono text-[10px] text-muted">
        {finding.box_by ? <span>Box: {boxSourceWords[finding.box_by]}</span> : null}
        <span>Reason: Claude</span>
      </p>
    </motion.div>
  );
}

function Scan({ finding, box }: CrawlerPin) {
  const color = pinColors[finding.state];
  return (
    <motion.span
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.3 }}
      className="absolute overflow-hidden rounded-[3px]"
      style={{ left: `${box.left}%`, top: `${box.top}%`, width: `${box.width}%`, height: `${box.height}%` }}
    >
      <motion.span
        className="absolute inset-y-0 -left-1/3 w-1/3"
        style={{ background: `linear-gradient(90deg, transparent, color-mix(in srgb, ${color} 16%, transparent))` }}
        initial={{ x: "0%" }}
        animate={{ x: "400%" }}
        transition={{ duration: 1, ease: [0.45, 0, 0.3, 1] }}
      />
    </motion.span>
  );
}

function Tag({ finding, box }: CrawlerPin) {
  const color = pinColors[finding.state];
  const flip = box.left + box.width / 2 > 60;
  const inside = box.top + box.height > 94;
  const edge = box.top + box.height;
  return (
    <motion.span
      data-tag={inside ? "up" : "down"}
      initial={{ opacity: 0, y: inside ? 4 : -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
      className="absolute flex items-center gap-1.5 rounded-[4px] border border-l-[3px] border-line/10 bg-card py-[3px] pl-1.5 pr-2 font-mono text-[11px] font-medium leading-4 text-ink shadow-float transition-[border-color] duration-500"
      style={{
        left: flip ? undefined : `${box.left}%`,
        right: flip ? `${100 - box.left - box.width}%` : undefined,
        maxWidth: `min(15rem, calc(${flip ? box.left + box.width : 100 - box.left}% - 4px))`,
        top: inside ? undefined : `calc(${edge}% + 5px)`,
        bottom: inside ? `calc(${100 - edge}% + 5px)` : undefined,
        borderLeftColor: color,
      }}
    >
      <span className="truncate">
        <Decode text={finding.label} />
      </span>
    </motion.span>
  );
}

const glyphs = "/\\[]<>{}=+*#%_";
const decodeSteps = 14;

function Decode({ text }: { text: string }) {
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (step >= decodeSteps) return;
    const timer = window.setTimeout(() => setStep((current) => current + 1), 42);
    return () => window.clearTimeout(timer);
  }, [step]);

  const solved = Math.floor((step / decodeSteps) * text.length);
  return (
    <>
      {Array.from(text, (char, index) =>
        index < solved || char === " " ? char : glyphs[(char.charCodeAt(0) + index * 7 + step * 3) % glyphs.length],
      ).join("")}
    </>
  );
}

function kneeOf(hip: Vec, foot: Vec, upper: number, lower: number, bend: number): Vec {
  const dx = foot.x - hip.x;
  const dy = foot.y - hip.y;
  const distance = Math.max(0.001, Math.min(Math.hypot(dx, dy), upper + lower - 0.001));
  const angle = Math.atan2(dy, dx);
  const open = Math.acos(clamp((upper * upper + distance * distance - lower * lower) / (2 * upper * distance), -1, 1));
  return { x: hip.x + Math.cos(angle + bend * open) * upper, y: hip.y + Math.sin(angle + bend * open) * upper };
}

function sizeFor(width: number): number {
  return clamp(width / 700, 0.68, 1.1);
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function fix(value: number): string {
  return value.toFixed(1);
}

interface NavSpiderProps {
  navRef: RefObject<HTMLElement | null>;
  tour: string | null;
  onSpot: (id: string | null) => void;
  verdict?: Verdict | null;
}

interface Point {
  x: number;
  y: number;
}

export function NavSpider({ navRef, tour, onSpot, verdict = null }: NavSpiderProps) {
  const stored = useSyncExternalStore(subscribe, readEnabled, enabledOnServer);
  const reduceMotion = useReducedMotion() ?? false;
  const on = stored && !reduceMotion;
  const homeRef = useRef<HTMLButtonElement>(null);
  const x = useMotionValue(0);
  const dip = useMotionValue(0);
  const heading = useMotionValue(0);
  const rotate = useTransform(heading, (value) => `rotate(${value}deg)`);
  const [out, setOut] = useState(false);
  const [walking, setWalking] = useState(false);
  const [show, setShow] = useState<Point | null>(null);
  const flag = verdict ? labelFlags[verdict.label] : null;
  const showable = on && flag !== null;
  const endShow = useCallback(() => setShow(null), []);
  const hideSpider = useCallback(() => writeEnabled(false), []);

  function press() {
    if (out || show) return;
    const home = homeRef.current;
    if (showable && home) {
      const box = home.getBoundingClientRect();
      setShow({ x: box.left + box.width / 2, y: box.top + box.height / 2 });
      return;
    }
    writeEnabled(!stored);
  }

  useEffect(() => {
    if (!tour || !on || toured(tour)) return;
    let cancelled = false;
    let current: { stop: () => void } | null = null;
    const pause = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));
    const move = async (value: MotionValue<number>, target: number, duration: number) => {
      const controls = animate(value, target, { duration, ease: [0.45, 0, 0.3, 1] });
      current = controls;
      await controls;
    };

    async function walk(runId: string) {
      await pause(900);
      const nav = navRef.current;
      const home = homeRef.current;
      if (cancelled || !nav || !home) return;
      const stops = Array.from(nav.querySelectorAll<HTMLElement>("[data-tour]")).filter((stop) => stop.offsetWidth > 0);
      if (stops.length === 0) return;
      markToured(runId);
      const origin = nav.getBoundingClientRect().left;
      const centre = (element: HTMLElement) => {
        const box = element.getBoundingClientRect();
        return box.left - origin + box.width / 2;
      };
      x.set(centre(home));
      setOut(true);
      for (const stop of [...stops, home]) {
        const target = centre(stop);
        heading.set(target < x.get() ? 180 : 0);
        setWalking(true);
        await move(x, target, Math.min(1.4, Math.max(0.45, Math.abs(target - x.get()) / 170)));
        setWalking(false);
        if (cancelled || stop === home) break;
        heading.set(90);
        onSpot(stop.dataset.tour ?? null);
        await move(dip, 5, 0.22);
        await pause(550);
        await move(dip, 0, 0.22);
        onSpot(null);
        if (cancelled) break;
      }
      heading.set(0);
      setOut(false);
    }

    walk(tour);
    return () => {
      cancelled = true;
      current?.stop();
      dip.set(0);
      heading.set(0);
      setOut(false);
      setWalking(false);
      onSpot(null);
    };
  }, [tour, on, navRef, onSpot, x, dip, heading]);

  return (
    <>
      <button
        ref={homeRef}
        type="button"
        onClick={press}
        disabled={reduceMotion}
        aria-pressed={showable ? undefined : on}
        aria-label={showable ? "Ask the crawler about the verdict" : "Crawler"}
        title={
          reduceMotion
            ? "The crawler is off while reduced motion is on"
            : showable
              ? "Ask the crawler"
              : on
                ? "Crawler on"
                : "Crawler off"
        }
        className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full transition-colors duration-200 hover:bg-ink/[0.05] disabled:cursor-default"
      >
        <Spider
          walking={false}
          className={`size-5 transition-opacity duration-300 ${out || show ? "opacity-0" : on ? "opacity-100" : "opacity-30"}`}
        />
      </button>
      {out ? (
        <motion.span
          aria-hidden="true"
          className="pointer-events-none absolute top-0 z-10 -ml-[10px] -mt-[10px] block size-5"
          style={{ left: x, y: dip }}
        >
          <motion.span className="block size-5" style={{ transform: rotate }}>
            <Spider walking={walking} className="size-5" />
          </motion.span>
        </motion.span>
      ) : null}
      {show && flag && verdict
        ? createPortal(
            <SpiderShow
              start={show}
              flag={flag}
              score={verdict.score?.overall ?? null}
              onHide={hideSpider}
              onDone={endShow}
            />,
            document.body,
          )
        : null}
    </>
  );
}

const showLines: Record<Flag, string> = {
  green: "Poked every corner. This one holds weight.",
  yellow: "Mostly sturdy, but I found a few loose threads.",
  red: "Caught something nasty in my web.",
};

const webRings = [0.3, 0.55, 0.8, 1];
const webSpokes = 8;

interface SpiderShowProps {
  start: Point;
  flag: Flag;
  score: number | null;
  onHide: () => void;
  onDone: () => void;
}

interface Bubble {
  x: number;
  y: number;
  below: boolean;
}

function SpiderShow({ start, flag, score, onHide, onDone }: SpiderShowProps) {
  const sx = useMotionValue(start.x);
  const sy = useMotionValue(start.y);
  const heading = useMotionValue(-90);
  const scale = useMotionValue(0.72);
  const rotate = useTransform(heading, (value) => `rotate(${value}deg)`);
  const [walking, setWalking] = useState(false);
  const [web, setWeb] = useState<(Point & { r: number }) | null>(null);
  const [bubble, setBubble] = useState<Bubble | null>(null);
  const skip = useRef<() => void>(() => {});

  useEffect(() => {
    let cancelled = false;
    const running: { stop: () => void }[] = [];
    const ease = [0.45, 0, 0.3, 1] as const;
    const pause = (ms: number) =>
      new Promise<void>((resolve) => {
        const timer = window.setTimeout(resolve, ms);
        skip.current = () => {
          window.clearTimeout(timer);
          resolve();
        };
      });
    const move = (
      value: MotionValue<number>,
      target: number,
      duration: number,
      curve: typeof ease | "easeInOut" = ease,
    ) => {
      const controls = animate(value, target, { duration, ease: curve });
      running.push(controls);
      return controls;
    };
    const travel = async (to: Point, size: number) => {
      const dx = to.x - sx.get();
      const dy = to.y - sy.get();
      const duration = Math.min(1.5, Math.max(0.6, Math.hypot(dx, dy) / 520));
      heading.set((Math.atan2(dy, dx) * 180) / Math.PI);
      setWalking(true);
      await Promise.all([move(sx, to.x, duration), move(sy, to.y, duration), move(scale, size, duration)]);
      setWalking(false);
    };

    async function play() {
      const target = document.querySelector<HTMLElement>("[data-verdict-flag]");
      if (!target) return;
      let box = target.getBoundingClientRect();
      if (box.top < 96 || box.bottom > window.innerHeight - 160) {
        window.scrollTo({ top: window.scrollY + box.top - window.innerHeight * 0.32, behavior: "smooth" });
        await pause(750);
        if (cancelled) return;
        box = target.getBoundingClientRect();
      }
      const centre = { x: box.left + box.width / 2, y: box.top + box.height / 2 };
      const r = Math.min(84, Math.max(52, Math.max(box.width, box.height) * 0.85));
      await travel(centre, 1);
      if (cancelled) return;
      target
        .querySelector("svg")
        ?.animate(
          [
            { transform: "rotate(0deg)" },
            { transform: "rotate(-12deg)" },
            { transform: "rotate(9deg)" },
            { transform: "rotate(-5deg)" },
            { transform: "rotate(0deg)" },
          ],
          { duration: 700, easing: "ease-out" },
        );
      setWeb({ ...centre, r });
      await Promise.all([move(heading, heading.get() + 360, 0.9, "easeInOut"), move(scale, 1.15, 0.45, "easeInOut")]);
      if (cancelled) return;
      move(scale, 1, 0.3, "easeInOut");
      heading.set(-90);
      const below = centre.y - r - 120 < 8;
      setBubble({
        x: Math.min(window.innerWidth - 136, Math.max(136, centre.x)),
        y: below ? centre.y + r + 12 : centre.y - r - 12,
        below,
      });
      await pause(3400);
      if (cancelled) return;
      setBubble(null);
      setWeb(null);
      await pause(250);
      if (cancelled) return;
      await travel(start, 0.72);
    }

    play().then(() => {
      if (!cancelled) onDone();
    });
    return () => {
      cancelled = true;
      skip.current();
      running.forEach((controls) => controls.stop());
    };
  }, [start, sx, sy, heading, scale, onDone]);

  function hide() {
    onHide();
    skip.current();
  }

  const color = flagColors[flag];

  return (
    <div className="pointer-events-none fixed inset-0 z-50">
      <svg aria-hidden="true" className="absolute inset-0 size-full overflow-visible">
        <motion.line
          x1={start.x}
          y1={start.y}
          x2={sx}
          y2={sy}
          stroke="var(--ink)"
          strokeOpacity={0.3}
          strokeWidth={1}
        />
        <AnimatePresence>
          {web ? (
            <motion.g
              key="web"
              initial={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.3 }}
              fill="none"
              stroke="var(--ink)"
              strokeOpacity={0.35}
              strokeWidth={0.9}
              strokeLinecap="round"
            >
              {webPaths(web.x, web.y, web.r).map((d, index) => (
                <motion.path
                  key={d}
                  d={d}
                  initial={{ pathLength: 0 }}
                  animate={{ pathLength: 1 }}
                  transition={{ duration: 0.45, delay: index * 0.05, ease: "easeOut" }}
                />
              ))}
            </motion.g>
          ) : null}
        </AnimatePresence>
      </svg>
      <motion.span
        aria-hidden="true"
        className="absolute -ml-[14px] -mt-[14px] block size-7"
        style={{ left: sx, top: sy, scale }}
      >
        <motion.span className="block size-7" style={{ transform: rotate }}>
          <Spider walking={walking} />
        </motion.span>
      </motion.span>
      <AnimatePresence>
        {bubble ? (
          <motion.div
            key="bubble"
            role="status"
            initial={{ opacity: 0, scale: 0.85, y: bubble.below ? -8 : 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.9 }}
            transition={{ type: "spring", stiffness: 320, damping: 22 }}
            className="pointer-events-auto absolute w-64 rounded-xl border border-line/10 bg-card px-4 py-3 shadow-float"
            style={{
              left: bubble.x,
              top: bubble.y,
              translateX: "-50%",
              translateY: bubble.below ? "0%" : "-100%",
              originY: bubble.below ? 0 : 1,
            }}
          >
            <p className="label flex items-center justify-between gap-3" style={{ color }}>
              <span>{flagWords[flag]}</span>
              {score !== null ? <span className="tabular-nums">{score} / 100</span> : null}
            </p>
            <p className="mt-1.5 text-[15px] leading-snug">{showLines[flag]}</p>
            <button
              type="button"
              onClick={hide}
              className="label mt-2.5 cursor-pointer text-muted transition-colors duration-200 hover:text-ink"
            >
              Hide the crawler
            </button>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function webPaths(cx: number, cy: number, r: number): string[] {
  const points = (scale: number) =>
    Array.from({ length: webSpokes }, (_, index) => {
      const angle = (index / webSpokes) * Math.PI * 2 + Math.PI / webSpokes;
      return { x: cx + Math.cos(angle) * r * scale, y: cy + Math.sin(angle) * r * scale };
    });
  const outer = points(1);
  const spokes = outer.map((point) => `M${cx} ${cy}L${point.x.toFixed(1)} ${point.y.toFixed(1)}`);
  const rings = webRings.map((ring) => {
    const ringPoints = points(ring);
    const sag = 0.86;
    return ringPoints
      .map((point, index) => {
        const nextPoint = ringPoints[(index + 1) % ringPoints.length];
        const midX = cx + ((point.x + nextPoint.x) / 2 - cx) * sag;
        const midY = cy + ((point.y + nextPoint.y) / 2 - cy) * sag;
        return `${index === 0 ? `M${point.x.toFixed(1)} ${point.y.toFixed(1)}` : ""}Q${midX.toFixed(1)} ${midY.toFixed(1)} ${nextPoint.x.toFixed(1)} ${nextPoint.y.toFixed(1)}`;
      })
      .join("");
  });
  return [...spokes, ...rings];
}

export function useCrawlerEnabled(): boolean {
  const stored = useSyncExternalStore(subscribe, readEnabled, enabledOnServer);
  const reduceMotion = useReducedMotion() ?? false;
  return stored && !reduceMotion;
}

function Spider({ walking, className = "size-7" }: { walking: boolean; className?: string }) {
  const gait = walking ? "animate-gait" : "";
  const counterGait = walking ? "animate-gait-counter" : "";
  return (
    <svg viewBox="0 0 28 28" className={`overflow-visible text-ink ${className}`}>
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

function toured(runId: string): boolean {
  try {
    return window.sessionStorage.getItem(tourKey + runId) !== null;
  } catch {
    return false;
  }
}

function markToured(runId: string) {
  try {
    window.sessionStorage.setItem(tourKey + runId, "1");
  } catch {}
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
