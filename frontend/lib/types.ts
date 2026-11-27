export type AxisName = "real" | "alive" | "trust";
export type Lens = "product" | "reputation" | "security" | "technology" | "business";
export type Tier = "T0" | "T1" | "T2" | "T3";
export type SignalStatus = "confirmed" | "contradicted" | "unverified" | "observed";
export type Label = "SOLID" | "CAUTION" | "HOLLOW";
export type PinState = "looking" | "confirmed" | "flag" | "unverified";
export type BoxSource = "vision" | "claude" | "page";
export type SourceKind = "page" | "record" | "archive" | "search" | "probe";
export type RunStatus = "running" | "done" | "failed" | "cancelled";
export type StepState = "waiting" | "running" | "done" | "failed";
export type CheckState =
  "searching" | "reading" | "done" | "confirmed" | "contradicted" | "unverified" | "flagged" | "clear";
export type CheckStep = "facts" | "probe" | "stack" | "comply" | "verify";
export type Importance = "high" | "medium" | "low";
export type HighlightTone = "danger" | "warning" | "good";
export type Flag = "green" | "yellow" | "red";

export interface Finding {
  id: string;
  kind: string;
  label: string;
  observation: string;
  bbox_2d: [number, number, number, number];
  element_id: string | null;
  crop: string | null;
  focus: string | null;
  state: PinState;
  box_by?: BoxSource | null;
}

export interface Source {
  url: string;
  title: string;
  favicon: string | null;
  quote: string;
  archived_url: string | null;
  kind: SourceKind;
  fetched_at: string;
}

export interface Preview {
  url: string;
  title: string;
  description: string;
  image: string | null;
  site: string;
  icon: string | null;
}

export interface Signal {
  id: string;
  statement: string;
  axis: AxisName;
  direction: 1 | -1;
  tier: Tier;
  weight: number;
  status: SignalStatus;
  sources: Source[];
  finding_id: string | null;
  claim_id: string | null;
  lens?: Lens | null;
}

export interface AxisScore {
  score: number;
  line: string;
}

export interface Reason {
  signal_id: string;
  text: string;
  direction: 1 | -1;
  axis: AxisName;
  tier: Tier;
  lens?: Lens | null;
  sources: Source[];
  finding_id: string | null;
  crop: string | null;
  importance: Importance;
  flag?: Flag;
  focus: string | null;
  evidence_shot: string | null;
}

export interface ScoreLine {
  axis: AxisName;
  points: number;
  signal_id: string;
  text: string;
  tier: Tier;
}

export interface Score {
  overall: number;
  real: number;
  alive: number;
  trust: number;
  decision: Flag;
  caps: string[];
  lines: ScoreLine[];
  lenses?: Partial<Record<Lens, number>>;
}

export interface LensVerdict {
  lens: Lens;
  flag: Flag;
  score: number;
  line: string;
  action: string;
  signal_ids: string[];
}

export interface Highlight {
  phrase: string;
  tone: HighlightTone;
}

export interface Verdict {
  url: string;
  company: string;
  product?: string;
  vendor?: string;
  label: Label;
  confidence: number;
  real: AxisScore;
  alive: AxisScore;
  trust: AxisScore;
  summary: string;
  reasoning?: string;
  reasons: Reason[];
  prosecution: string;
  defense: string;
  votes?: Label[];
  provisional?: boolean;
  fact_checked?: boolean;
  corrections?: string[];
  next_steps: string[];
  score: Score | null;
  lenses?: LensVerdict[];
  highlights: Highlight[];
}

export interface Link {
  url: string;
  title: string;
  favicon: string | null;
}

export interface Step {
  id: string;
  label: string;
  state: StepState;
  detail: string;
  seconds: number;
}

export interface Check {
  id: string;
  step: CheckStep;
  title: string;
  state: CheckState;
  axis: AxisName | null;
  lens?: Lens | null;
  queries: string[];
  sources: Link[];
  outcome: string;
}

export interface Ledger {
  tavily_credits: number;
  vendor_requests: number;
  model_calls: number;
  seconds: number;
}

export interface Run {
  id: string;
  url: string;
  status: RunStatus;
  company: string;
  title: string;
  screenshot: string | null;
  mobile_screenshot: string | null;
  page_width: number;
  page_height: number;
  first_impression: string;
  evidence_image: string | null;
  steps: Step[];
  checks: Check[];
  findings: Finding[];
  claims: unknown[];
  signals: Signal[];
  verdict: Verdict | null;
  ledger: Ledger;
  error: string | null;
  created_at: string;
}
