import { flagOf, pinColors, pinWords } from "@/lib/labels";
import type { AxisName, Finding, Flag, Importance, Reason, Signal, Source, Tier } from "@/lib/types";

export interface EvidenceView {
  src: string;
  label: string;
  caption: string;
}

export interface EvidenceItem {
  key: string;
  kind: "reason" | "problem" | "pin";
  direction: 1 | -1;
  flag: Flag | null;
  importance: Importance | null;
  axis: AxisName | null;
  tier: Tier | null;
  title: string;
  observation: string;
  note: string;
  state: { word: string; color: string } | null;
  quote: Source | null;
  sources: Source[];
  views: EvidenceView[];
  findingId: string | null;
}

export function hasBox(finding: Finding): boolean {
  const [x1, y1, x2, y2] = finding.bbox_2d;
  return x2 > x1 && y2 > y1;
}

function findingIdOf(reason: Reason, signals: ReadonlyMap<string, Signal>): string | null {
  return reason.finding_id ?? signals.get(reason.signal_id)?.finding_id ?? null;
}

export function walkthroughItems(
  reasons: Reason[],
  findings: ReadonlyMap<string, Finding>,
  signals: ReadonlyMap<string, Signal>,
): EvidenceItem[] {
  const covered = new Set<string>();
  const fromReasons = reasons.map((reason, index) => {
    const findingId = findingIdOf(reason, signals);
    if (findingId) covered.add(findingId);
    return reasonItem(reason, findingId ? findings.get(findingId) : undefined, index);
  });
  const problems = Array.from(findings.values())
    .filter((finding) => finding.state === "flag" && !covered.has(finding.id))
    .map((finding) => findingItem(finding, signals, "problem", ""));
  return [...fromReasons, ...problems];
}

export function pinItems(
  reasons: Reason[],
  findings: ReadonlyMap<string, Finding>,
  signals: ReadonlyMap<string, Signal>,
): EvidenceItem[] {
  return Array.from(findings.values())
    .filter(hasBox)
    .map((finding) => {
      const covering = reasons.find((reason) => findingIdOf(reason, signals) === finding.id);
      return findingItem(finding, signals, "pin", covering?.text ?? "");
    });
}

function reasonItem(reason: Reason, finding: Finding | undefined, index: number): EvidenceItem {
  const focus = reason.focus ?? finding?.focus ?? null;
  const crop = reason.crop ?? finding?.crop ?? null;
  const views: EvidenceView[] = [];
  if (focus) views.push({ src: focus, label: "Their site", caption: "Their site, with the spot boxed" });
  if (reason.evidence_shot) {
    views.push({ src: reason.evidence_shot, label: "The source", caption: "The source page, with the quote boxed" });
  }
  if (!focus && crop) views.push({ src: crop, label: "Their site", caption: "Their site, cropped" });
  return {
    key: `reason-${reason.signal_id}-${index}`,
    kind: "reason",
    direction: reason.direction,
    flag: flagOf(reason),
    importance: reason.importance ?? "medium",
    axis: reason.axis,
    tier: reason.tier,
    title: reason.text,
    observation: finding?.observation ?? "",
    note: "",
    state: null,
    quote: reason.sources.find((source) => source.quote) ?? null,
    sources: reason.sources,
    views,
    findingId: finding?.id ?? null,
  };
}

function findingItem(
  finding: Finding,
  signals: ReadonlyMap<string, Signal>,
  kind: "problem" | "pin",
  note: string,
): EvidenceItem {
  const related = Array.from(signals.values()).filter((signal) => signal.finding_id === finding.id);
  const sources = uniqueSources(related.flatMap((signal) => signal.sources));
  const views: EvidenceView[] = [];
  if (finding.focus)
    views.push({ src: finding.focus, label: "Their site", caption: "Their site, with the spot boxed" });
  else if (finding.crop) views.push({ src: finding.crop, label: "Their site", caption: "Their site, cropped" });
  return {
    key: `${kind}-${finding.id}`,
    kind,
    direction: finding.state === "confirmed" ? 1 : -1,
    flag: null,
    importance: null,
    axis: related[0]?.axis ?? null,
    tier: related[0]?.tier ?? null,
    title: finding.label,
    observation: finding.observation,
    note,
    state: { word: pinWords[finding.state], color: pinColors[finding.state] },
    quote: sources.find((source) => source.quote) ?? null,
    sources,
    views,
    findingId: finding.id,
  };
}

function uniqueSources(sources: Source[]): Source[] {
  const seen = new Set<string>();
  return sources.filter((source) => {
    if (seen.has(source.url)) return false;
    seen.add(source.url);
    return true;
  });
}
