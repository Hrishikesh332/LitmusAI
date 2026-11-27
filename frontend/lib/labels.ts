import type {
  AxisName,
  CheckState,
  Decision,
  Flag,
  Importance,
  Label,
  Lens,
  PinState,
  Reason,
  SourceKind,
  Tier,
} from "@/lib/types";

export type Tone = "pending" | "neutral" | "good" | "bad" | "unsure";

export const axisNames: Record<AxisName, string> = {
  real: "Real",
  alive: "Alive",
  trust: "Trustworthy",
};

export const lensOrder: Lens[] = ["product", "reputation", "security", "technology", "business"];

export const lensNames: Record<Lens, string> = {
  product: "Product",
  reputation: "Reputation",
  security: "Security",
  technology: "Technology",
  business: "Business",
};

export const lensQuestions: Record<Lens, string> = {
  product: "Does it exist, and do the features work?",
  reputation: "What do others say, and is the proof real?",
  security: "Is it safe with your data and systems?",
  technology: "Is the stack current for today?",
  business: "Who owns it, and will it last?",
};

export const lensWeights: Record<Lens, number> = {
  product: 25,
  security: 25,
  reputation: 20,
  technology: 15,
  business: 15,
};

export const tierNames: Record<Tier, string> = {
  T0: "Vendor’s own site",
  T1: "Time",
  T2: "Third-party record",
  T3: "Independent people",
};

export const labelDecisions: Record<Label, Decision> = {
  SOLID: "buy",
  CAUTION: "buy_with_care",
  HOLLOW: "dont_buy",
};

export const decisionWords: Record<Decision, string> = {
  buy: "Buy",
  buy_with_care: "Buy with care",
  dont_buy: "Don’t buy",
};

export const decisionColors: Record<Decision, string> = {
  buy: "var(--moss)",
  buy_with_care: "var(--amber)",
  dont_buy: "var(--rust)",
};

export const labelColorWords: Record<Label, string> = {
  SOLID: "Green",
  CAUTION: "Yellow",
  HOLLOW: "Red",
};

export const flagOrder: Flag[] = ["red", "yellow", "green"];

export const flagWords: Record<Flag, string> = {
  green: "Green flag",
  yellow: "Yellow flag",
  red: "Red flag",
};

export const flagGroupWords: Record<Flag, string> = {
  green: "Green flags",
  yellow: "Yellow flags",
  red: "Red flags",
};

export const flagColors: Record<Flag, string> = {
  green: "var(--moss)",
  yellow: "var(--amber)",
  red: "var(--rust)",
};

export function flagOf(reason: Pick<Reason, "flag" | "direction">): Flag {
  if (reason.flag) return reason.flag;
  return reason.direction === 1 ? "green" : "yellow";
}

export const importanceWords: Record<Importance, string> = {
  high: "High",
  medium: "Medium",
  low: "Low",
};

export const pinColors: Record<PinState, string> = {
  looking: "var(--looking)",
  confirmed: "var(--moss)",
  flag: "var(--rust)",
  unverified: "var(--amber)",
};

export const pinWords: Record<PinState, string> = {
  looking: "Checking",
  confirmed: "Confirmed",
  flag: "Flagged",
  unverified: "Unverified",
};

export const sourceKindWords: Record<SourceKind, string> = {
  page: "Page",
  record: "Record",
  archive: "Archive",
  search: "Search",
  probe: "Probe",
};

export const checkGroupWords: Record<string, string> = {
  facts: "Records",
  probe: "Product",
  stack: "Technology",
  verify: "Verification",
};

export const checkWords: Record<CheckState, string> = {
  searching: "Searching",
  reading: "Reading",
  done: "Done",
  confirmed: "Confirmed",
  contradicted: "Contradicted",
  unverified: "Unverified",
  flagged: "Flagged",
  clear: "Clear",
};

export const checkTones: Record<CheckState, Tone> = {
  searching: "pending",
  reading: "pending",
  done: "neutral",
  confirmed: "good",
  clear: "good",
  contradicted: "bad",
  flagged: "bad",
  unverified: "unsure",
};

export const toneColors: Record<Tone, string> = {
  pending: "var(--muted)",
  neutral: "var(--muted)",
  good: "var(--moss)",
  bad: "var(--rust)",
  unsure: "var(--amber)",
};

export function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./i, "");
  } catch {
    return url;
  }
}

export function twoDigits(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatSeconds(seconds: number): string {
  if (seconds < 10) return `${seconds.toFixed(1)}s`;
  const rounded = Math.round(seconds);
  if (rounded < 60) return `${rounded}s`;
  return `${Math.floor(rounded / 60)}m ${String(rounded % 60).padStart(2, "0")}s`;
}

export function cleanQuote(text: string): string {
  return text
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_`#>]/g, "")
    .replace(/\|/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}
