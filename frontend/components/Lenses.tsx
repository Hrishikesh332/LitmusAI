import Marked from "@/components/Marked";
import { flagColors, flagWords, lensNames, lensOrder, lensQuestions, lensWeights } from "@/lib/labels";
import type { Highlight, LensVerdict } from "@/lib/types";

export default function Lenses({ lenses, highlights }: { lenses: LensVerdict[]; highlights: Highlight[] }) {
  const ordered = lensOrder
    .map((lens) => lenses.find((item) => item.lens === lens))
    .filter((item): item is LensVerdict => item !== undefined);

  return (
    <ol className="divide-y divide-line/10">
      {ordered.map((item) => (
        <li
          key={item.lens}
          className="grid gap-x-6 gap-y-2 py-4 first:pt-0 last:pb-0 sm:grid-cols-[11rem_minmax(0,1fr)]"
        >
          <div>
            <p className="flex items-center gap-2 text-sm font-medium">
              <span
                aria-hidden="true"
                className="size-2 shrink-0 rounded-full"
                style={{ background: flagColors[item.flag] }}
              />
              {lensNames[item.lens]}
              <span className="sr-only">{flagWords[item.flag]}</span>
            </p>
            <p className="mt-1 text-[12px] leading-snug text-muted">{lensQuestions[item.lens]}</p>
            <p className="mt-1.5 font-mono text-[11px] tabular-nums text-muted">
              <span className="text-ink">{item.score}</span>/100 · weight {lensWeights[item.lens]}%
            </p>
          </div>
          <div className="min-w-0 text-[14px] leading-relaxed">
            <p>
              <Marked text={item.line} highlights={highlights} />
            </p>
            {item.action ? (
              <p className="mt-1.5 text-ink/80">
                <span className="label mr-2 text-accent">Do</span>
                {item.action}
              </p>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  );
}
