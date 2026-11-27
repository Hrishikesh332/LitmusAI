import type { ReactNode } from "react";
import FlagIcon from "@/components/FlagIcon";
import { flagNames, flagTones, type Tone } from "@/lib/labels";
import type { Flag } from "@/lib/types";

const toneClasses: Record<Tone, string> = {
  good: "border-moss-edge bg-moss-soft text-moss",
  unsure: "border-amber-edge bg-amber-soft text-amber",
  bad: "border-rust-edge bg-rust-soft text-rust",
  neutral: "border-line/15 bg-tint text-ink/75",
  pending: "border-line/10 bg-card text-muted",
};

export default function Tag({ tone, icon, children }: { tone: Tone; icon?: ReactNode; children: ReactNode }) {
  return (
    <span
      className={`inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 font-mono text-[11px] font-medium uppercase leading-none tracking-[0.06em] ${toneClasses[tone]}`}
    >
      {icon}
      {children}
    </span>
  );
}

export function FlagTag({ flag, children }: { flag: Flag; children?: ReactNode }) {
  return (
    <Tag tone={flagTones[flag]} icon={<FlagIcon color="currentColor" className="size-3" />}>
      {children ?? flagNames[flag]}
    </Tag>
  );
}
