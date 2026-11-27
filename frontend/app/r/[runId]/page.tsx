"use client";

import { MotionConfig } from "motion/react";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useCallback, useState, type ReactNode } from "react";
import BottomNav from "@/components/BottomNav";
import CancelRun from "@/components/CancelRun";
import { CheckArchive, CheckFeed, complianceOf } from "@/components/Checks";
import EvidenceViewer from "@/components/EvidenceViewer";
import Pipeline from "@/components/Pipeline";
import ResearchTrail from "@/components/ResearchTrail";
import Reveal from "@/components/Reveal";
import Specimen from "@/components/Specimen";
import StatusLine from "@/components/StatusLine";
import UrlForm from "@/components/UrlForm";
import VerdictHeader from "@/components/VerdictHeader";
import Walkthrough from "@/components/Walkthrough";
import { ApiError, startRun } from "@/lib/api";
import { hasBox, pinItems, walkthroughItems } from "@/lib/evidence";
import { domainOf } from "@/lib/labels";
import { rememberCheck } from "@/lib/recent";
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
  const hasCompliance = complianceOf(run.checks).size > 0;

  return (
    <>
      {stopped ? (
        <RunStopped cancelled={run.status === "cancelled"} message={run.error} />
      ) : done ? (
        <ResultLayout run={run} onSelectFinding={selectFinding} highlightedId={highlightedId} />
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
        crawler={done || run.status === "running"}
        tour={done}
        verdict={done ? run.verdict : null}
        sections={
          stopped
            ? []
            : done
              ? [
                  { id: "walkthrough", label: "Evidence" },
                  ...(hasCompliance ? [{ id: "compliance", label: "Compliance" }] : []),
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

function ResultLayout({ run, onSelectFinding, highlightedId }: LayoutProps) {
  const verdict = run.verdict;
  if (!verdict) return null;
  const items = walkthroughItems(verdict.reasons, run.findings, run.signals);
  const problems = items.filter((item) => item.kind === "problem").length;
  const reasonsCount = items.length - problems;
  const compliance = complianceOf(run.checks);

  return (
    <main className="relative isolate mx-auto w-full max-w-[1120px] px-4 pb-36 pt-10 sm:px-8 sm:pt-16">
      <div
        aria-hidden="true"
        className="bg-grid mask-fade pointer-events-none absolute inset-x-[-50vw] top-0 -z-10 h-[760px]"
      />
      <VerdictHeader
        verdict={verdict}
        url={run.url}
        createdAt={run.createdAt}
        signals={run.signals}
        actions={run.status === "done" ? <CheckAgain url={run.url} /> : null}
      />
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
      {compliance.size > 0 ? (
        <Section
          id="compliance"
          label="Compliance"
          title="Security and compliance checks"
          intro="Direct checks of the website and its records, plus every security or compliance claim on the site checked against independent sources."
        >
          <CheckArchive checks={compliance} />
        </Section>
      ) : null}
      {run.screenshot ? (
        <Section
          id="full-page"
          label="Full page"
          title="Full page, marked up"
          intro="Every box is something the agent pinned and checked. Select one to see it up close."
        >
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
        </Section>
      ) : null}
      <section id="research" className="mt-20 scroll-mt-8">
        <ResearchTrail steps={run.steps} checks={run.checks} seconds={run.ledger?.seconds ?? null} />
      </section>
      <section className="relative isolate mt-24 pb-4 pt-16" aria-labelledby="next-check">
        <div
          aria-hidden="true"
          className="bg-grid pointer-events-none absolute inset-x-[-50vw] inset-y-0 -z-10 [mask-image:radial-gradient(50%_50%_at_50%_50%,#000_25%,transparent_100%)]"
        />
        <p className="label text-accent">Next vendor</p>
        <h2 id="next-check" className="mt-3 text-2xl font-semibold tracking-[-0.02em] sm:text-3xl">
          Check another vendor
        </h2>
        <div className="mt-6 max-w-[640px]">
          <UrlForm />
        </div>
      </section>
    </main>
  );
}

function CheckAgain({ url }: { url: string }) {
  const router = useRouter();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function checkAgain() {
    if (starting) return;
    setStarting(true);
    setError(null);
    try {
      const runId = await startRun(url, true);
      rememberCheck({ runId, url, at: Date.now() });
      router.push(`/r/${encodeURIComponent(runId)}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "The agent isn’t answering. Try again.");
    }
    setStarting(false);
  }

  return (
    <span className="flex items-center gap-3">
      {error ? (
        <span role="alert" className="text-[13px] text-rust">
          {error}
        </span>
      ) : null}
      <button
        type="button"
        onClick={() => void checkAgain()}
        disabled={starting}
        className="inline-flex h-8 cursor-pointer items-center rounded-md border border-line/20 bg-card px-3 text-[13px] font-medium text-ink transition-colors duration-200 hover:border-accent hover:text-accent disabled:cursor-default disabled:opacity-60"
      >
        {starting ? "Starting" : "Check again"}
      </button>
    </span>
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
