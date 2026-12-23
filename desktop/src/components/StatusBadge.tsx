import type { ReactNode } from "react";

export type BadgeTone = "ok" | "warn" | "err" | "accent" | "neutral";

const TONE_STYLES: Record<BadgeTone, { bg: string; fg: string; border: string }> = {
  ok: { bg: "var(--ok-bg)", fg: "var(--ok-fg)", border: "var(--ok-border)" },
  warn: { bg: "var(--warn-bg)", fg: "var(--warn-fg)", border: "var(--warn-border)" },
  err: { bg: "var(--err-bg)", fg: "var(--err-fg)", border: "var(--err-border)" },
  accent: { bg: "var(--accent-soft)", fg: "var(--accent)", border: "var(--accent-border)" },
  neutral: { bg: "var(--surface-subtle)", fg: "var(--text-secondary)", border: "var(--border)" },
};

export function StatusBadge({
  tone = "neutral",
  children,
}: {
  tone?: BadgeTone;
  children: ReactNode;
}) {
  const palette = TONE_STYLES[tone];
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium border leading-4 whitespace-nowrap"
      style={{
        backgroundColor: palette.bg,
        color: palette.fg,
        borderColor: palette.border,
      }}
    >
      {children}
    </span>
  );
}
