"use client";

import { motion } from "motion/react";
import { useEffect, useState, useSyncExternalStore, type SyntheticEvent } from "react";
import { createPortal } from "react-dom";
import { assetUrl, loadPreview, settledPreview } from "@/lib/api";
import { cleanQuote, domainOf, sourceKindWords } from "@/lib/labels";
import type { Preview, SourceKind } from "@/lib/types";

export interface Linked {
  url: string;
  title: string;
  favicon: string | null;
  quote?: string;
  kind?: SourceKind;
  archived_url?: string | null;
}

const peekWidth = 288;

export function usePreview(url: string, enabled = true): Preview | null | undefined {
  const [preview, setPreview] = useState<{ url: string; value: Preview | null } | null>(null);
  const known = preview?.url === url ? preview.value : settledPreview(url);

  useEffect(() => {
    if (!enabled || known !== undefined) return;
    let live = true;
    void loadPreview(url).then((value) => {
      if (live) setPreview({ url, value });
    });
    return () => {
      live = false;
    };
  }, [url, enabled, known]);

  return known;
}

export default function SourceChip({ source, popIn = false }: { source: Linked; popIn?: boolean }) {
  const peek = usePeek();
  return (
    <>
      <motion.a
        href={source.url}
        target="_blank"
        rel="noreferrer"
        initial={popIn ? { opacity: 0, y: 3 } : false}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
        {...peek.handlers}
        className="relative z-10 inline-flex max-w-full items-center text-xs font-medium text-muted transition-colors duration-200 hover:text-accent"
      >
        <SourceMark url={source.url} favicon={source.favicon} />
      </motion.a>
      <Peek source={source} at={peek.at} />
    </>
  );
}

export function SourceMark({ url, favicon }: { url: string; favicon: string | null }) {
  const domain = domainOf(url);
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      <Favicon url={url} favicon={favicon} />
      <span className="truncate">{domain}</span>
    </span>
  );
}

function Favicon({ url, favicon, preview }: { url: string; favicon: string | null; preview?: Preview | null }) {
  const [failed, setFailed] = useState<string[]>([]);
  const candidates = [favicon ? assetUrl(favicon) : null, preview?.icon ?? null].filter(
    (candidate): candidate is string => Boolean(candidate) && !failed.includes(candidate as string),
  );
  const src = candidates[0];

  return src ? (
    <img
      src={src}
      alt=""
      width={14}
      height={14}
      referrerPolicy="no-referrer"
      onError={() => setFailed((current) => [...current, src])}
      className="size-3.5 shrink-0 rounded-[2px]"
    />
  ) : (
    <span
      aria-hidden="true"
      className="grid size-3.5 shrink-0 place-items-center rounded-[2px] border border-line/15 font-mono text-[9px] uppercase text-muted"
    >
      {domainOf(url).charAt(0)}
    </span>
  );
}

function Thumb({
  url,
  favicon,
  preview,
  className,
}: {
  url: string;
  favicon: string | null;
  preview: Preview | null | undefined;
  className: string;
}) {
  const [failed, setFailed] = useState(false);
  const image = preview?.image && !failed ? preview.image : null;

  return (
    <span
      className={`relative block shrink-0 overflow-hidden bg-tint ${
        preview === undefined ? "animate-pulse" : ""
      } ${className}`}
    >
      {image ? (
        <img
          src={image}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setFailed(true)}
          className="absolute inset-0 size-full object-cover"
        />
      ) : preview !== undefined ? (
        <span className="absolute inset-0 grid place-items-center">
          <Favicon url={url} favicon={favicon} preview={preview} />
        </span>
      ) : null}
    </span>
  );
}

export function SourceCard({ source }: { source: Linked }) {
  const preview = usePreview(source.url);
  const title = source.title || preview?.title || domainOf(source.url);

  return (
    <div className="group/card relative grid grid-cols-[6rem_minmax(0,1fr)] gap-3 rounded-md border border-line/10 bg-card p-2 transition-colors duration-200 hover:border-line/30">
      <Thumb
        url={source.url}
        favicon={source.favicon}
        preview={preview}
        className="aspect-[1.91/1] w-24 rounded-[3px] border border-line/10"
      />
      <div className="min-w-0 py-0.5">
        <p className="flex min-w-0 items-center gap-2 text-xs text-muted">
          <SourceMark url={source.url} favicon={source.favicon ?? preview?.icon ?? null} />
        </p>
        <a
          href={source.url}
          target="_blank"
          rel="noreferrer"
          data-verbatim
          className="mt-1 line-clamp-2 text-[13px] font-medium leading-snug text-ink transition-colors duration-200 after:absolute after:inset-0 group-hover/card:text-accent"
        >
          {title}
        </a>
        {source.archived_url ? (
          <a
            href={source.archived_url}
            target="_blank"
            rel="noreferrer"
            className="text-link relative z-10 mt-1 inline-block text-xs font-medium text-accent"
          >
            Archived copy
          </a>
        ) : null}
      </div>
    </div>
  );
}

export function Citations({ sources, limit = 3 }: { sources: Linked[]; limit?: number }) {
  const unique = sources.filter((source, index) => sources.findIndex((other) => other.url === source.url) === index);
  if (unique.length === 0) return null;
  const shown = unique.slice(0, limit);
  const hidden = unique.slice(limit);

  return (
    <span className="ml-1.5 inline-flex flex-wrap items-center gap-1 align-[0.08em]">
      {shown.map((source, index) => (
        <CitationPill key={source.url} source={source} number={index + 1} />
      ))}
      {hidden.length > 0 ? (
        <span
          title={hidden.map((source) => domainOf(source.url)).join(", ")}
          className="inline-flex h-5 items-center rounded-full border border-line/15 px-1.5 font-mono text-[10px] text-muted"
        >
          +{hidden.length}
        </span>
      ) : null}
    </span>
  );
}

function CitationPill({ source, number }: { source: Linked; number: number }) {
  const peek = usePeek();
  const domain = domainOf(source.url);
  return (
    <>
      <a
        href={source.url}
        target="_blank"
        rel="noreferrer"
        aria-label={`Source ${number}: ${source.title || domain}`}
        {...peek.handlers}
        className="inline-flex h-5 max-w-[10rem] items-center gap-1 rounded-full border border-line/15 bg-card pl-1 pr-1.5 text-[11px] font-medium leading-none text-muted transition-colors duration-200 hover:border-accent hover:text-accent"
      >
        <Favicon url={source.url} favicon={source.favicon} />
        <span className="truncate">{domain}</span>
      </a>
      <Peek source={source} at={peek.at} />
    </>
  );
}

interface PeekPosition {
  left: number;
  top: number;
  above: boolean;
}

function usePeek() {
  const [at, setAt] = useState<PeekPosition | null>(null);

  useEffect(() => {
    if (!at) return;
    const close = () => setAt(null);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [at]);

  function open(event: SyntheticEvent<HTMLElement>) {
    if (!window.matchMedia("(hover: hover)").matches) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const left = Math.min(Math.max(12, rect.left), window.innerWidth - peekWidth - 12);
    const above = rect.bottom + 300 > window.innerHeight && rect.top > 300;
    setAt({ left, top: above ? rect.top - 8 : rect.bottom + 8, above });
  }

  return {
    at,
    handlers: {
      onMouseEnter: open,
      onMouseLeave: () => setAt(null),
      onFocus: open,
      onBlur: () => setAt(null),
    },
  };
}

function Peek({ source, at }: { source: Linked; at: PeekPosition | null }) {
  const mounted = useSyncExternalStore(subscribeNever, isClient, isServer);
  const preview = usePreview(source.url, at !== null);
  if (!mounted || !at) return null;
  const quote = source.quote ? cleanQuote(source.quote) : "";
  const title = source.title || preview?.title || domainOf(source.url);
  const blurb = quote || preview?.description || "";

  return createPortal(
    <motion.div
      role="tooltip"
      initial={{ opacity: 0, y: at.above ? 4 : -4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18, ease: "easeOut" }}
      style={{ left: at.left, top: at.top, width: peekWidth, translateY: at.above ? "-100%" : 0 }}
      className="pointer-events-none fixed z-[60] overflow-hidden rounded-md border border-line/15 bg-card shadow-float"
    >
      {preview?.image || preview === undefined ? (
        <Thumb
          url={source.url}
          favicon={source.favicon}
          preview={preview}
          className="aspect-[1.91/1] w-full border-b border-line/10"
        />
      ) : null}
      <div className="p-3">
        <p className="flex min-w-0 items-center gap-2 text-xs text-muted">
          <SourceMark url={source.url} favicon={source.favicon ?? preview?.icon ?? null} />
          {source.kind ? <span className="label shrink-0 text-muted/80">{sourceKindWords[source.kind]}</span> : null}
        </p>
        <p data-verbatim className="mt-1.5 line-clamp-2 text-[13px] font-medium leading-snug text-ink">
          {title}
        </p>
        {blurb ? (
          <p
            data-verbatim
            className={`mt-1.5 line-clamp-3 text-xs leading-relaxed text-muted ${quote ? "border-l-2 border-line/20 pl-2" : ""}`}
          >
            {blurb}
          </p>
        ) : null}
      </div>
    </motion.div>,
    document.body,
  );
}

function subscribeNever() {
  return () => {};
}

function isClient() {
  return true;
}

function isServer() {
  return false;
}
