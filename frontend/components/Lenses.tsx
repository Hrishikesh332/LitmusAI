import { Citations } from "@/components/SourceChip";
import { FlagTag } from "@/components/Tag";
import { lensNames, lensOrder, lensQuestions } from "@/lib/labels";
import type { LensVerdict, Signal } from "@/lib/types";

export default function Lenses({ lenses, signals }: { lenses: LensVerdict[]; signals: ReadonlyMap<string, Signal> }) {
  const ordered = lensOrder
    .map((lens) => lenses.find((item) => item.lens === lens))
    .filter((item): item is LensVerdict => item !== undefined);

  return (
    <ol className="frame grid gap-px bg-line/10 md:grid-cols-2">
      {ordered.map((item) => (
        <li key={item.lens} className="flex flex-col bg-card p-5 sm:p-6">
          <div className="flex items-center justify-between gap-4">
            <p className="text-base font-semibold tracking-[-0.01em]" title={lensQuestions[item.lens]}>
              {lensNames[item.lens]}
            </p>
            <span className="flex shrink-0 items-center gap-3">
              <span className="font-mono text-sm tabular-nums text-muted">
                <span className="sr-only">Score </span>
                {item.score}
              </span>
              <FlagTag flag={item.flag} />
            </span>
          </div>
          <p className="mt-3 text-[15px] leading-relaxed">
            {item.line}
            <Citations sources={item.signal_ids.flatMap((id) => signals.get(id)?.sources ?? [])} />
          </p>
          {item.action ? (
            <div className="mt-auto pt-4">
              <p className="border-t border-line/10 pt-3 text-[13px] leading-relaxed text-muted">
                <span className="label mr-2 text-ink/70">Next</span>
                {item.action}
              </p>
            </div>
          ) : null}
        </li>
      ))}
      {ordered.length % 2 === 1 ? <li aria-hidden="true" className="bg-grid hidden bg-card md:block" /> : null}
    </ol>
  );
}
