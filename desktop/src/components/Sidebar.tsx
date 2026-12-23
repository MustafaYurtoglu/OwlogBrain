import {
  Bot,
  Brain,
  Compass,
  FolderGit2,
  History,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
} from "lucide-react";
import { Button } from "react-aria-components";
import { BrandMark } from "./BrandMark";
import type { Locale, NavView } from "../types";
import { translate, type TranslationKey } from "../i18n";

interface SidebarProps {
  activeView: NavView;
  onSelectView: (view: NavView) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  engineState: "loading" | "ready" | "error";
  locale: Locale;
}

const PRIMARY_ITEMS: Array<{ id: NavView; labelKey: TranslationKey; icon: typeof FolderGit2 }> = [
  { id: "projects", labelKey: "nav.projects", icon: FolderGit2 },
  { id: "memory", labelKey: "nav.memory", icon: Brain },
  { id: "checkpoints", labelKey: "nav.checkpoints", icon: History },
  { id: "agents", labelKey: "nav.agents", icon: Bot },
  { id: "discover", labelKey: "nav.discover", icon: Compass },
];

export function Sidebar({
  activeView,
  onSelectView,
  collapsed,
  onToggleCollapse,
  engineState,
  locale,
}: SidebarProps) {
  const t = (k: TranslationKey) => translate(locale, k);

  const dotColor =
    engineState === "ready"
      ? "var(--ok-fg)"
      : engineState === "error"
      ? "var(--err-fg)"
      : "var(--warn-fg)";

  const statusText =
    engineState === "ready"
      ? t("engine.connected")
      : engineState === "error"
      ? t("engine.error")
      : t("engine.connecting");

  return (
    <aside
      aria-label={t("nav.main")}
      className="h-full shrink-0 flex flex-col border-r select-none transition-[width] duration-150"
      style={{
        width: collapsed ? 64 : 220,
        backgroundColor: "var(--sidebar-bg)",
        borderColor: "var(--border)",
      }}
    >
      <div className="h-14 px-3 flex items-center justify-between gap-2 border-b" style={{ borderColor: "var(--border)" }}>
        <div className="flex items-center gap-2.5 min-w-0">
          <BrandMark size={26} />
          {!collapsed && (
            <span className="text-[14px] font-semibold tracking-tight truncate">OwlogBrain</span>
          )}
        </div>
        <Button
          aria-label={collapsed ? t("nav.expand") : t("nav.collapse")}
          onPress={onToggleCollapse}
          className="focus-ring p-1.5 rounded-md cursor-pointer interactive-row shrink-0"
          style={{ color: "var(--text-muted)" }}
        >
          {collapsed ? (
            <PanelLeftOpen className="w-4 h-4" aria-hidden="true" />
          ) : (
            <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
          )}
        </Button>
      </div>

      <nav className="flex-1 px-2 py-3 space-y-0.5 overflow-y-auto">
        {PRIMARY_ITEMS.map(({ id, labelKey, icon: Icon }) => {
          const isActive = activeView === id;
          const label = t(labelKey);
          return (
            <Button
              key={id}
              aria-current={isActive ? "page" : undefined}
              aria-label={collapsed ? label : undefined}
              onPress={() => onSelectView(id)}
              className="focus-ring w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer transition-colors"
              style={{
                justifyContent: collapsed ? "center" : "flex-start",
                backgroundColor: isActive ? "var(--surface)" : "transparent",
                color: isActive ? "var(--text)" : "var(--text-secondary)",
                border: isActive ? "1px solid var(--border)" : "1px solid transparent",
                boxShadow: isActive ? "var(--shadow-sm)" : "none",
              }}
            >
              <Icon
                className="w-4 h-4 shrink-0"
                style={{ color: isActive ? "var(--accent)" : "var(--text-muted)" }}
                aria-hidden="true"
              />
              {!collapsed && <span className="truncate">{label}</span>}
            </Button>
          );
        })}
      </nav>

      <div className="px-2 py-3 border-t space-y-1.5" style={{ borderColor: "var(--border)" }}>
        <Button
          aria-current={activeView === "settings" ? "page" : undefined}
          aria-label={collapsed ? t("nav.settings") : undefined}
          onPress={() => onSelectView("settings")}
          className="focus-ring w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer transition-colors"
          style={{
            justifyContent: collapsed ? "center" : "flex-start",
            backgroundColor: activeView === "settings" ? "var(--surface)" : "transparent",
            color: activeView === "settings" ? "var(--text)" : "var(--text-secondary)",
            border: activeView === "settings" ? "1px solid var(--border)" : "1px solid transparent",
          }}
        >
          <Settings
            className="w-4 h-4 shrink-0"
            style={{ color: activeView === "settings" ? "var(--accent)" : "var(--text-muted)" }}
            aria-hidden="true"
          />
          {!collapsed && <span className="truncate">{t("nav.settings")}</span>}
        </Button>

        <Button
          aria-label={statusText}
          onPress={() => onSelectView("settings")}
          className="focus-ring w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-[11px] cursor-pointer interactive-row"
          style={{
            justifyContent: collapsed ? "center" : "flex-start",
            color: "var(--text-muted)",
          }}
        >
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: dotColor }}
            aria-hidden="true"
          />
          {!collapsed && <span className="truncate">{statusText}</span>}
        </Button>
      </div>
    </aside>
  );
}
