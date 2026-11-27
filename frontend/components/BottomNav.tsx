"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { CrawlerToggle } from "@/components/Crawler";
import { downloadReport } from "@/lib/api";

export const vendorInputId = "vendor-url";

interface BottomNavProps {
  runId?: string;
  reportReady?: boolean;
  sections?: { id: string; label: string }[];
  crawler?: boolean;
}

type ReportState = "idle" | "loading" | "failed";

export default function BottomNav({ runId, reportReady = false, sections = [], crawler = false }: BottomNavProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [report, setReport] = useState<ReportState>("idle");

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
    <nav
      aria-label="Vetted"
      className="fixed bottom-4 left-1/2 z-40 flex max-w-[calc(100vw-24px)] -translate-x-1/2 items-center rounded-full border border-line/10 bg-card/90 p-1 shadow-float backdrop-blur-md"
    >
      <Link href="/" className="rounded-full px-3 py-1.5 text-[15px] font-semibold tracking-[-0.01em]">
        Vetted
      </Link>
      <Rule />
      <NavButton onClick={startNewCheck}>New check</NavButton>
      {runId && reportReady ? (
        <>
          <Rule />
          <NavButton onClick={saveReport} busy={report === "loading"}>
            <span className="relative">
              {report === "loading" ? (
                "Preparing"
              ) : report === "failed" ? (
                <span className="text-rust">Retry report</span>
              ) : (
                <>
                  <span className="sm:hidden">Report</span>
                  <span className="hidden sm:inline">Download report</span>
                </>
              )}
              {report === "loading" ? (
                <span aria-hidden="true" className="absolute -bottom-1 left-0 h-px w-full overflow-hidden bg-line/10">
                  <span className="absolute inset-y-0 left-0 w-2/5 animate-scan bg-accent" />
                </span>
              ) : null}
            </span>
          </NavButton>
        </>
      ) : null}
      {sections.map((section) => (
        <span key={section.id} className="hidden items-center sm:flex">
          <Rule />
          <a
            href={`#${section.id}`}
            className="rounded-full px-3 py-1.5 text-[13px] font-medium text-muted transition-colors duration-200 hover:bg-ink/[0.05] hover:text-ink"
          >
            {section.label}
          </a>
        </span>
      ))}
      {crawler ? (
        <span className="flex items-center">
          <Rule />
          <CrawlerToggle />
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
  );
}

function NavButton({ onClick, busy = false, children }: { onClick: () => void; busy?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-busy={busy}
      className="cursor-pointer whitespace-nowrap rounded-full px-3 py-1.5 text-[13px] font-medium transition-colors duration-200 hover:bg-ink/[0.05]"
    >
      {children}
    </button>
  );
}

function Rule() {
  return <span aria-hidden="true" className="h-4 w-px shrink-0 bg-line/15" />;
}
