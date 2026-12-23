import { Globe, Lock, ShieldCheck, X } from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { StatusBadge } from "./StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type { DiscoveryBudgetInfo, Locale, OutboundServiceNotice } from "../types";

export interface OnlineConsentModalData {
  title?: string;
  onlineNeeded: boolean;
  abstentionReason?: string;
  services: OutboundServiceNotice[];
  neverTransmitted: string[];
  budget?: DiscoveryBudgetInfo;
  expiresInSecs?: number | null;
}

interface OnlineConsentDialogProps {
  data: OnlineConsentModalData | null;
  busy: boolean;
  locale: Locale;
  onCancel: () => void;
  onApprove: () => void;
}

export function OnlineConsentDialog({
  data,
  busy,
  locale,
  onCancel,
  onApprove,
}: OnlineConsentDialogProps) {
  if (!data) return null;
  const t = (k: TranslationKey) => translate(locale, k);

  return (
    <ModalOverlay
      isOpen
      isDismissable={!busy}
      onOpenChange={(open) => {
        if (!open) onCancel();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(15, 23, 42, 0.55)" }}
    >
      <Modal className="w-full max-w-xl max-h-[88vh] overflow-y-auto rounded-2xl border shadow-xl card">
        <Dialog className="outline-none p-6 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Globe className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
              <div>
                <Heading slot="title" className="text-base font-semibold tracking-tight">
                  {data.title ?? t("discover.consentTitle")}
                </Heading>
                <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                  {t("discover.onlineConsentNote")}
                </p>
              </div>
            </div>
            <Button
              aria-label={t("discover.consentClose")}
              isDisabled={busy}
              onPress={onCancel}
              className="focus-ring p-1.5 rounded-lg cursor-pointer interactive-row"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>

          {!data.onlineNeeded ? (
            <div
              className="rounded-xl border p-4 space-y-1.5 text-xs"
              style={{
                backgroundColor: "var(--ok-bg)",
                borderColor: "var(--ok-border)",
                color: "var(--ok-fg)",
              }}
            >
              <div className="font-semibold">{t("discover.consentNoNetworkNeeded")}</div>
              <p>{data.abstentionReason || "Existing local capabilities cover this request."}</p>
            </div>
          ) : (
            <>
              <div className="space-y-2">
                <h3 className="text-xs font-semibold">{t("discover.consentServicesHeading")}</h3>
                <ul className="space-y-2">
                  {data.services.map((svc, idx) => (
                    <li
                      key={`${svc.host}-${svc.category}-${idx}`}
                      className="rounded-lg border p-3 space-y-1.5 text-xs"
                      style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-semibold">{svc.host}</span>
                        <StatusBadge tone="neutral">{svc.category}</StatusBadge>
                      </div>
                      <p style={{ color: "var(--text-secondary)" }}>{svc.purpose}</p>
                      {svc.transmitted_terms.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                            {t("discover.consentTermsLabel")}:
                          </span>
                          {svc.transmitted_terms.map((term) => (
                            <span
                              key={term}
                              className="font-mono text-[11px] px-1.5 py-0.5 rounded border"
                              style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                            >
                              {term}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>

              <div
                className="rounded-lg border p-3.5 space-y-2 text-xs"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <div className="flex items-center gap-1.5 font-semibold">
                  <Lock className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                  <span>{t("discover.consentNeverHeading")}</span>
                </div>
                <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  {data.neverTransmitted.map((item) => (
                    <li key={item}>• {item}</li>
                  ))}
                </ul>
              </div>

              {data.budget && (
                <div
                  className="rounded-lg border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]"
                  style={{ borderColor: "var(--border)", color: "var(--text-muted)" }}
                >
                  <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--text)" }}>
                    <ShieldCheck className="w-3.5 h-3.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                    {t("discover.consentBudgetHeading")}
                  </span>
                  <span className="font-mono">
                    max {data.budget.requests} req · {Math.round(data.budget.response_bytes / 1024)} KiB ·{" "}
                    {data.budget.seconds}s
                  </span>
                </div>
              )}
            </>
          )}

          <div
            className="flex items-center justify-end gap-2 pt-2 border-t"
            style={{ borderColor: "var(--border)" }}
          >
            <Button
              isDisabled={busy}
              onPress={onCancel}
              className="focus-ring px-3.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text)",
              }}
            >
              {t("projects.enrollCancel")}
            </Button>
            {data.onlineNeeded && (
              <Button
                isDisabled={busy}
                onPress={onApprove}
                className="focus-ring px-4 py-1.5 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-fg)",
                }}
              >
                {busy ? t("agents.working") : t("discover.consentApprove")}
              </Button>
            )}
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
