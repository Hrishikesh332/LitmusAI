"use client";

import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import Crawler, { useCrawlerEnabled } from "@/components/Crawler";
import Pin, { pinBoxOf } from "@/components/Pin";
import { assetUrl } from "@/lib/api";
import { domainOf } from "@/lib/labels";
import type { Finding } from "@/lib/types";

interface SpecimenProps {
  mode: "live" | "page";
  url: string;
  title: string;
  screenshot: string | null;
  mobileScreenshot: string | null;
  pageWidth: number;
  pageHeight: number;
  findings: ReadonlyMap<string, Finding>;
  highlightedId: string | null;
  onSelectFinding: (findingId: string) => void;
}

export default function Specimen({
  mode,
  url,
  title,
  screenshot,
  mobileScreenshot,
  pageWidth,
  pageHeight,
  findings,
  highlightedId,
  onSelectFinding,
}: SpecimenProps) {
  const frameRef = useRef<HTMLDivElement>(null);
  const plateRef = useRef<HTMLDivElement>(null);
  const [loadedSource, setLoadedSource] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [inView, setInView] = useState(false);
  const reduceMotion = useReducedMotion();
  const crawling = useCrawlerEnabled();
  const source = screenshot ? assetUrl(screenshot) : null;
  const loaded = source !== null && loadedSource === source;
  const live = mode === "live";
  const touring = loaded && crawling && (live || inView);

  useEffect(() => {
    const frame = frameRef.current;
    if (live || inView || !frame) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) setInView(true);
      },
      { threshold: 0.35 },
    );
    observer.observe(frame);
    return () => observer.disconnect();
  }, [live, inView]);
  const placed = Array.from(findings.values()).flatMap((finding) => {
    const box = pinBoxOf(finding);
    return box ? [{ finding, box }] : [];
  });

  useEffect(() => {
    const frame = frameRef.current;
    const plate = plateRef.current;
    const finding = highlightedId ? findings.get(highlightedId) : undefined;
    const box = finding ? pinBoxOf(finding) : null;
    if (!live || !frame || !plate || !box || plate.offsetHeight === 0) return;
    const pinTop = plate.offsetTop + (box.top / 100) * plate.offsetHeight;
    const pinBottom = pinTop + (box.height / 100) * plate.offsetHeight;
    if (pinTop >= frame.scrollTop + 24 && pinBottom <= frame.scrollTop + frame.clientHeight - 24) return;
    frame.scrollTo({
      top: Math.max(0, (pinTop + pinBottom) / 2 - frame.clientHeight / 2),
      behavior: reduceMotion ? "auto" : "smooth",
    });
  }, [highlightedId, findings, reduceMotion, live]);

  return (
    <figure className="w-full">
      <div className="frame relative">
        <div
          ref={frameRef}
          className={`relative overflow-x-hidden [overflow-anchor:none] ${
            live
              ? "max-h-[56svh] overflow-y-auto overscroll-contain [scrollbar-color:rgb(10_10_12/0.2)_transparent] [scrollbar-width:thin] lg:max-h-[calc(100vh-112px)]"
              : expanded
                ? ""
                : "max-h-[880px] overflow-y-hidden"
          }`}
        >
          {source ? (
            <div ref={plateRef} className="relative">
              <img
                key={source}
                src={source}
                alt={title ? `Screenshot of ${title}` : "Screenshot of the vendor’s page"}
                width={pageWidth > 0 ? pageWidth : undefined}
                height={pageHeight > 0 ? pageHeight : undefined}
                onLoad={() => setLoadedSource(source)}
                className={`block h-auto w-full transition-opacity duration-500 ease-out ${loaded ? "opacity-100" : "opacity-0"}`}
              />
              {loaded
                ? placed.map(({ finding, box }, index) => (
                    <Pin
                      key={finding.id}
                      finding={finding}
                      number={index + 1}
                      box={box}
                      highlighted={finding.id === highlightedId}
                      receded={highlightedId !== null && finding.id !== highlightedId}
                      onSelect={onSelectFinding}
                    />
                  ))
                : null}
              {touring ? (
                <Crawler pins={placed} plateRef={plateRef} frameRef={frameRef} focusId={highlightedId} />
              ) : null}
            </div>
          ) : (
            <EmptyPlate url={url} />
          )}
        </div>
        {!live && source ? (
          <div className="flex items-center justify-between gap-4 border-t border-line/10 px-4 py-2.5">
            <span className="label text-muted">{expanded ? "Whole page" : "Top of the page"}</span>
            <span className="flex items-center gap-5">
              {mobileScreenshot ? (
                <a
                  href={assetUrl(mobileScreenshot)}
                  target="_blank"
                  rel="noreferrer"
                  className="text-link text-sm font-medium text-muted hover:text-ink"
                >
                  Mobile view
                </a>
              ) : null}
              <button
                type="button"
                onClick={() => setExpanded((current) => !current)}
                aria-expanded={expanded}
                className="text-link cursor-pointer text-sm font-medium text-accent"
              >
                {expanded ? "Show less" : "Show the whole page"}
              </button>
            </span>
          </div>
        ) : null}
      </div>
      {live && source ? (
        <figcaption className="mt-3 flex items-start justify-between gap-4">
          <span className="min-w-0">
            <span className="label block text-muted">Captured page</span>
            <span data-verbatim className="mt-1 block truncate text-[13px] text-ink/80">
              {title || domainOf(url)}
            </span>
          </span>
          {mobileScreenshot ? <MobileThumb src={assetUrl(mobileScreenshot)} /> : null}
        </figcaption>
      ) : null}
    </figure>
  );
}

function MobileThumb({ src }: { src: string }) {
  return (
    <a
      href={src}
      target="_blank"
      rel="noreferrer"
      className="group flex shrink-0 items-start gap-2.5"
      aria-label="Open the mobile screenshot"
    >
      <span className="label pt-0.5 text-muted transition-colors duration-200 group-hover:text-accent">Mobile</span>
      <span className="frame block h-20 w-10">
        <img src={src} alt="" className="h-full w-full object-cover object-top" />
      </span>
    </a>
  );
}

function EmptyPlate({ url }: { url: string }) {
  return (
    <div className="bg-grid relative grid aspect-[4/3] place-items-center px-6 sm:aspect-[16/10]">
      <div className="text-center">
        <p className="label text-muted">Opening</p>
        <p className="mt-2 max-w-full break-words font-mono text-lg text-ink/70 sm:text-xl">{readableUrl(url)}</p>
      </div>
    </div>
  );
}

function readableUrl(url: string): string {
  return url
    .replace(/^[a-z][a-z0-9+.-]*:\/\//i, "")
    .replace(/^www\./i, "")
    .replace(/\/+$/, "");
}
