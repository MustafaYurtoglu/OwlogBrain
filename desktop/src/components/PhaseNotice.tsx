import { Info, X } from "lucide-react";
import { Button } from "react-aria-components";

export function PhaseNotice({
  title,
  body,
  onDismiss,
}: {
  title: string;
  body: string;
  onDismiss?: () => void;
}) {
  return (
    <div
      role="status"
      className="rounded-lg border px-4 py-3 flex items-start justify-between gap-3 text-xs"
      style={{
        backgroundColor: "var(--surface-subtle)",
        borderColor: "var(--border-strong)",
        color: "var(--text-secondary)",
      }}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <Info className="w-4 h-4 shrink-0 mt-0.5" style={{ color: "var(--accent)" }} aria-hidden="true" />
        <div className="space-y-0.5">
          <p className="font-medium" style={{ color: "var(--text)" }}>
            {title}
          </p>
          <p className="leading-relaxed">{body}</p>
        </div>
      </div>
      {onDismiss && (
        <Button
          aria-label="Dismiss notice"
          onPress={onDismiss}
          className="focus-ring p-1 rounded-md cursor-pointer shrink-0"
          style={{ color: "var(--text-muted)" }}
        >
          <X className="w-3.5 h-3.5" aria-hidden="true" />
        </Button>
      )}
    </div>
  );
}
