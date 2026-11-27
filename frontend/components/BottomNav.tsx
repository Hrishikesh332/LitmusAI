"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavSpider } from "@/components/Crawler";
import { downloadReport } from "@/lib/api";
import type { Verdict } from "@/lib/types";

export const vendorInputId = "vendor-url";

interface BottomNavProps {
  runId?: string;
  reportReady?: boolean;
  sections?: { id: string; label: string }[];
  crawler?: boolean;
  tour?: boolean;
  verdict?: Verdict | null;
}

type ReportState = "idle" | "loading" | "failed";

export default function BottomNav({ runId, reportReady = false, sections = [], crawler = false, tour = false, verdict = null }: BottomNavProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [report, setReport] = useState<ReportState>("idle");
  const [spot, setSpot] = useState<string | null>(null);
  const navRef = useRef<HTMLElement>(null);
  const active = useActiveSection(sections.map((section) => section.id).join(","));
  const showReport = Boolean(runId && reportReady);
  const compact = showReport || sections.length > 0;

  function startNewCheck() {
    if (pathname === "/") {
      const input = document.getElementById(vendorInputId);
      window.scrollTo({ top: 0 });
      input?.focus();
      return;
    }
    router.push("/");
  }

  async function saveReport() {
    if (!runId || report === "loading") return;
    setReport("loading");
    try {
      const { blob, filename } = await downloadReport(runId);
      const href = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = href;
      anchor.download = filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(href), 1000);
      setReport("idle");
    } catch {
      setReport("failed");
    }
  }

  return (
    <>
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-x-0 bottom-0 z-30 h-28 bg-linear-to-t from-bg via-bg/85 to-transparent"
      />
      <nav
        ref={navRef}
        aria-label="Vetted"
        className="fixed inset-x-0 bottom-[max(1rem,env(safe-area-inset-bottom))] z-40 mx-auto flex w-fit max-w-[calc(100vw-24px)] animate-reveal items-center gap-0.5 rounded-full border border-line/[0.09] bg-card/95 p-1.5 shadow-float backdrop-blur-xl backdrop-saturate-150"
      >
        <Link
          href="/"
          className={`flex items-center gap-2 rounded-full py-1.5 pl-1.5 text-[15px] ${compact ? "pr-1.5 sm:pr-3" : "pr-3"} font-semibold tracking-[-0.01em] transition-colors duration-200 hover:bg-ink/[0.05]`}
        >
          <span aria-hidden="true" className="grid size-6 place-items-center rounded-full bg-ink text-bg">
            <Icon path="M5 8.4l2.1 2.1L11 6" className="size-3.5" strokeWidth={2} />
          </span>
          <span className={compact ? "sr-only sm:not-sr-only" : undefined}>Vetted</span>
        </Link>
        {sections.length > 0 ? (
          <>
            <Rule />
            {sections.map((section) => {
              const current = active === section.id;
              const spotted = spot === section.id;
              return (
                <a
                  key={section.id}
                  href={`#${section.id}`}
                  data-tour={section.id}
                  aria-current={current ? "location" : undefined}
                  title={section.label}
                  className={`flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-2 text-[13px] font-medium transition-colors duration-300 sm:px-3 ${
                    spotted
                      ? "bg-accent/10 text-accent"
                      : current
                        ? "bg-ink/[0.06] text-ink"
                        : "text-muted hover:bg-ink/[0.05] hover:text-ink"
                  }`}
                >
                  <Icon path={sectionIcons[section.id] ?? sectionIcons.research} />
                  <span className="sr-only sm:not-sr-only sm:whitespace-nowrap">{section.label}</span>
                </a>
              );
            })}
          </>
        ) : null}
        <Rule />
        <button
          type="button"
          onClick={startNewCheck}
          title="New check"
          className="flex cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-2 text-[13px] font-medium transition-colors duration-200 hover:bg-ink/[0.05] sm:px-3"
        >
          <Icon path="M8 3.5v9M3.5 8h9" />
          <span className={showReport ? "sr-only sm:not-sr-only sm:whitespace-nowrap" : undefined}>New check</span>
        </button>
        {showReport ? (
          <button
            type="button"
            onClick={saveReport}
            aria-busy={report === "loading"}
            data-tour="report"
            className={`relative ml-0.5 flex cursor-pointer items-center gap-1.5 overflow-hidden whitespace-nowrap rounded-full px-3 py-2 text-[13px] sm:px-3.5 font-medium transition-[background-color,box-shadow,color] duration-300 ${
              report === "failed"
                ? "bg-rust/10 text-rust hover:bg-rust/15"
                : "bg-ink text-bg shadow-soft hover:bg-ink/85"
            } ${spot === "report" ? "ring-2 ring-accent/60 ring-offset-2 ring-offset-card" : ""}`}
          >
            <Icon path={report === "failed" ? "M3.5 8a4.5 4.5 0 1 0 1.3-3.2M3.5 3v2.5H6" : "M8 2.5v8M4.5 7.5L8 11l3.5-3.5M3.5 13.5h9"} />
            {report === "loading" ? (
              "Preparing"
            ) : report === "failed" ? (
              "Retry report"
            ) : (
              <>
                <span className="sm:hidden">Report</span>
                <span className="hidden sm:inline">Download report</span>
              </>
            )}
            {report === "loading" ? (
              <span aria-hidden="true" className="absolute inset-x-0 bottom-0 h-0.5 overflow-hidden bg-bg/15">
                <span className="absolute inset-y-0 left-0 w-2/5 animate-scan bg-accent" />
              </span>
            ) : null}
          </button>
        ) : null}
        {crawler ? (
          <span className="flex items-center">
            <Rule />
            <NavSpider navRef={navRef} tour={tour && runId ? runId : null} onSpot={setSpot} verdict={verdict} />
          </span>
        ) : null}
        <span role="status" aria-live="polite" className="sr-only">
          {report === "loading"
            ? "Preparing the report"
            : report === "failed"
              ? "The report could not be downloaded"
              : ""}
        </span>
      </nav>
    </>
  );
}

const sectionIcons: Record<string, string> = {
  walkthrough: "M7 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM10 10l3.5 3.5",
  research: "M3 4h10M3 8h10M3 12h6",
};

function useActiveSection(key: string): string | null {
  const [active, setActive] = useState<string | null>(null);

  useEffect(() => {
    const ids = key ? key.split(",") : [];
    if (ids.length === 0) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4;
      const line = window.innerHeight * 0.45;
      let current: string | null = null;
      for (const id of ids) {
        const box = document.getElementById(id)?.getBoundingClientRect();
        if (!box) continue;
        if (box.top <= line && box.bottom > line) current = id;
        if (atEnd && box.top < window.innerHeight && box.bottom > 0) current = id;
      }
      setActive(current);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(update);
    };
    schedule();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      setActive(null);
    };
  }, [key]);

  return active;
}

function Icon({ path, className = "size-4", strokeWidth = 1.5 }: { path: string; className?: string; strokeWidth?: number }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className={`shrink-0 ${className}`}>
      <path d={path} fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function Rule(): ReactNode {
  return <span aria-hidden="true" className="mx-0.5 h-5 w-px shrink-0 bg-line/[0.12] sm:mx-1" />;
}
