"use client";

import { MotionConfig } from "motion/react";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useState, type ReactNode } from "react";
import BottomNav from "@/components/BottomNav";
import CancelRun from "@/components/CancelRun";
import { CheckFeed } from "@/components/Checks";
import EvidenceViewer from "@/components/EvidenceViewer";
import Pipeline from "@/components/Pipeline";
import ResearchTrail from "@/components/ResearchTrail";
import Reveal from "@/components/Reveal";
import Specimen from "@/components/Specimen";
import StatusLine from "@/components/StatusLine";
import UrlForm from "@/components/UrlForm";
import VerdictHeader from "@/components/VerdictHeader";
import Walkthrough from "@/components/Walkthrough";
import { assetUrl } from "@/lib/api";
import { hasBox, pinItems, walkthroughItems } from "@/lib/evidence";
import { domainOf } from "@/lib/labels";
import { emptyRunState, useRun, type RunState } from "@/lib/useRun";

export default function RunPage() {
  return (
    <MotionConfig reducedMotion="user">
      <Suspense fallback={<LiveLayout run={emptyRunState} onSelectFinding={ignoreSelection} highlightedId={null} />}>
        <RunFromParams />
      </Suspense>
    </MotionConfig>
  );
}

function RunFromParams() {
  const { runId } = useParams<{ runId: string }>();
  return <RunScreen key={runId} runId={runId} />;
}

function RunScreen({ runId }: { runId: string }) {
  const run = useRun(runId);
  const [pinIndex, setPinIndex] = useState<number | null>(null);
  const reasons = run.verdict?.reasons ?? [];
  const highlights = run.verdict?.highlights ?? [];
  const pins = pinItems(reasons, run.findings, run.signals);
  const pinned = Array.from(run.findings.values()).filter(hasBox);
  const highlightedId = pinIndex !== null ? (pins[pinIndex]?.findingId ?? null) : null;
  const selectFinding = (findingId: string) => {
    const position = pinned.findIndex((finding) => finding.id === findingId);
    setPinIndex(position >= 0 ? position : null);
  };
  const closeViewer = useCallback(() => setPinIndex(null), []);
  const done = run.verdict !== null;
  const stopped = !done && (run.status === "failed" || run.status === "cancelled");

  return (
    <>
      {stopped ? (
        <RunStopped cancelled={run.status === "cancelled"} message={run.error} />
      ) : done ? (
        <ResultLayout run={run} runId={runId} onSelectFinding={selectFinding} highlightedId={highlightedId} />
      ) : (
        <LiveLayout run={run} runId={runId} onSelectFinding={selectFinding} highlightedId={highlightedId} />
      )}
      <EvidenceViewer
        items={pins}
        index={pinIndex}
        highlights={highlights}
        onIndexChange={setPinIndex}
        onClose={closeViewer}
      />
      <BottomNav
        runId={runId}
        reportReady={run.status === "done" && done}
        crawler={!done && run.status === "running"}
        sections={
          stopped
            ? []
            : done
              ? [
                  { id: "walkthrough", label: "Evidence" },
                  { id: "research", label: "Research" },
                ]
              : [{ id: "research", label: "Research" }]
        }
      />
    </>
  );
}

interface LayoutProps {
  run: RunState;
  onSelectFinding: (findingId: string) => void;
  highlightedId: string | null;
}

function LiveLayout({ run, runId, onSelectFinding, highlightedId }: LayoutProps & { runId?: string }) {
  const host = domainOf(run.url);
  return (
    <main className="mx-auto grid w-full max-w-[1360px] gap-12 px-4 pb-32 pt-6 sm:px-6 lg:grid-cols-[minmax(0,58fr)_minmax(0,42fr)] lg:gap-14 lg:px-8 lg:pt-8">
      <div className="min-w-0 lg:sticky lg:top-8 lg:self-start">
        <Specimen
          mode="live"
          url={run.url}
          title={run.title}
          screenshot={run.screenshot}
          mobileScreenshot={run.mobileScreenshot}
          pageWidth={run.pageWidth}
          pageHeight={run.pageHeight}
          findings={run.findings}
          highlightedId={highlightedId}
          onSelectFinding={onSelectFinding}
        />
      </div>
      <section id="research" className="min-w-0 scroll-mt-8 lg:max-w-[540px]">
        <Reveal>
          <p className="label text-accent">Checking</p>
          <h1 className="mt-3 break-words text-3xl font-semibold tracking-[-0.02em] sm:text-4xl">
            {run.url ? host : "Getting ready"}
          </h1>
          <div className="mt-6 border-t border-line/15 pt-4">
            <StatusLine text={run.statusText || "Opening the page"} />
            {runId && run.url && run.status === "running" ? <CancelRun runId={runId} /> : null}
          </div>
        </Reveal>
        <Reveal delay={0.1} className="mt-12">
          <h2 className="text-xl font-semibold tracking-[-0.015em]">Research</h2>
          <p className="mt-1.5 text-sm text-muted">Every step and every question, as the agent works.</p>
          {run.steps.size > 0 ? (
            <div className="mt-6">
              <Pipeline steps={run.steps} />
            </div>
          ) : null}
          <div className="mt-10">
            <CheckFeed checks={run.checks} />
          </div>
        </Reveal>
      </section>
    </main>
  );
}

function ResultLayout({ run, runId, onSelectFinding, highlightedId }: LayoutProps & { runId: string }) {
  const verdict = run.verdict;
  if (!verdict) return null;
  const items = walkthroughItems(verdict.reasons, run.findings, run.signals);
  const problems = items.filter((item) => item.kind === "problem").length;
  const reasonsCount = items.length - problems;

  return (
    <main className="mx-auto w-full max-w-[1120px] px-4 pb-36 pt-8 sm:px-8 sm:pt-12">
      <VerdictHeader verdict={verdict} url={run.url} runId={runId} createdAt={run.createdAt} />
      {items.length > 0 ? (
        <Section
          id="walkthrough"
          label="Walkthrough"
          title="The evidence, point by point"
          intro={`${reasonsCount} ${reasonsCount === 1 ? "reason" : "reasons"}${
            problems > 0 ? ` and ${problems} ${problems === 1 ? "problem" : "problems"} spotted on the site` : ""
          }. Each card shows where the point came from.`}
        >
          <Walkthrough items={items} highlights={verdict.highlights ?? []} />
        </Section>
      ) : null}
      {run.screenshot || run.evidenceImage ? (
        <Section
          id="full-page"
          label="Full page"
          title="Full page, marked up"
          intro="Every box is something the agent pinned and checked. Select one to see it up close."
        >
          {run.screenshot ? (
            <Specimen
              mode="page"
              url={run.url}
              title={run.title}
              screenshot={run.screenshot}
              mobileScreenshot={run.mobileScreenshot}
              pageWidth={run.pageWidth}
              pageHeight={run.pageHeight}
              findings={run.findings}
              highlightedId={highlightedId}
              onSelectFinding={onSelectFinding}
            />
          ) : null}
          {run.evidenceImage ? (
            <a
              href={assetUrl(run.evidenceImage)}
              target="_blank"
              rel="noreferrer"
              className="text-link mt-4 inline-block text-sm font-medium text-accent"
            >
              Open the annotated image
            </a>
          ) : null}
        </Section>
      ) : null}
      <section id="research" className="mt-20 scroll-mt-8">
        <ResearchTrail steps={run.steps} checks={run.checks} seconds={run.ledger?.seconds ?? null} />
        {run.ledger ? (
          <p className="mt-4 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] tabular-nums text-muted">
            <span>{Math.round(run.ledger.tavily_credits)} search credits</span>
            <span>{Math.round(run.ledger.vendor_requests)} requests to the vendor</span>
            <span>{Math.round(run.ledger.model_calls)} model calls</span>
          </p>
        ) : null}
      </section>
      <section className="mt-20 border-t-2 border-ink pt-8" aria-labelledby="next-check">
        <h2 id="next-check" className="text-2xl font-semibold tracking-[-0.02em]">
          Check another vendor
        </h2>
        <div className="mt-6 max-w-[640px]">
          <UrlForm />
        </div>
      </section>
    </main>
  );
}

function Section({
  id,
  label,
  title,
  intro,
  children,
}: {
  id: string;
  label: string;
  title: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="mt-20 scroll-mt-8">
      <Reveal>
        <p className="label text-accent">{label}</p>
        <h2 id={`${id}-title`} className="mt-3 text-2xl font-semibold tracking-[-0.02em] sm:text-3xl">
          {title}
        </h2>
        <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted">{intro}</p>
      </Reveal>
      <div className="mt-8">{children}</div>
    </section>
  );
}

function RunStopped({ cancelled, message }: { cancelled: boolean; message: string | null }) {
  return (
    <main className="mx-auto w-full max-w-[680px] px-4 pb-36 pt-16 sm:px-6 sm:pt-24">
      <p className={`label ${cancelled ? "text-muted" : "text-rust"}`}>{cancelled ? "Cancelled" : "Stopped"}</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.02em] sm:text-4xl">
        {cancelled ? "You cancelled this check." : "The check didn’t finish."}
      </h1>
      <p className="mt-4 text-base leading-relaxed text-muted">
        {cancelled
          ? "The agent stopped before reaching a verdict. You can start another check below."
          : message || "Something stopped the agent before it could reach a verdict."}
      </p>
      <div className="mt-10">
        <UrlForm />
      </div>
    </main>
  );
}

function ignoreSelection() {}
