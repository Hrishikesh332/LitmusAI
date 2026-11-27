"use client";

import { motion } from "motion/react";
import { useState } from "react";
import { assetUrl } from "@/lib/api";
import { domainOf } from "@/lib/labels";

interface Linked {
  url: string;
  title: string;
  favicon: string | null;
}

export default function SourceChip({ source, popIn = false }: { source: Linked; popIn?: boolean }) {
  return (
    <motion.a
      href={source.url}
      target="_blank"
      rel="noreferrer"
      title={source.title || source.url}
      initial={popIn ? { opacity: 0, y: 3 } : false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
      className="relative z-10 inline-flex max-w-full items-center text-xs font-medium text-muted transition-colors duration-200 hover:text-accent"
    >
      <SourceMark url={source.url} favicon={source.favicon} />
    </motion.a>
  );
}

export function SourceMark({ url, favicon }: { url: string; favicon: string | null }) {
  const [faviconFailed, setFaviconFailed] = useState(false);
  const domain = domainOf(url);

  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      {favicon && !faviconFailed ? (
        <img
          src={assetUrl(favicon)}
          alt=""
          width={14}
          height={14}
          onError={() => setFaviconFailed(true)}
          className="size-3.5 shrink-0 rounded-[2px]"
        />
      ) : (
        <span
          aria-hidden="true"
          className="grid size-3.5 shrink-0 place-items-center rounded-[2px] border border-line/15 font-mono text-[9px] uppercase text-muted"
        >
          {domain.charAt(0)}
        </span>
      )}
      <span className="truncate">{domain}</span>
    </span>
  );
}
