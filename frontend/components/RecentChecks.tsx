"use client";

import Link from "next/link";
import { domainOf } from "@/lib/labels";
import { useRecentChecks } from "@/lib/recent";

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

export default function RecentChecks() {
  const recent = useRecentChecks();
  if (recent.length === 0) return null;

  return (
    <div className="mt-10">
      <p className="label text-muted">Your recent checks</p>
      <ul className="mt-3 border-t border-line/10">
        {recent.map((check) => (
          <li key={check.runId} className="border-b border-line/10">
            <Link
              href={`/r/${encodeURIComponent(check.runId)}`}
              className="group flex items-baseline justify-between gap-4 py-2.5"
            >
              <span className="truncate text-sm font-medium text-ink transition-colors duration-200 group-hover:text-accent">
                {domainOf(check.url)}
              </span>
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-muted">
                {dateFormat.format(check.at)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
