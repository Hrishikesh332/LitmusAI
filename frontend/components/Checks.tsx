"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import SourceChip, { SourceMark } from "@/components/SourceChip";
import { ScanBar } from "@/components/StatusLine";
import { axisNames, checkGroupWords, checkTones, checkWords, toneColors, type Tone } from "@/lib/labels";
import type { Check } from "@/lib/types";

type Filter = "all" | "good" | "bad" | "unsure";

const visibleWhileLive = 8;

const filters: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "good", label: "Confirmed" },
  { id: "bad", label: "Flagged" },
  { id: "unsure", label: "Unverified" },
];

export function tallyOf(checks: Iterable<Check>) {
  const list = Array.from(checks);
  const sources = new Set(list.flatMap((check) => check.sources.map((source) => source.url)));
  return {
    checks: list.length,
    sources: sources.size,
    confirmed: list.filter((check) => checkTones[check.state] === "good").length,
    flagged: list.filter((check) => checkTones[check.state] === "bad").length,
    unverified: list.filter((check) => checkTones[check.state] === "unsure").length,
  };
}

export function CheckFeed({ checks }: { checks: ReadonlyMap<string, Check> }) {
  const [showAll, setShowAll] = useState(false);
  const newestFirst = Array.from(checks.values()).reverse();
  const visible = showAll ? newestFirst : newestFirst.slice(0, visibleWhileLive);
  const tally = tallyOf(newestFirst);

  return (
    <div>
      <div role="group" className="flex flex-wrap gap-x-6 gap-y-2" aria-label="Research so far">
        <Figure value={tally.checks} label={tally.checks === 1 ? "check" : "checks"} />
        <Figure value={tally.sources} label={tally.sources === 1 ? "source read" : "sources read"} />
        <Figure value={tally.confirmed} label="confirmed" tone="good" />
        <Figure value={tally.flagged} label="flagged" tone="bad" />
      </div>
      {newestFirst.length === 0 ? (
        <p className="mt-4 border-t border-line/10 pt-4 text-sm text-muted">
          The questions a careful buyer would ask appear here as the agent asks them.
        </p>
      ) : (
        <ul className="mt-4 border-b border-line/10">
          <AnimatePresence initial={false}>
            {visible.map((check) => (
              <motion.li
                key={check.id}
                layout="position"
                initial={{ opacity: 0, y: -8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
                className="relative border-t border-line/10"
              >
                <LiveCheck check={check} />
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      )}
      {newestFirst.length > visibleWhileLive ? (
        <button
          type="button"
          onClick={() => setShowAll((current) => !current)}
          className="text-link mt-4 cursor-pointer text-sm font-medium text-accent"
        >
          {showAll ? "Show the latest" : `Show all ${newestFirst.length} checks`}
        </button>
      ) : null}
    </div>
  );
}

export function CheckArchive({ checks }: { checks: ReadonlyMap<string, Check> }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [openIds, setOpenIds] = useState<ReadonlySet<string>>(new Set());
  const all = Array.from(checks.values());
  const shown = all.filter((check) => filter === "all" || checkTones[check.state] === filter);
  const counts: Record<Filter, number> = {
    all: all.length,
    good: all.filter((check) => checkTones[check.state] === "good").length,
    bad: all.filter((check) => checkTones[check.state] === "bad").length,
    unsure: all.filter((check) => checkTones[check.state] === "unsure").length,
  };

  const toggle = (id: string) =>
    setOpenIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (all.length === 0) return null;

  return (
    <div>
      <div role="group" aria-label="Filter checks" className="flex flex-wrap gap-x-5 gap-y-2 border-b border-line/10">
        {filters.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            aria-pressed={filter === id}
            onClick={() => setFilter(id)}
            className={`-mb-px cursor-pointer border-b-2 pb-2 text-sm font-medium transition-colors duration-200 ${
              filter === id ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"
            }`}
          >
            {label}
            <span className="ml-1.5 font-mono text-[11px] tabular-nums text-muted">{counts[id]}</span>
          </button>
        ))}
      </div>
      <ul>
        {shown.map((check) => (
          <li key={check.id} className="border-b border-line/10">
            <ArchivedCheck check={check} open={openIds.has(check.id)} onToggle={() => toggle(check.id)} />
          </li>
        ))}
      </ul>
      {shown.length === 0 ? <p className="pt-4 text-sm text-muted">Nothing here.</p> : null}
    </div>
  );
}

function LiveCheck({ check }: { check: Check }) {
  const latestQuery = check.queries[check.queries.length - 1];
  const tone = checkTones[check.state];

  return (
    <div className="py-3.5">
      {tone === "pending" ? (
        <span aria-hidden="true" className="absolute -top-px left-0 block h-px w-full overflow-hidden">
          <span className="absolute inset-y-0 left-0 w-1/4 animate-scan bg-accent" />
        </span>
      ) : null}
      <CheckHeader check={check} />
      <p className="mt-1.5 text-[15px] font-medium leading-snug text-ink">{check.title}</p>
      {latestQuery ? (
        <p className="mt-1 truncate font-mono text-xs leading-5 text-muted" title={latestQuery}>
          {latestQuery}
        </p>
      ) : null}
      {check.sources.length > 0 ? (
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {check.sources.slice(0, 4).map((source) => (
            <SourceChip key={source.url} source={source} popIn />
          ))}
          {check.sources.length > 4 ? (
            <span className="font-mono text-[11px] text-muted">and {check.sources.length - 4} more</span>
          ) : null}
        </div>
      ) : null}
      <AnimatePresence initial={false}>
        {tone !== "pending" && check.outcome ? (
          <motion.p
            key="outcome"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden text-[13px] leading-relaxed text-muted"
          >
            <span className="block pt-2">{check.outcome}</span>
          </motion.p>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function ArchivedCheck({ check, open, onToggle }: { check: Check; open: boolean; onToggle: () => void }) {
  return (
    <div className="py-3.5">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="group grid w-full cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-start gap-x-4 text-left"
      >
        <span className="min-w-0">
          <CheckHeader check={check} />
          <span className="mt-1.5 block text-[15px] font-medium leading-snug text-ink transition-colors duration-200 group-hover:text-accent">
            {check.title}
          </span>
          {check.outcome ? (
            <span className="mt-1 block text-[13px] leading-relaxed text-muted">{check.outcome}</span>
          ) : null}
        </span>
        <span className="label pt-5 text-muted transition-colors duration-200 group-hover:text-ink">
          {open ? "Less" : "More"}
        </span>
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            key="detail"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="grid gap-4 pt-4 sm:grid-cols-[7rem_minmax(0,1fr)]">
              {check.queries.length > 0 ? (
                <>
                  <p className="label text-muted">Searched</p>
                  <ol className="space-y-1">
                    {check.queries.map((query, index) => (
                      <li key={`${query}-${index}`} className="break-words font-mono text-xs leading-5 text-ink/80">
                        {query}
                      </li>
                    ))}
                  </ol>
                </>
              ) : null}
              {check.sources.length > 0 ? (
                <>
                  <p className="label text-muted">Read</p>
                  <ul className="space-y-1.5">
                    {check.sources.map((source) => (
                      <li key={source.url}>
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noreferrer"
                          className="group/link flex min-w-0 items-baseline gap-3 text-[13px] text-ink/80 transition-colors duration-200 hover:text-accent"
                        >
                          <span className="shrink-0 text-xs text-muted group-hover/link:text-accent">
                            <SourceMark url={source.url} favicon={source.favicon} />
                          </span>
                          {source.title ? (
                            <span data-verbatim className="truncate">
                              {source.title}
                            </span>
                          ) : null}
                        </a>
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {check.queries.length === 0 && check.sources.length === 0 ? (
                <p className="text-[13px] text-muted sm:col-span-2">Checked directly, without a web search.</p>
              ) : null}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function CheckHeader({ check }: { check: Check }) {
  const tone = checkTones[check.state];
  return (
    <span className="flex items-baseline justify-between gap-3">
      <span className="label truncate text-muted">
        {checkGroupWords[check.step] ?? "Research"}
        {check.axis ? <span className="ml-3 text-muted/70">{axisNames[check.axis]}</span> : null}
      </span>
      <span className="label inline-flex shrink-0 items-center gap-1.5" style={{ color: toneColors[tone] }}>
        <ToneGlyph tone={tone} />
        {checkWords[check.state]}
      </span>
    </span>
  );
}

function ToneGlyph({ tone }: { tone: Tone }) {
  if (tone === "pending") return <ScanBar className="w-5" />;
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true" className="size-3">
      {tone === "good" || tone === "neutral" ? (
        <path
          d="M2.5 6.2l2.2 2.2 4.8-4.9"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : null}
      {tone === "bad" ? (
        <path
          d="M3.2 3.2l5.6 5.6M8.8 3.2l-5.6 5.6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      ) : null}
      {tone === "unsure" ? (
        <path d="M2.5 6h7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      ) : null}
    </svg>
  );
}

function Figure({ value, label, tone }: { value: number; label: string; tone?: Tone }) {
  return (
    <p className="flex items-baseline gap-1.5">
      <span
        className="font-mono text-[15px] font-medium tabular-nums"
        style={{ color: tone && value > 0 ? toneColors[tone] : "var(--ink)" }}
      >
        {value}
      </span>
      <span className="text-[13px] text-muted">{label}</span>
    </p>
  );
}
