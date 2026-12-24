import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { CheckCircle2, FileText, History, Pencil, Plus, Search, ShieldAlert, Tag, X } from "lucide-react";
import { Button, ToggleButton, ToggleButtonGroup } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import { StatusBadge } from "../components/StatusBadge";
import { localizeMemoryScope, localizeMemoryType, translate, type TranslationKey } from "../i18n";

const MemoryDialog = lazy(() =>
  import("../components/MemoryDialog").then((m) => ({ default: m.MemoryDialog }))
);
import type {
  Locale,
  MemoryListResult,
  MemoryRecallResult,
  MemoryRecordItem,
  MemorySaveResult,
  ProjectSummary,
} from "../types";

type TrustFilter = "all" | "confirmed" | "observed";

interface MemoryViewProps {
  activeProject: ProjectSummary | null;
  locale: Locale;
  onDataChanged?: () => Promise<void>;
}

function collectPreviousVersions(
  record: MemoryRecordItem | null,
  supersededPool: MemoryRecordItem[]
): MemoryRecordItem[] {
  if (!record || !record.supersedes || record.supersedes.length === 0) return [];
  const byId = new Map(supersededPool.map((item) => [item.id, item]));
  const chain: MemoryRecordItem[] = [];
  const visited = new Set<string>([record.id]);
  const queue = [...record.supersedes];
  while (queue.length > 0) {
    const nextId = queue.shift();
    if (!nextId || visited.has(nextId)) continue;
    visited.add(nextId);
    const found = byId.get(nextId);
    if (found) {
      chain.push(found);
      if (found.supersedes) queue.push(...found.supersedes);
    }
  }
  return chain;
}

export function MemoryView({ activeProject, locale, onDataChanged }: MemoryViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [query, setQuery] = useState("");
  const [trustFilter, setTrustFilter] = useState<TrustFilter>("all");
  const [includeGlobal, setIncludeGlobal] = useState(false);
  const [listResult, setListResult] = useState<MemoryListResult | null>(null);
  const [recallResult, setRecallResult] = useState<MemoryRecallResult | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingRecord, setEditingRecord] = useState<MemoryRecordItem | null>(null);

  const loadList = useCallback(
    async (selectId?: string) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const data = await invoke<MemoryListResult>("list_memories", {
          projectPath: activeProject?.exists ? activeProject.primary_path : null,
          includeGlobal,
          includeObserved: true,
          includeSuperseded: true,
        });
        setListResult(data);
        setSelectedId((prev) => {
          if (selectId && data.records.some((r) => r.id === selectId)) return selectId;
          return prev && data.records.some((r) => r.id === prev) ? prev : data.records[0]?.id ?? null;
        });
      } catch (err) {
        const msg =
          typeof err === "object" && err && "message" in err
            ? String((err as { message: unknown }).message)
            : String(err);
        setErrorMsg(msg);
      } finally {
        setLoading(false);
      }
    },
    [activeProject, includeGlobal]
  );

  useEffect(() => {
    setRecallResult(null);
    setQuery("");
    void loadList();
  }, [loadList]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setRecallResult(null);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await invoke<MemoryRecallResult>("recall_memories", {
        projectPath: activeProject?.exists ? activeProject.primary_path : null,
        query: trimmed,
        includeGlobal,
        includeObserved: trustFilter !== "confirmed",
      });
      setRecallResult(res);
      if (res.included_ids.length > 0) {
        setSelectedId(res.included_ids[0]);
      }
    } catch (err) {
      const msg =
        typeof err === "object" && err && "message" in err
          ? String((err as { message: unknown }).message)
          : String(err);
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleMemorySaved = async (result: MemorySaveResult) => {
    if (result.scope === "global" && !includeGlobal) {
      setIncludeGlobal(true);
    }
    setRecallResult(null);
    const msg =
      result.status === "dedup"
        ? t("memory.dedupSuccess")
        : result.status === "superseded"
          ? t("memory.updatedSuccess")
          : t("memory.savedSuccess");
    setSuccessMsg(msg);
    await loadList(result.record_id);
    if (onDataChanged) await onDataChanged();
  };

  const filteredRecords = useMemo<MemoryRecordItem[]>(() => {
    const all = listResult?.records ?? [];
    const byTrust = all.filter((rec) => {
      if (trustFilter === "confirmed") return rec.trust === "confirmed";
      if (trustFilter === "observed") return rec.trust !== "confirmed";
      return true;
    });
    if (recallResult) {
      const ids = new Set(recallResult.included_ids);
      return byTrust.filter((rec) => ids.has(rec.id));
    }
    return byTrust;
  }, [listResult, trustFilter, recallResult]);

  const activeRecord = useMemo(
    () => filteredRecords.find((r) => r.id === selectedId) ?? filteredRecords[0] ?? null,
    [filteredRecords, selectedId]
  );

  const previousVersions = useMemo(
    () => collectPreviousVersions(activeRecord, listResult?.superseded_records ?? []),
    [activeRecord, listResult]
  );

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("memory.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("memory.subtitle")}
          </p>
        </div>
        <Button
          onPress={() => {
            setEditingRecord(null);
            setSuccessMsg(null);
            setDialogOpen(true);
          }}
          className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer"
          style={{
            backgroundColor: "var(--primary)",
            color: "var(--primary-fg)",
          }}
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          {t("memory.newNote")}
        </Button>
      </div>

      {successMsg && (
        <div
          role="status"
          className="rounded-xl border px-4 py-2.5 flex items-center justify-between gap-3 text-xs"
          style={{
            backgroundColor: "var(--ok-bg)",
            borderColor: "var(--ok-border)",
            color: "var(--ok-fg)",
          }}
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{successMsg}</span>
          </div>
          <Button
            aria-label={t("projects.enrollClose")}
            onPress={() => setSuccessMsg(null)}
            className="focus-ring p-1 rounded cursor-pointer"
          >
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </Button>
        </div>
      )}

      <form onSubmit={handleSearch} className="flex flex-wrap items-center gap-2.5" role="search">
        <div
          className="flex-1 min-w-[240px] flex items-center gap-2 px-3 py-2 rounded-lg border"
          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
        >
          <Search className="w-4 h-4 shrink-0" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
          <input
            type="text"
            role="searchbox"
            aria-label={t("memory.searchPlaceholder")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("memory.searchPlaceholder")}
            className="w-full bg-transparent text-[13px] outline-none"
            style={{ color: "var(--text)" }}
          />
          {query && (
            <Button
              aria-label={t("memory.clearSearch")}
              onPress={() => {
                setQuery("");
                setRecallResult(null);
              }}
              className="focus-ring p-0.5 rounded cursor-pointer"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </Button>
          )}
        </div>
        <Button
          type="submit"
          isDisabled={loading}
          className="focus-ring px-4 py-2 rounded-lg text-[13px] font-medium cursor-pointer"
          style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
        >
          {t("memory.searchAction")}
        </Button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <ToggleButtonGroup
          aria-label="Filter memory provenance"
          selectionMode="single"
          disallowEmptySelection
          selectedKeys={[trustFilter]}
          onSelectionChange={(keys) => {
            const val = Array.from(keys)[0];
            if (val === "all" || val === "confirmed" || val === "observed") {
              setTrustFilter(val);
            }
          }}
          className="inline-flex rounded-lg p-0.5 border"
          style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
        >
          {(
            [
              ["all", t("memory.filterAll")],
              ["confirmed", t("memory.filterConfirmed")],
              ["observed", t("memory.filterObserved")],
            ] as const
          ).map(([id, label]) => (
            <ToggleButton
              key={id}
              id={id}
              className="focus-ring px-3 py-1 text-xs font-medium rounded-md cursor-pointer"
              style={({ isSelected }) => ({
                backgroundColor: isSelected ? "var(--surface)" : "transparent",
                color: isSelected ? "var(--text)" : "var(--text-muted)",
              })}
            >
              {label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>

        <ToggleButton
          isSelected={includeGlobal}
          onChange={setIncludeGlobal}
          className="focus-ring px-3 py-1.5 text-xs font-medium rounded-lg border cursor-pointer"
          style={({ isSelected }) => ({
            backgroundColor: isSelected ? "var(--accent-soft)" : "var(--surface)",
            borderColor: isSelected ? "var(--accent-border)" : "var(--border)",
            color: isSelected ? "var(--accent)" : "var(--text-secondary)",
          })}
        >
          {t("memory.includeGlobal")}
        </ToggleButton>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border px-4 py-3 text-xs"
          style={{ backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-fg)" }}
        >
          {errorMsg}
        </div>
      )}

      {recallResult && (
        <div
          className="rounded-lg border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
          style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
        >
          <span>
            {t("memory.recallHeading")}: <strong>{recallResult.records}</strong> ({localizeMemoryScope(locale, recallResult.scope)})
          </span>
          {recallResult.verified_files.length > 0 && (
            <span className="font-mono text-[11px] break-all" style={{ color: "var(--text-muted)" }}>
              {t("memory.verifyFirst")}: {recallResult.verified_files.join(", ")}
            </span>
          )}
        </div>
      )}

      {filteredRecords.length === 0 ? (
        <section className="card rounded-xl p-8 text-center space-y-2.5">
          <div className="flex justify-center">
            <BrandMark size={40} />
          </div>
          <h2 className="text-sm font-semibold">{t("memory.emptyTitle")}</h2>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            {t("memory.emptyBody")}
          </p>
        </section>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <ul aria-label={t("memory.title")} className="lg:col-span-5 card rounded-xl overflow-hidden">
            {filteredRecords.map((rec, idx) => {
              const isSelected = activeRecord?.id === rec.id;
              return (
                <li
                  key={rec.id}
                  className={idx > 0 ? "border-t" : ""}
                  style={{ borderColor: "var(--border)" }}
                >
                  <Button
                    onPress={() => setSelectedId(rec.id)}
                    aria-pressed={isSelected}
                    className="focus-ring w-full text-left px-4 py-3 cursor-pointer interactive-row block"
                    style={{
                      backgroundColor: isSelected ? "var(--surface-subtle)" : "transparent",
                    }}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[13px] font-medium leading-snug">{rec.title}</span>
                      <StatusBadge tone={rec.trust === "confirmed" ? "ok" : "warn"}>
                        {rec.trust === "confirmed" ? t("memory.confirmedBadge") : t("memory.observedBadge")}
                      </StatusBadge>
                    </div>
                    <div
                      className="mt-1.5 flex items-center gap-2 text-[11px]"
                      style={{ color: "var(--text-muted)" }}
                    >
                      <span>{localizeMemoryType(locale, rec.type)}</span>
                      <span>·</span>
                      <span>{rec.updated.slice(0, 10)}</span>
                      {rec.scope === "global" && (
                        <>
                          <span>·</span>
                          <span>{t("memory.globalBadge")}</span>
                        </>
                      )}
                    </div>
                  </Button>
                </li>
              );
            })}
          </ul>

          <section
            aria-label="Selected memory details"
            className="lg:col-span-7 card rounded-xl p-5 space-y-4"
          >
            {!activeRecord ? (
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                {t("memory.selectDetail")}
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <h2 className="text-base font-semibold tracking-tight">{activeRecord.title}</h2>
                    <p className="text-[11px] font-mono break-all" style={{ color: "var(--text-muted)" }}>
                      {activeRecord.id} · {localizeMemoryType(locale, activeRecord.type)} · {activeRecord.updated}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <StatusBadge tone={activeRecord.trust === "confirmed" ? "ok" : "warn"}>
                      {activeRecord.trust === "confirmed"
                        ? t("memory.confirmedBadge")
                        : t("memory.observedBadge")}
                    </StatusBadge>
                    {activeRecord.scope === "global" && (
                      <StatusBadge tone="neutral">{t("memory.globalBadge")}</StatusBadge>
                    )}
                    <Button
                      onPress={() => {
                        setEditingRecord(activeRecord);
                        setSuccessMsg(null);
                        setDialogOpen(true);
                      }}
                      className="focus-ring inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                      style={{
                        backgroundColor: "var(--surface)",
                        borderColor: "var(--border)",
                        color: "var(--text)",
                      }}
                    >
                      <Pencil className="w-3 h-3" aria-hidden="true" />
                      {t("memory.updateNote")}
                    </Button>
                  </div>
                </div>

                <div
                  className="rounded-lg border px-3 py-2 flex items-center gap-2 text-[11px]"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border)",
                    color: "var(--text-muted)",
                  }}
                >
                  <ShieldAlert className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
                  <span>{t("memory.untrustedBanner")}</span>
                </div>

                <div
                  className="text-[13px] leading-relaxed whitespace-pre-wrap"
                  style={{ color: "var(--text)" }}
                >
                  {activeRecord.body}
                </div>

                {activeRecord.files.length > 0 && (
                  <div className="pt-3 border-t space-y-1.5" style={{ borderColor: "var(--border)" }}>
                    <h3 className="text-[11px] font-medium uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                      {t("memory.filesHeading")}
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {activeRecord.files.map((file) => (
                        <span
                          key={file}
                          className="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-mono"
                          style={{
                            backgroundColor: "var(--surface-subtle)",
                            borderColor: "var(--border)",
                            color: "var(--text-secondary)",
                          }}
                        >
                          <FileText className="w-3 h-3" aria-hidden="true" />
                          {file}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {activeRecord.tags.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <Tag className="w-3 h-3" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
                    {activeRecord.tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded-full px-2 py-0.5 text-[11px]"
                        style={{ backgroundColor: "var(--surface-subtle)", color: "var(--text-muted)" }}
                      >
                        #{tag}
                      </span>
                    ))}
                  </div>
                )}

                {previousVersions.length > 0 && (
                  <details
                    className="pt-3 border-t text-xs"
                    style={{ borderColor: "var(--border)" }}
                  >
                    <summary className="focus-ring cursor-pointer font-medium inline-flex items-center gap-1.5 rounded">
                      <History className="w-3.5 h-3.5" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
                      <span>
                        {t("memory.previousVersions")} ({previousVersions.length})
                      </span>
                    </summary>
                    <div className="mt-3 space-y-2.5">
                      {previousVersions.map((old) => (
                        <div
                          key={old.id}
                          className="rounded-lg border p-3 space-y-1.5"
                          style={{
                            backgroundColor: "var(--surface-subtle)",
                            borderColor: "var(--border)",
                          }}
                        >
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="font-medium">{old.title}</span>
                            <div className="flex items-center gap-1.5">
                              <StatusBadge tone="neutral">{t("memory.supersededBadge")}</StatusBadge>
                              <StatusBadge tone={old.trust === "confirmed" ? "ok" : "warn"}>
                                {old.trust === "confirmed" ? t("memory.confirmedBadge") : t("memory.observedBadge")}
                              </StatusBadge>
                            </div>
                          </div>
                          <p className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                            {old.id} · {old.valid_to ?? old.updated}
                          </p>
                          <p className="whitespace-pre-wrap text-[12px]" style={{ color: "var(--text-secondary)" }}>
                            {old.body}
                          </p>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
              </>
            )}
          </section>
        </div>
      )}

      {dialogOpen && (
        <Suspense fallback={null}>
          <MemoryDialog
            isOpen={dialogOpen}
            activeProject={activeProject}
            editingRecord={editingRecord}
            locale={locale}
            onClose={() => setDialogOpen(false)}
            onSaved={handleMemorySaved}
          />
        </Suspense>
      )}
    </div>
  );
}
