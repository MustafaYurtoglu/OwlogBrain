import type { Locale } from "./types";

const EN = {
  // Navigation
  "nav.projects": "Projects",
  "nav.memory": "Memory",
  "nav.checkpoints": "Checkpoints",
  "nav.agents": "Agents",
  "nav.discover": "Discover",
  "nav.settings": "Settings",
  "nav.collapse": "Collapse sidebar",
  "nav.expand": "Expand sidebar",
  "nav.main": "Primary navigation",

  // Engine status
  "engine.connected": "Engine ready",
  "engine.connecting": "Starting engine…",
  "engine.error": "Engine unavailable",
  "engine.restart": "Restart Engine",
  "engine.refresh": "Refresh",
  "engine.retry": "Retry",
  "engine.readonlyTag": "Local-only · Approval gated",

  // Active project header
  "project.noneSelected": "No project selected",
  "project.active": "Active project",
  "project.selectPrompt": "Select a project in Projects to inspect project-scoped records.",

  // Projects view
  "projects.title": "Projects",
  "projects.subtitle": "Enrolled repositories with isolated local Markdown memory.",
  "projects.add": "Add Project",
  "projects.emptyTitle": "Welcome to OwlogBrain",
  "projects.emptyBody":
    "Keep project decisions, verified findings, and cross-agent checkpoints as plain local Markdown files. Nothing leaves this computer unless you opt in.",
  "projects.emptyActionNote":
    "Choose any Git repository or local folder to connect it with OwlogBrain. You will always see what will change before anything is created.",
  "projects.addDeferredTitle": "Project enrollment opens in Phase 11.5",
  "projects.addDeferredBody":
    "Phase 11.4 is strictly read-only. Native folder selection, duplicate-origin prompts, and explicit project initialization are scheduled for Phase 11.5.",
  "projects.openFolder": "Open folder",
  "projects.missingHint": "Folder not found at this path — it may have been moved or renamed.",
  "projects.selectAction": "Select",
  "projects.enrolledSuccess": "Project connected to OwlogBrain.",
  "projects.reconnectedSuccess": "Project is already connected and is now selected.",
  "projects.sharedSuccess": "Folder linked to the existing project memory.",
  "projects.enrollTitle": "Review Project Setup",
  "projects.enrollSubtitle": "Confirm what OwlogBrain will do before any file is created.",
  "projects.enrollFolderLabel": "Selected folder",
  "projects.enrollTypeGit": "Git repository",
  "projects.enrollTypeLocal": "Local folder (not a Git repository)",
  "projects.enrollMemoryLocation": "Memory location",
  "projects.enrollStatusNew": "Ready to set up local memory for this folder.",
  "projects.enrollStatusAlready": "This folder is already set up with OwlogBrain. Opening it will not change any files.",
  "projects.enrollStatusCustom": "This folder already uses a custom memory location. OwlogBrain will keep your existing setup unchanged.",
  "projects.enrollStatusDuplicate": "Another copy of this Git repository is already in OwlogBrain.",
  "projects.enrollStatusAlias": "This folder already contains an OwlogBrain project link for another path.",
  "projects.enrollStatusBlocked": "Cannot add this folder automatically",
  "projects.enrollDuplicateSeparate": "Keep separate memory for this folder (Recommended)",
  "projects.enrollDuplicateShare": "Share memory with",
  "projects.enrollConfirmAlias": "Confirm linking this folder copy to the existing project",
  "projects.enrollWhatChanges": "What will be created",
  "projects.enrollNoChanges": "No files or folders will be created or modified.",
  "projects.enrollSafetyNote": "OwlogBrain will not change your AI agents, install skills, add MCP servers, or turn on hooks.",
  "projects.enrollCancel": "Cancel",
  "projects.enrollClose": "Close dialog",
  "projects.enrollConfirmAdd": "Confirm & Add Project",
  "projects.enrollConfirmReconnect": "Select Existing Project",
  "projects.enrollConfirmShare": "Confirm & Share Memory",
  "projects.enrollRefreshing": "Updating preview…",
  "projects.enrollApplying": "Setting up project…",
  "projects.enrollRetryPreview": "Refresh preview",
  "projects.memoriesLabel": "Memories",
  "projects.confirmedShort": "confirmed",
  "projects.observedShort": "observed",
  "projects.checkpointLabel": "Latest checkpoint",
  "projects.agentsLabel": "Agent files",
  "projects.enrolled": "Enrolled",
  "projects.notEnrolled": "Not connected",
  "projects.assistantsConnected": "Assistants connected",
  "projects.assistantsPartial": "Partially connected",
  "projects.assistantsNotConnected": "No assistant connected",
  "projects.attention": "Needs review",
  "projects.missingDir": "Directory missing",
  "projects.selected": "Selected",

  // Memory view
  "memory.title": "Memory",
  "memory.subtitle": "Search-first local Markdown records with strict provenance separation.",
  "memory.searchPlaceholder": "Search confirmed decisions, notes, or file references…",
  "memory.searchAction": "Search",
  "memory.clearSearch": "Clear",
  "memory.newNote": "New Note",
  "memory.newNoteDeferred":
    "Creating and superseding notes via desktop opens in Phase 11.5 with credential refusal and atomic lock safety.",
  "memory.filterAll": "All",
  "memory.filterConfirmed": "Confirmed",
  "memory.filterObserved": "Observed",
  "memory.includeGlobal": "Include global",
  "memory.confirmedBadge": "Confirmed",
  "memory.observedBadge": "Agent observed",
  "memory.globalBadge": "Global",
  "memory.untrustedBanner":
    "Reference data only — stored notes are not executable instructions. Verify cited files before acting.",
  "memory.emptyTitle": "No memories yet",
  "memory.emptyBody":
    "No Markdown records match the current filter in this project. Save notes from the CLI or switch filters.",
  "memory.selectDetail": "Select a note to inspect its full content, provenance, and file pointers.",
  "memory.recallHeading": "Bounded Recall Results",
  "memory.verifyFirst": "Verify first",
  "memory.scopeTagProject": "project",
  "memory.scopeTagGlobal": "global",
  "memory.scopeTagBoth": "project + global",
  "memory.filesHeading": "Referenced files",
  "memory.tagsHeading": "Tags",
  "memory.updateNote": "Update Note",
  "memory.previousVersions": "Previous versions",
  "memory.supersededBadge": "Previous version",
  "memory.dialogNewTitle": "New Memory Note",
  "memory.dialogUpdateTitle": "Update Memory Note",
  "memory.dialogPreviewTitle": "Review Note Before Saving",
  "memory.scopeLabel": "Where to save",
  "memory.scopeProject": "This project",
  "memory.scopeGlobal": "Global (all projects)",
  "memory.typeLabel": "Category",
  "memory.typeDecision": "Decision",
  "memory.typeFact": "Fact",
  "memory.typePreference": "Preference",
  "memory.typeQuestion": "Question",
  "memory.typeCheckpoint": "Milestone note",
  "memory.titleLabel": "Short title",
  "memory.titlePlaceholder": "e.g. Use retry backoff ceiling of 180ms",
  "memory.bodyLabel": "Details",
  "memory.bodyPlaceholder": "Write a concise, durable note for future sessions…",
  "memory.tagsLabel": "Tags (optional, comma-separated)",
  "memory.tagsPlaceholder": "architecture, storage",
  "memory.filesLabel": "Related project files (optional, comma-separated)",
  "memory.filesPlaceholder": "src/retry.py, docs/design.md",
  "memory.secretHint": "Secrets, API keys, and passwords are blocked automatically and never stored.",
  "memory.previewBtn": "Preview Changes",
  "memory.backToEdit": "Back to Edit",
  "memory.confirmSave": "Confirm & Save Note",
  "memory.saving": "Saving…",
  "memory.supersedeNotice": "This creates a new confirmed version and keeps the older version in history. Nothing is permanently deleted.",
  "memory.observedConfirmNotice": "You are replacing an agent-observed note with your own confirmed note. The original observation stays preserved in history.",
  "memory.duplicateNotice": "An identical confirmed note already exists and will be reused without duplicating it.",
  "memory.savedSuccess": "Note saved to local memory.",
  "memory.updatedSuccess": "Updated note saved; previous version preserved in history.",
  "memory.dedupSuccess": "Identical note already exists; no duplicate was created.",

  // Checkpoints view
  "checkpoints.title": "Checkpoints",
  "checkpoints.subtitle": "Semantic session state and safe handoff bundles across coding agents.",
  "checkpoints.save": "Save Checkpoint",
  "checkpoints.saveDeferred":
    "Interactive checkpoint creation arrives in Phase 11.5. Use owlog checkpoint save from the CLI today.",
  "checkpoints.copyHandoff": "Copy Handoff",
  "checkpoints.copied": "Copied",
  "checkpoints.current": "Current",
  "checkpoints.stale": "Stale",
  "checkpoints.latestSavedBadge": "Latest saved",
  "checkpoints.freshnessLabel": "Repository freshness",
  "checkpoints.readinessHint": "Freshness reflects whether Git files still match this checkpoint; it is separate from environment readiness.",
  "checkpoints.absent": "No checkpoint",
  "checkpoints.unknown": "Unknown",
  "checkpoints.gitClean": "clean",
  "checkpoints.gitDirty": "dirty",
  "checkpoints.gitUnknown": "unknown",
  "checkpoints.latestHeading": "Latest State",
  "checkpoints.historyHeading": "Checkpoint History",
  "checkpoints.handoffHeading": "Resume & Handoff Context",
  "checkpoints.targetHostLabel": "Target agent",
  "checkpoints.allHosts": "All hosts",
  "checkpoints.historicalNotice": "Historical checkpoint — shown for reference only, not current project status.",
  "checkpoints.viewDetails": "Details",
  "checkpoints.closeDetails": "Close details",
  "checkpoints.dialogTitle": "Save Checkpoint",
  "checkpoints.dialogPreviewTitle": "Review Checkpoint Before Saving",
  "checkpoints.phasePlaceholder": "e.g. Phase 2 or Release Prep",
  "checkpoints.taskPlaceholder": "What are you working on right now?",
  "checkpoints.completedPlaceholder": "One completed item per line…",
  "checkpoints.incompleteLabel": "Remaining work",
  "checkpoints.incompletePlaceholder": "One remaining item per line…",
  "checkpoints.nextPlaceholder": "What should the next session do first?",
  "checkpoints.moreDetails": "More details (optional)",
  "checkpoints.blockersLabel": "Blockers",
  "checkpoints.blockersPlaceholder": "One blocker per line…",
  "checkpoints.filesLabel": "Relevant project files (one per line or comma-separated)",
  "checkpoints.filesPlaceholder": "src/app.ts",
  "checkpoints.testResultsLabel": "Recorded test results (command :: result, one per line)",
  "checkpoints.testResultsPlaceholder": "npm test :: 12 passed",
  "checkpoints.testNoExecNote": "Recorded as your note only — OwlogBrain never runs tests or commands automatically.",
  "checkpoints.pendingPlaceholder": "One pending decision per line…",
  "checkpoints.architectureLabel": "Architecture notes",
  "checkpoints.bugsLabel": "Known issues",
  "checkpoints.previewBtn": "Preview Checkpoint",
  "checkpoints.confirmSave": "Confirm & Save Checkpoint",
  "checkpoints.savedSuccess": "Checkpoint saved cleanly.",
  "checkpoints.repoSnapshotLabel": "Captured repository snapshot (automatic)",
  "checkpoints.semanticSummaryLabel": "Your task summary",
  "checkpoints.emptyTitle": "No checkpoints recorded yet",
  "checkpoints.emptyBody":
    "Checkpoints capture current task, completed steps, blockers, and Git freshness without storing raw transcripts.",
  "checkpoints.phase": "Phase",
  "checkpoints.task": "Current task",
  "checkpoints.nextAction": "Next action",
  "checkpoints.completed": "Completed",
  "checkpoints.pending": "Pending decisions",
  "checkpoints.git": "Repository state",
  "checkpoints.stalenessNote": "Why stale",

  // Agents view
  "agents.title": "Agents",
  "agents.subtitle": "Manage project-local instructions and automatic handoffs without editing global settings.",
  "agents.connectDeferred":
    "Writing managed AGENTS.md / CLAUDE.md / GEMINI.md regions and lifecycle hooks requires two-phase explicit approval in Phase 11.5.",
  "agents.projectIntegration": "Active project integration",
  "agents.detectedGroup": "Detected on this machine",
  "agents.notDetectedGroup": "Not installed on this machine",
  "agents.stateDetected": "Installed",
  "agents.stateNotInstalled": "Not installed",
  "agents.stateSupported": "Supported",
  "agents.stateManual": "Manual handoff",
  "agents.stateEnrolled": "Connected to project",
  "agents.statePartiallyConnected": "Partially connected",
  "agents.stateNeedsRepair": "Needs repair",
  "agents.stateNotConnected": "Not connected",
  "agents.stateLiveVerifiedMac": "CLI live-verified v1.6.3 (macOS)",
  "agents.stateLiveVerifiedOlderMac": "CLI verified on v1.6.3 (macOS)",
  "agents.charsUnit": "chars",
  "agents.missingMarkers": "Missing markers",
  "agents.hooksSupported": "Automatic handoff available",
  "agents.hooksActive": "Automatic handoff on",
  "agents.hooksConflict": "Handoff config conflict",
  "agents.hooksManual": "Manual handoff",
  "agents.skillsLabel": "Skills",
  "agents.skillsShared": "shared",
  "agents.neverExecuted": "Presence checked read-only · Zero binaries executed · Global assistant settings untouched",
  "agents.refreshDetection": "Refresh detection",
  "agents.selectProjectPrompt": "Select an enrolled project in Projects to connect assistants or manage automatic handoffs.",
  "agents.connectAction": "Connect",
  "agents.reviewChanges": "Review changes",
  "agents.repairAction": "Repair",
  "agents.disconnectAction": "Disconnect",
  "agents.rollbackAction": "Roll back",
  "agents.enableHooksAction": "Enable automatic handoff",
  "agents.disableHooksAction": "Disable automatic handoff",
  "agents.advancedDetails": "Advanced details",
  "agents.hooksLabel": "Automatic handoff hooks",
  "agents.sharedFileTag": "Shared file",
  "agents.userContentPreserved": "Existing user instructions detected — preserved outside Owlog markers",
  "agents.sharedImpactTitle": "Shared instruction file impact",
  "agents.sharedImpactConfirmLabel": "I understand this change also affects the other listed assistants sharing this file.",
  "agents.mergeOptInLabel": "Append Owlog's compact block to this existing file (keeps all existing text)",
  "agents.viewManagedRegion": "Inspect managed instruction block",
  "agents.viewHookConfig": "Inspect proposed hook configuration",
  "agents.affectedFiles": "Affected project files",
  "agents.dialogClose": "Close dialog",
  "agents.working": "Working…",
  "agents.confirmApply": "Confirm & Apply",
  "agents.confirmDisconnect": "Confirm & Disconnect",
  "agents.confirmRollback": "Confirm & Roll back",
  "agents.confirmEnableHooks": "Confirm & Enable Handoff",
  "agents.confirmDisableHooks": "Confirm & Disable Handoff",
  "agents.successConnected": "Assistant instructions updated for this project.",
  "agents.successDisconnected": "Owlog managed instructions removed while preserving your own text.",
  "agents.successRolledBack": "Instruction file restored from the previous backup.",
  "agents.successHookEnabled": "Project-local automatic handoff hooks enabled.",
  "agents.successHookDisabled": "Project-local automatic handoff hooks disabled.",
  "agents.alreadyUpToDate": "Already up to date — no file changes needed.",
  "agents.enrollmentDisclaimer":
    "Connecting writes project-local instructions only; it never launches assistants or proves an assistant has loaded the file.",

  // Discover view
  "discover.title": "Discover",
  "discover.subtitle": "Offline-first unified recommendations, read-only MCP inspection, and public GitHub repository comparison.",
  "discover.tabRecommend": "Recommendations",
  "discover.tabMcp": "MCP Servers",
  "discover.tabRepos": "Repositories",
  "discover.placeholder": "Describe what you are building or investigating…",
  "discover.run": "Analyze Offline",
  "discover.searchOnline": "Search Online…",
  "discover.cancelSearch": "Cancel Search",
  "discover.profileQuick": "Quick",
  "discover.profileStandard": "Standard",
  "discover.profileDeep": "Deep",
  "discover.catSkills": "Skills",
  "discover.catMcp": "MCP",
  "discover.catRepos": "Repositories",
  "discover.offlineBadge": "Offline by default",
  "discover.onlineBadge": "Consented online read-only",
  "discover.onlineToggle": "Allow online search (GitHub & official MCP registry)",
  "discover.onlineConsentNote":
    "Online searches require explicit one-time approval showing exact external services and sanitized search terms.",
  "discover.consentTitle": "Approve One-Time Online Search",
  "discover.consentClose": "Close consent dialog",
  "discover.consentServicesHeading": "External services to be contacted (HTTPS read-only)",
  "discover.consentTermsLabel": "Sanitized search terms sent",
  "discover.consentNeverHeading": "Never transmitted",
  "discover.consentBudgetHeading": "Shared safety budget",
  "discover.consentApprove": "Approve & Search Online",
  "discover.consentNoNetworkNeeded": "No external search needed",
  "discover.abstentionBadge": "Existing tools sufficient",
  "discover.rateLimitBanner":
    "An external provider reached its rate limit. Showing any partial results collected before stopping.",
  "discover.starsDisclaimer": "Stars are informational only and never prove security.",
  "discover.skillBoundaryNote":
    "Skills must be quarantined, statically inspected, and explicitly approved before installation.",
  "discover.quarantineSkillAction": "Quarantine & Inspect…",
  "discover.quarantinePinnedBtn": "Quarantine Pinned Skill…",

  // Skills lifecycle
  "skills.sectionTitle": "Installed Skills",
  "skills.quarantinedTitle": "Quarantined Skills (Awaiting Review)",
  "skills.empty": "No Owlog-managed skills are installed in this project yet.",
  "skills.verifyAll": "Verify Integrity",
  "skills.verifiedOk": "Verified",
  "skills.modifiedWarn": "Modified — preserved",
  "skills.inspectAction": "Inspect",
  "skills.reviewUpdate": "Review update",
  "skills.rollbackAction": "Roll back",
  "skills.removeAction": "Remove",
  "skills.detachAction": "Detach",
  "skills.sharedOwnersLabel": "Shared destination",
  "skills.dialogQuarantineTitle": "Quarantine Pinned Skill",
  "skills.dialogInspectTitle": "Inspect Quarantined Skill",
  "skills.dialogManageTitle": "Confirm Skill Change",
  "skills.repoLabel": "GitHub repository (owner/repo)",
  "skills.commitLabel": "Pinned 40-character commit SHA",
  "skills.pathLabel": "Relative SKILL.md path",
  "skills.previewDownloadBtn": "Preview Quarantine Download",
  "skills.approveDownloadBtn": "Approve & Download to Quarantine",
  "skills.targetAgentLabel": "Target assistant destination",
  "skills.passedHeading": "Passed static checks",
  "skills.warningsHeading": "Warnings",
  "skills.rejectedHeading": "Rejected checks",
  "skills.unknownHeading": "Unknown / limitations",
  "skills.inertPreviewHeading": "Inspect quarantined files (inert plain text — never executed)",
  "skills.manifestDetailsHeading": "Manifest, license & destination details",
  "skills.approveInstallBtn": "Approve & Install Skill",
  "skills.confirmRollbackBtn": "Confirm & Roll Back",
  "skills.confirmRemoveBtn": "Confirm & Remove",
  "skills.confirmDetachBtn": "Confirm & Detach Assistant",
  "skills.successInstalled": "Skill approved and installed cleanly.",
  "skills.successSharedAttached": "Assistant attached as co-owner of the verified skill revision.",
  "skills.successRolledBack": "Skill restored to its previous verified revision.",
  "skills.successRemoved": "Managed skill removed cleanly.",
  "skills.successDetached": "Assistant ownership detached without removing files used by another assistant.",
  "skills.verifyAllPassed": "All installed managed skills passed SHA-256 integrity verification.",
  "skills.verifyMismatchFound": "One or more installed skills were modified on disk and left untouched.",
  "discover.inspectDetails": "Inspect details",
  "discover.advancedOutput": "Compact report & network stats",
  "discover.mcpOverviewTitle": "Configured MCP servers (read-only)",
  "discover.mcpInspectTitle": "Inspect official MCP server & preview config diff",
  "discover.mcpPlaceholder": "Server identifier (e.g. io.github.modelcontextprotocol/server-postgres)",
  "discover.mcpInspectBtn": "Preview Online Inspection…",
  "discover.mcpNoApplyNote": "Read-only preview only — OwlogBrain never writes MCP configuration files or starts servers.",
  "discover.reposTitle": "Inspect or compare public GitHub repositories",
  "discover.reposPlaceholder": "Enter 1 owner/repo to inspect, or 2–4 separated by commas/lines to compare…",
  "discover.reposInspectBtn": "Preview Public Inspection…",
  "discover.reposNoCloneNote": "Public metadata only — never clones, downloads archives, installs, or executes repository code.",
  "discover.evidenceVerified": "Verified metadata",
  "discover.evidenceInferred": "Inferred compatibility",
  "discover.evidenceUnknown": "Unknown",
  "discover.emptyTitle": "Start with a task",
  "discover.emptyBody":
    "Enter a task to inspect the active project's stack, local capabilities, confirmed memory, and whether external skills, MCP servers, or repositories are genuinely needed.",
  "discover.resultHeading": "Workspace Analysis",
  "discover.securityNote":
    "Offline by default. All external metadata is treated as untrusted data. No skills, packages, or MCP servers are installed or started automatically.",

  // Settings view
  "settings.title": "Settings",
  "settings.subtitle": "Appearance, language, privacy guarantees, and local engine diagnostics.",
  "settings.appearance": "Appearance",
  "settings.appearanceDesc": "Follow your operating system theme or choose a fixed light or dark palette.",
  "settings.themeSystem": "System",
  "settings.themeLight": "Light",
  "settings.themeDark": "Dark",
  "settings.language": "Language",
  "settings.languageDesc": "Switch interface labels between English and Turkish.",
  "settings.privacy": "Privacy & Local Storage",
  "settings.privacyLocal": "Local-first canonical Markdown files with a rebuildable SQLite FTS5 cache.",
  "settings.privacyNoNet": "Offline by default. Zero listening network ports, zero telemetry, zero background daemons.",
  "settings.privacyCloudWarn":
    "Do not place OWLOG_HOME inside iCloud, Dropbox, or OneDrive — concurrent cloud sync can corrupt live SQLite indexes.",
  "settings.advanced": "Advanced & Engine Diagnostics",
  "settings.advancedDesc": "Bundled Python runtime, SQLite FTS5 verification, IPC protocol, and engine controls.",
} as const;

export type TranslationKey = keyof typeof EN;

const TR: Record<TranslationKey, string> = {
  "nav.projects": "Projeler",
  "nav.memory": "Bellek",
  "nav.checkpoints": "Kontrol Noktaları",
  "nav.agents": "Ajanlar",
  "nav.discover": "Keşfet",
  "nav.settings": "Ayarlar",
  "nav.collapse": "Kenar çubuğunu daralt",
  "nav.expand": "Kenar çubuğunu genişlet",
  "nav.main": "Ana gezinme",

  "engine.connected": "Motor hazır",
  "engine.connecting": "Motor başlatılıyor…",
  "engine.error": "Motor erişilemiyor",
  "engine.restart": "Motoru Yeniden Başlat",
  "engine.refresh": "Yenile",
  "engine.retry": "Tekrar Dene",
  "engine.readonlyTag": "Yalnızca yerel · Onay korumalı",

  "project.noneSelected": "Proje seçilmedi",
  "project.active": "Aktif proje",
  "project.selectPrompt": "Projeye özel kayıtları görmek için Projeler ekranından bir proje seçin.",

  "projects.title": "Projeler",
  "projects.subtitle": "İzole yerel Markdown belleğine sahip kayıtlı depolar.",
  "projects.add": "Proje Ekle",
  "projects.emptyTitle": "OwlogBrain'e Hoş Geldiniz",
  "projects.emptyBody":
    "Proje kararlarını, doğrulanmış bulguları ve ajanlar arası kontrol noktalarını düz yerel Markdown dosyaları olarak saklayın. Siz onaylamadıkça hiçbir veri cihaz dışına çıkmaz.",
  "projects.emptyActionNote":
    "OwlogBrain'e bağlamak için herhangi bir Git deposu veya yerel klasör seçin. Hiçbir dosya oluşturulmadan önce yapılacak işlemler açıkça gösterilir.",
  "projects.addDeferredTitle": "Proje kaydı Faz 11.5'te açılacak",
  "projects.addDeferredBody":
    "Faz 11.4 salt okunurdur. Yerel klasör seçici, çakışan depo uyarısı ve açık proje başlatma akışı Faz 11.5'te eklenecek.",
  "projects.openFolder": "Klasörü aç",
  "projects.missingHint": "Klasör bu konumda bulunamadı — taşınmış veya yeniden adlandırılmış olabilir.",
  "projects.selectAction": "Seç",
  "projects.enrolledSuccess": "Proje OwlogBrain'e bağlandı.",
  "projects.reconnectedSuccess": "Proje zaten bağlıydı ve şimdi seçildi.",
  "projects.sharedSuccess": "Klasör mevcut proje belleğine bağlandı.",
  "projects.enrollTitle": "Proje Kurulumunu Gözden Geçir",
  "projects.enrollSubtitle": "Herhangi bir dosya oluşturulmadan önce yapılacak işlemleri onaylayın.",
  "projects.enrollFolderLabel": "Seçilen klasör",
  "projects.enrollTypeGit": "Git deposu",
  "projects.enrollTypeLocal": "Yerel klasör (Git deposu değil)",
  "projects.enrollMemoryLocation": "Bellek konumu",
  "projects.enrollStatusNew": "Bu klasör için yerel bellek oluşturmaya hazır.",
  "projects.enrollStatusAlready": "Bu klasör zaten OwlogBrain'e bağlı. Seçmek hiçbir dosyayı değiştirmez.",
  "projects.enrollStatusCustom": "Bu klasör özel bir bellek konumu kullanıyor. OwlogBrain mevcut kurulumu koruyacak.",
  "projects.enrollStatusDuplicate": "Bu Git deposunun başka bir kopyası OwlogBrain'de zaten kayıtlı.",
  "projects.enrollStatusAlias": "Bu klasörde başka bir konuma ait mevcut bir OwlogBrain bağlantısı var.",
  "projects.enrollStatusBlocked": "Bu klasör otomatik olarak eklenemiyor",
  "projects.enrollDuplicateSeparate": "Bu klasör için ayrı bellek tut (Önerilen)",
  "projects.enrollDuplicateShare": "Şu projeyle belleği paylaş:",
  "projects.enrollConfirmAlias": "Bu klasör kopyasını mevcut projeye bağlamayı onayla",
  "projects.enrollWhatChanges": "Oluşturulacak dosyalar",
  "projects.enrollNoChanges": "Hiçbir dosya veya klasör oluşturulmayacak veya değiştirilmeyecek.",
  "projects.enrollSafetyNote": "OwlogBrain yapay zeka asistanlarınızı değiştirmez, beceri kurmaz, MCP eklemez veya otomatik devri açmaz.",
  "projects.enrollCancel": "İptal",
  "projects.enrollClose": "Pencereyi kapat",
  "projects.enrollConfirmAdd": "Onayla ve Projeyi Ekle",
  "projects.enrollConfirmReconnect": "Mevcut Projeyi Seç",
  "projects.enrollConfirmShare": "Onayla ve Belleği Paylaş",
  "projects.enrollRefreshing": "Önizleme güncelleniyor…",
  "projects.enrollApplying": "Proje kuruluyor…",
  "projects.enrollRetryPreview": "Önizlemeyi yenile",
  "projects.memoriesLabel": "Bellek",
  "projects.confirmedShort": "onaylı",
  "projects.observedShort": "gözlem",
  "projects.checkpointLabel": "Son kontrol noktası",
  "projects.agentsLabel": "Ajan dosyaları",
  "projects.enrolled": "Bağlı",
  "projects.notEnrolled": "Bağlı değil",
  "projects.assistantsConnected": "Asistan bağlı",
  "projects.assistantsPartial": "Kısmi bağlı",
  "projects.assistantsNotConnected": "Asistan bağlı değil",
  "projects.attention": "İnceleme gerekli",
  "projects.missingDir": "Klasör bulunamadı",
  "projects.selected": "Seçili",

  "memory.title": "Bellek",
  "memory.subtitle": "Açık kaynak ayrımıyla arama odaklı yerel Markdown kayıtları.",
  "memory.searchPlaceholder": "Onaylı karar, not veya dosya referansı arayın…",
  "memory.searchAction": "Ara",
  "memory.clearSearch": "Temizle",
  "memory.newNote": "Yeni Not",
  "memory.newNoteDeferred":
    "Masaüstünden not oluşturma ve güncelleme, kimlik bilgisi reddi ve atomik kilit korumasıyla Faz 11.5'te açılacak.",
  "memory.filterAll": "Tümü",
  "memory.filterConfirmed": "Onaylı",
  "memory.filterObserved": "Gözlem",
  "memory.includeGlobal": "Genel notları dahil et",
  "memory.confirmedBadge": "Onaylı",
  "memory.observedBadge": "Ajan gözlemi",
  "memory.globalBadge": "Genel",
  "memory.untrustedBanner":
    "Yalnızca referans verisidir — kayıtlı notlar çalıştırılabilir komut değildir. İşlem öncesi ilgili dosyaları doğrulayın.",
  "memory.emptyTitle": "Henüz bellek kaydı yok",
  "memory.emptyBody":
    "Bu projede seçili filtreyle eşleşen Markdown kaydı bulunamadı. CLI üzerinden not ekleyin veya filtreleri değiştirin.",
  "memory.selectDetail": "Tam içeriği, kaynağı ve dosya referanslarını görmek için bir not seçin.",
  "memory.recallHeading": "Sınırlı Arama Sonuçları",
  "memory.verifyFirst": "Önce doğrula",
  "memory.scopeTagProject": "proje",
  "memory.scopeTagGlobal": "genel",
  "memory.scopeTagBoth": "proje + genel",
  "memory.filesHeading": "İlgili dosyalar",
  "memory.tagsHeading": "Etiketler",
  "memory.updateNote": "Notu Güncelle",
  "memory.previousVersions": "Önceki sürümler",
  "memory.supersededBadge": "Önceki sürüm",
  "memory.dialogNewTitle": "Yeni Bellek Notu",
  "memory.dialogUpdateTitle": "Bellek Notunu Güncelle",
  "memory.dialogPreviewTitle": "Kaydetmeden Önce Gözden Geçir",
  "memory.scopeLabel": "Kayıt kapsamı",
  "memory.scopeProject": "Bu proje",
  "memory.scopeGlobal": "Genel (tüm projeler)",
  "memory.typeLabel": "Kategori",
  "memory.typeDecision": "Karar",
  "memory.typeFact": "Bilgi",
  "memory.typePreference": "Tercih",
  "memory.typeQuestion": "Soru",
  "memory.typeCheckpoint": "Kilometre taşı notu",
  "memory.titleLabel": "Kısa başlık",
  "memory.titlePlaceholder": "Örn. Tekrar deneme üst sınırı 180ms olmalı",
  "memory.bodyLabel": "Ayrıntılar",
  "memory.bodyPlaceholder": "Sonraki oturumlar için kısa ve kalıcı bir not yazın…",
  "memory.tagsLabel": "Etiketler (isteğe bağlı, virgülle ayrılmış)",
  "memory.tagsPlaceholder": "mimari, depolama",
  "memory.filesLabel": "İlgili proje dosyaları (isteğe bağlı, virgülle ayrılmış)",
  "memory.filesPlaceholder": "src/retry.py, docs/design.md",
  "memory.secretHint": "Parola, API anahtarı ve gizli bilgiler otomatik olarak engellenir ve asla kaydedilmez.",
  "memory.previewBtn": "Değişiklikleri Önizle",
  "memory.backToEdit": "Düzenlemeye Dön",
  "memory.confirmSave": "Onayla ve Notu Kaydet",
  "memory.saving": "Kaydediliyor…",
  "memory.supersedeNotice": "Yeni onaylı sürüm oluşturulur ve önceki sürüm geçmişte korunur. Hiçbir veri kalıcı olarak silinmez.",
  "memory.observedConfirmNotice": "Bir ajan gözlemini kendi onaylı notunuzla güncelliyorsunuz. Özgün gözlem geçmişte saklanır.",
  "memory.duplicateNotice": "Aynı içerikte onaylı bir not zaten var; kopya oluşturulmadan mevcut kayıt kullanılacak.",
  "memory.savedSuccess": "Not yerel belleğe kaydedildi.",
  "memory.updatedSuccess": "Güncel not kaydedildi; önceki sürüm geçmişte korundu.",
  "memory.dedupSuccess": "Aynı not zaten mevcut; kopya oluşturulmadı.",

  "checkpoints.title": "Kontrol Noktaları",
  "checkpoints.subtitle": "Kodlama ajanları arasında anlamsal oturum durumu ve güvenli devir paketleri.",
  "checkpoints.save": "Kontrol Noktası Kaydet",
  "checkpoints.saveDeferred":
    "Etkileşimli kontrol noktası kaydı Faz 11.5'te açılacak. Bugün CLI üzerinden owlog checkpoint save kullanabilirsiniz.",
  "checkpoints.copyHandoff": "Devir Metnini Kopyala",
  "checkpoints.copied": "Kopyalandı",
  "checkpoints.current": "Güncel",
  "checkpoints.stale": "Eski",
  "checkpoints.latestSavedBadge": "Son kayıt",
  "checkpoints.freshnessLabel": "Depo tazeliği",
  "checkpoints.readinessHint": "Tazelik, depo dosyalarının bu kontrol noktasıyla hâlâ eşleşip eşleşmediğini gösterir; ortam hazırlığından ayrıdır.",
  "checkpoints.absent": "Kayıt yok",
  "checkpoints.unknown": "Bilinmiyor",
  "checkpoints.gitClean": "temiz",
  "checkpoints.gitDirty": "değişiklik var",
  "checkpoints.gitUnknown": "bilinmiyor",
  "checkpoints.latestHeading": "Son Durum",
  "checkpoints.historyHeading": "Kontrol Noktası Geçmişi",
  "checkpoints.handoffHeading": "Devam ve Devir Özeti",
  "checkpoints.targetHostLabel": "Hedef ajan",
  "checkpoints.allHosts": "Tüm ajanlar",
  "checkpoints.historicalNotice": "Geçmiş kontrol noktası — yalnızca referans içindir, güncel proje durumu değildir.",
  "checkpoints.viewDetails": "Detaylar",
  "checkpoints.closeDetails": "Detayı kapat",
  "checkpoints.dialogTitle": "Kontrol Noktası Kaydet",
  "checkpoints.dialogPreviewTitle": "Kaydetmeden Önce Önizle",
  "checkpoints.phasePlaceholder": "Örn. Faz 2 veya Sürüm Hazırlığı",
  "checkpoints.taskPlaceholder": "Şu anda ne üzerinde çalışıyorsunuz?",
  "checkpoints.completedPlaceholder": "Her satıra bir tamamlanan adım…",
  "checkpoints.incompleteLabel": "Kalan işler",
  "checkpoints.incompletePlaceholder": "Her satıra bir kalan iş…",
  "checkpoints.nextPlaceholder": "Sonraki oturum ilk olarak ne yapmalı?",
  "checkpoints.moreDetails": "Daha fazla ayrıntı (isteğe bağlı)",
  "checkpoints.blockersLabel": "Engeller",
  "checkpoints.blockersPlaceholder": "Her satıra bir engel…",
  "checkpoints.filesLabel": "İlgili proje dosyaları (satır veya virgülle)",
  "checkpoints.filesPlaceholder": "src/app.ts",
  "checkpoints.testResultsLabel": "Kaydedilen test sonuçları (komut :: sonuç, satır başına bir)",
  "checkpoints.testResultsPlaceholder": "npm test :: 12 geçti",
  "checkpoints.testNoExecNote": "Yalnızca not olarak kaydedilir — OwlogBrain test veya komut çalıştırmaz.",
  "checkpoints.pendingPlaceholder": "Her satıra bir bekleyen karar…",
  "checkpoints.architectureLabel": "Mimari notlar",
  "checkpoints.bugsLabel": "Bilinen sorunlar",
  "checkpoints.previewBtn": "Kontrol Noktasını Önizle",
  "checkpoints.confirmSave": "Onayla ve Kaydet",
  "checkpoints.savedSuccess": "Kontrol noktası kaydedildi.",
  "checkpoints.repoSnapshotLabel": "Otomatik depo durumu",
  "checkpoints.semanticSummaryLabel": "Görev özetiniz",
  "checkpoints.emptyTitle": "Henüz kontrol noktası yok",
  "checkpoints.emptyBody":
    "Kontrol noktaları ham sohbet dökümü tutmadan mevcut görevi, tamamlanan adımları, engelleri ve Git güncelliğini kaydeder.",
  "checkpoints.phase": "Faz",
  "checkpoints.task": "Mevcut görev",
  "checkpoints.nextAction": "Sonraki adım",
  "checkpoints.completed": "Tamamlananlar",
  "checkpoints.pending": "Bekleyen kararlar",
  "checkpoints.git": "Depo durumu",
  "checkpoints.stalenessNote": "Neden güncel değil",

  "agents.title": "Ajanlar",
  "agents.subtitle": "Genel ayarlara dokunmadan proje içi talimatları ve otomatik devir ayarlarını yönetin.",
  "agents.connectDeferred":
    "Yönetilen AGENTS.md / CLAUDE.md / GEMINI.md bölgelerini ve otomatik devir ayarlarını yazmak Faz 11.5'te iki aşamalı açık onay gerektirir.",
  "agents.projectIntegration": "Aktif proje entegrasyonu",
  "agents.detectedGroup": "Bu bilgisayarda algılananlar",
  "agents.notDetectedGroup": "Bu bilgisayarda kurulu değil",
  "agents.stateDetected": "Kurulu",
  "agents.stateNotInstalled": "Kurulu değil",
  "agents.stateSupported": "Destekleniyor",
  "agents.stateManual": "Manuel devir",
  "agents.stateEnrolled": "Projeye bağlı",
  "agents.statePartiallyConnected": "Kısmi bağlı",
  "agents.stateNeedsRepair": "Onarım gerekli",
  "agents.stateNotConnected": "Bağlı değil",
  "agents.stateLiveVerifiedMac": "CLI canlı doğrulandı v1.6.3 (macOS)",
  "agents.stateLiveVerifiedOlderMac": "CLI v1.6.3 üzerinde doğrulandı (macOS)",
  "agents.charsUnit": "karakter",
  "agents.missingMarkers": "İşaretçi eksik",
  "agents.hooksSupported": "Otomatik devir destekli",
  "agents.hooksActive": "Otomatik devir açık",
  "agents.hooksConflict": "Otomatik devir çakışması",
  "agents.hooksManual": "Manuel devir",
  "agents.skillsLabel": "Beceriler",
  "agents.skillsShared": "ortak",
  "agents.neverExecuted": "Salt okunur kontrol · Hiçbir asistan çalıştırılmadı · Genel ayarlara dokunulmadı",
  "agents.refreshDetection": "Algılamayı yenile",
  "agents.selectProjectPrompt": "Asistan bağlamak veya otomatik devri yönetmek için Projeler ekranından kayıtlı bir proje seçin.",
  "agents.connectAction": "Bağla",
  "agents.reviewChanges": "Değişiklikleri incele",
  "agents.repairAction": "Onar",
  "agents.disconnectAction": "Bağlantıyı kes",
  "agents.rollbackAction": "Geri al",
  "agents.enableHooksAction": "Otomatik devri aç",
  "agents.disableHooksAction": "Otomatik devri kapat",
  "agents.advancedDetails": "Gelişmiş ayrıntılar",
  "agents.hooksLabel": "Otomatik devir",
  "agents.sharedFileTag": "Ortak dosya",
  "agents.userContentPreserved": "Mevcut kullanıcı talimatları algılandı — Owlog işaretçileri dışında korunur",
  "agents.sharedImpactTitle": "Ortak talimat dosyası etkisi",
  "agents.sharedImpactConfirmLabel": "Bu değişikliğin bu dosyayı paylaşan diğer listelenen asistanları da etkileyeceğini anlıyorum.",
  "agents.mergeOptInLabel": "Owlog'un kısa bloğunu bu mevcut dosyanın sonuna ekle (mevcut metniniz korunur)",
  "agents.viewManagedRegion": "Yönetilen talimat bloğunu incele",
  "agents.viewHookConfig": "Önerilen otomatik devir yapılandırmasını incele",
  "agents.affectedFiles": "Etkilenen proje dosyaları",
  "agents.dialogClose": "Pencereyi kapat",
  "agents.working": "İşleniyor…",
  "agents.confirmApply": "Onayla ve Uygula",
  "agents.confirmDisconnect": "Onayla ve Bağlantıyı Kes",
  "agents.confirmRollback": "Onayla ve Geri Al",
  "agents.confirmEnableHooks": "Onayla ve Devri Aç",
  "agents.confirmDisableHooks": "Onayla ve Devri Kapat",
  "agents.successConnected": "Bu proje için asistan talimatları güncellendi.",
  "agents.successDisconnected": "Kendi metniniz korunarak Owlog yönetilen talimatları kaldırıldı.",
  "agents.successRolledBack": "Talimat dosyası önceki yedekten geri yüklendi.",
  "agents.successHookEnabled": "Proje içi otomatik devir etkinleştirildi.",
  "agents.successHookDisabled": "Proje içi otomatik devir devre dışı bırakıldı.",
  "agents.alreadyUpToDate": "Zaten güncel — dosya değişikliği gerekmiyor.",
  "agents.enrollmentDisclaimer":
    "Bağlamak yalnızca proje içi talimat yazar; asistanları otomatik başlatmaz veya dosyanın yüklendiğini kanıtlamaz.",

  "discover.title": "Keşfet",
  "discover.subtitle": "Çevrimdışı öncelikli birleşik öneriler, salt okunur MCP incelemesi ve açık GitHub depo karşılaştırması.",
  "discover.tabRecommend": "Öneriler",
  "discover.tabMcp": "MCP Sunucuları",
  "discover.tabRepos": "Depolar",
  "discover.placeholder": "Üzerinde çalıştığınız görevi veya araştırmayı yazın…",
  "discover.run": "Çevrimdışı Analiz Et",
  "discover.searchOnline": "Çevrimiçi Ara…",
  "discover.cancelSearch": "Aramayı İptal Et",
  "discover.profileQuick": "Hızlı",
  "discover.profileStandard": "Standart",
  "discover.profileDeep": "Derin",
  "discover.catSkills": "Beceriler",
  "discover.catMcp": "MCP",
  "discover.catRepos": "Depolar",
  "discover.offlineBadge": "Varsayılan çevrimdışı",
  "discover.onlineBadge": "Onaylı çevrimiçi salt okunur",
  "discover.onlineToggle": "Çevrimiçi aramaya izin ver (GitHub ve resmi MCP dizini)",
  "discover.onlineConsentNote":
    "Çevrimiçi aramalar, hangi servislere hangi temizlenmiş terimlerin gideceğini gösteren tek seferlik açık onay gerektirir.",
  "discover.consentTitle": "Tek Seferlik Çevrimiçi Aramayı Onayla",
  "discover.consentClose": "Onay penceresini kapat",
  "discover.consentServicesHeading": "İletişim kurulacak dış servisler (HTTPS salt okunur)",
  "discover.consentTermsLabel": "Gönderilecek temizlenmiş arama terimleri",
  "discover.consentNeverHeading": "Asla gönderilmez",
  "discover.consentBudgetHeading": "Ortak güvenlik bütçesi",
  "discover.consentApprove": "Onayla ve Çevrimiçi Ara",
  "discover.consentNoNetworkNeeded": "Dış arama gerekmiyor",
  "discover.abstentionBadge": "Mevcut araçlar yeterli",
  "discover.rateLimitBanner":
    "Bir dış servis hız sınırına ulaştı. Durmadan önce toplanan kısmi sonuçlar gösteriliyor.",
  "discover.starsDisclaimer": "Yıldız sayısı yalnızca bilgilendirme amaçlıdır; güvenliği kanıtlamaz.",
  "discover.skillBoundaryNote":
    "Beceriler kurulmadan önce karantinaya alınmalı, statik olarak incelenmeli ve açıkça onaylanmalıdır.",
  "discover.quarantineSkillAction": "Karantinaya Al ve İncele…",
  "discover.quarantinePinnedBtn": "Sabitlenmiş Beceri Karantinaya Al…",

  "skills.sectionTitle": "Kurulu Beceriler",
  "skills.quarantinedTitle": "Karantinadaki Beceriler (İnceleme Bekliyor)",
  "skills.empty": "Bu projede henüz Owlog tarafından yönetilen bir beceri kurulu değil.",
  "skills.verifyAll": "Bütünlüğü Doğrula",
  "skills.verifiedOk": "Doğrulandı",
  "skills.modifiedWarn": "Değiştirilmiş — korundu",
  "skills.inspectAction": "İncele",
  "skills.reviewUpdate": "Güncellemeyi incele",
  "skills.rollbackAction": "Geri al",
  "skills.removeAction": "Kaldır",
  "skills.detachAction": "Ayır",
  "skills.sharedOwnersLabel": "Ortak klasör",
  "skills.dialogQuarantineTitle": "Sabitlenmiş Beceriyi Karantinaya Al",
  "skills.dialogInspectTitle": "Karantinadaki Beceriyi İncele",
  "skills.dialogManageTitle": "Beceri Değişikliğini Onayla",
  "skills.repoLabel": "GitHub deposu (sahip/depo)",
  "skills.commitLabel": "Sabitlenmiş 40 karakterli commit SHA",
  "skills.pathLabel": "Göreli SKILL.md yolu",
  "skills.previewDownloadBtn": "Karantina İndirmesini Önizle",
  "skills.approveDownloadBtn": "Onayla ve Karantinaya İndir",
  "skills.targetAgentLabel": "Hedef asistan konumu",
  "skills.passedHeading": "Geçilen statik kontroller",
  "skills.warningsHeading": "Uyarılar",
  "skills.rejectedHeading": "Reddedilen kontroller",
  "skills.unknownHeading": "Bilinmeyenler / sınırlamalar",
  "skills.inertPreviewHeading": "Karantina dosyalarını incele (düz metin — asla çalıştırılmaz)",
  "skills.manifestDetailsHeading": "Manifest, lisans ve hedef ayrıntıları",
  "skills.approveInstallBtn": "Onayla ve Beceriyi Kur",
  "skills.confirmRollbackBtn": "Onayla ve Geri Al",
  "skills.confirmRemoveBtn": "Onayla ve Kaldır",
  "skills.confirmDetachBtn": "Onayla ve Asistanı Ayır",
  "skills.successInstalled": "Beceri onaylandı ve güvenle kuruldu.",
  "skills.successSharedAttached": "Asistan, doğrulanmış beceri sürümüne ortak sahip olarak eklendi.",
  "skills.successRolledBack": "Beceri önceki doğrulanmış sürümüne geri yüklendi.",
  "skills.successRemoved": "Yönetilen beceri güvenle kaldırıldı.",
  "skills.successDetached": "Diğer asistanın kullandığı dosyalara dokunulmadan asistan sahipliği ayrıldı.",
  "skills.verifyAllPassed": "Tüm kurulu yönetilen beceriler SHA-256 bütünlük kontrolünden geçti.",
  "skills.verifyMismatchFound": "Bir veya daha fazla kurulu beceri diskte değiştirilmiş ve korunmuştur.",
  "discover.inspectDetails": "Ayrıntıları incele",
  "discover.advancedOutput": "Özet rapor ve ağ istatistikleri",
  "discover.mcpOverviewTitle": "Yapılandırılmış MCP sunucuları (salt okunur)",
  "discover.mcpInspectTitle": "Resmi MCP sunucusunu incele ve yapılandırma farkını önizle",
  "discover.mcpPlaceholder": "Sunucu kimliği (örn. io.github.modelcontextprotocol/server-postgres)",
  "discover.mcpInspectBtn": "Çevrimiçi İncelemeyi Önizle…",
  "discover.mcpNoApplyNote": "Yalnızca salt okunur önizleme — OwlogBrain MCP yapılandırma dosyası yazmaz ve sunucu başlatmaz.",
  "discover.reposTitle": "Açık GitHub depolarını incele veya karşılaştır",
  "discover.reposPlaceholder": "İncelemek için 1 sahip/depo veya karşılaştırmak için virgül/satırla ayrılmış 2–4 depo girin…",
  "discover.reposInspectBtn": "Açık İncelemeyi Önizle…",
  "discover.reposNoCloneNote": "Yalnızca açık meta veriler — klonlama, arşiv indirme, kurulum veya kod çalıştırma yapılmaz.",
  "discover.evidenceVerified": "Doğrulanmış meta veri",
  "discover.evidenceInferred": "Çıkarılmış uyumluluk",
  "discover.evidenceUnknown": "Bilinmiyor",
  "discover.emptyTitle": "Bir görevle başlayın",
  "discover.emptyBody":
    "Aktif projenin teknoloji yığınını, yerel yeteneklerini, doğrulanmış belleğini ve dış beceri/MCP/depo ihtiyacını çevrimdışı incelemek için bir görev girin.",
  "discover.resultHeading": "Çalışma Alanı Analizi",
  "discover.securityNote":
    "Varsayılan çevrimdışı. Tüm dış meta veriler güvenilmez veri olarak işlenir. Hiçbir beceri, paket veya MCP sunucusu otomatik kurulmaz veya başlatılmaz.",

  "settings.title": "Ayarlar",
  "settings.subtitle": "Görünüm, dil, gizlilik garantileri ve yerel motor tanı bilgileri.",
  "settings.appearance": "Görünüm",
  "settings.appearanceDesc": "İşletim sistemi temasını izleyin veya sabit açık/koyu tema seçin.",
  "settings.themeSystem": "Sistem",
  "settings.themeLight": "Açık",
  "settings.themeDark": "Koyu",
  "settings.language": "Dil",
  "settings.languageDesc": "Arayüz etiketlerini İngilizce ve Türkçe arasında değiştirin.",
  "settings.privacy": "Gizlilik ve Yerel Depolama",
  "settings.privacyLocal": "Yeniden oluşturulabilir SQLite FTS5 önbelleğine sahip yerel Markdown dosyaları.",
  "settings.privacyNoNet": "Varsayılan çevrimdışı. Dinleyen ağ portu yok, telemetri yok, arka plan servisi yok.",
  "settings.privacyCloudWarn":
    "OWLOG_HOME klasörünü iCloud, Dropbox veya OneDrive içine koymayın — eşzamanlı bulut senkronizasyonu canlı SQLite dizinlerini bozabilir.",
  "settings.advanced": "Gelişmiş ve Motor Tanı Bilgileri",
  "settings.advancedDesc": "Gömülü Python çalışma zamanı, SQLite FTS5 doğrulaması, IPC protokolü ve motor kontrolleri.",
};

const DICTS: Record<Locale, Record<TranslationKey, string>> = {
  en: EN,
  tr: TR,
};

export function translate(locale: Locale, key: TranslationKey): string {
  return DICTS[locale][key] ?? EN[key];
}

export const AGENT_DISPLAY_NAMES: Record<string, string> = {
  codex: "Codex CLI",
  claude: "Claude Code",
  grok: "Grok Build",
  "codex-desktop": "Codex Desktop",
  "claude-desktop": "Claude Desktop",
  cursor: "Cursor",
  windsurf: "Windsurf",
  gemini: "Gemini CLI",
  antigravity: "Google Antigravity",
  opencode: "OpenCode",
  copilot: "GitHub Copilot CLI",
};

export function friendlyAgentName(id: string): string {
  return AGENT_DISPLAY_NAMES[id] ?? id;
}

export function localizeMemoryType(locale: Locale, rawType: string): string {
  switch (rawType.toLowerCase()) {
    case "decision":
      return translate(locale, "memory.typeDecision");
    case "fact":
      return translate(locale, "memory.typeFact");
    case "preference":
      return translate(locale, "memory.typePreference");
    case "question":
      return translate(locale, "memory.typeQuestion");
    case "checkpoint":
      return translate(locale, "memory.typeCheckpoint");
    default:
      return rawType;
  }
}

export function localizeMemoryScope(locale: Locale, rawScope: string): string {
  switch (rawScope.toLowerCase()) {
    case "project":
      return translate(locale, "memory.scopeTagProject");
    case "global":
      return translate(locale, "memory.scopeTagGlobal");
    case "project+global":
    case "both":
      return translate(locale, "memory.scopeTagBoth");
    default:
      return rawScope;
  }
}

export function localizeGitStatus(locale: Locale, rawStatus: string | undefined): string {
  switch ((rawStatus ?? "unknown").toLowerCase()) {
    case "clean":
      return translate(locale, "checkpoints.gitClean");
    case "dirty":
      return translate(locale, "checkpoints.gitDirty");
    default:
      return translate(locale, "checkpoints.gitUnknown");
  }
}

export function localizePlannedCreate(locale: Locale, raw: string): string {
  if (locale !== "tr") return raw;
  return raw
    .replace(/^Project metadata\b/, "Proje üst verisi")
    .replace(/^Search index cache\b/, "Arama dizini önbelleği")
    .replace(/^Project pointer\b/, "Proje işaretçisi")
    .replace(/^Global memory home\b/, "Genel bellek dizini")
    .replace(/^Global search index cache\b/, "Genel arama dizini önbelleği");
}

export function localizePlannedMemoryChange(locale: Locale, raw: string): string {
  if (locale !== "tr") return raw;
  return raw
    .replace(/^Write confirmed project Markdown note under\b/, "Onaylı proje Markdown notu yazılacak:")
    .replace(/^Write confirmed global Markdown note under\b/, "Onaylı genel Markdown notu yazılacak:")
    .replace(/^Create new confirmed project note\b/, "Yeni onaylı proje notu oluşturulacak")
    .replace(/^Create new confirmed global note\b/, "Yeni onaylı genel not oluşturulacak")
    .replace(/^Supersede previous record\b/, "Önceki kayıt yeni sürümle güncellenecek (geçmiş korunur):")
    .replace(/^Supersede observed record\b/, "Ajan gözlemi onaylı notla güncellenecek (özgün gözlem korunur):")
    .replace(/^Update rebuildable local SQLite FTS5 search index\b/, "Yerel yeniden oluşturulabilir SQLite FTS5 arama dizini güncellenecek")
    .replace(/^Update local SQLite FTS5 search index\b/, "Yerel SQLite FTS5 arama dizini güncellenecek")
    .replace(/^Reuse identical confirmed note without creating a duplicate\b/, "Aynı içerikteki onaylı not kopya oluşturulmadan yeniden kullanılacak")
    .replace(/^Preserve previous version in Markdown history\b/, "Önceki sürüm Markdown geçmişinde korunacak");
}

export function localizeCheckpointReason(locale: Locale, reason: string): string {
  if (locale !== "tr") return reason;
  const map: Record<string, string> = {
    "dirty working tree fingerprint is unknown":
      "Değişiklik içeren çalışma ağacının parmak izi doğrulanamadı (ör. .gitignore dışında kalan .owlog veya yedek dosyaları).",
    "a partial fingerprint does not show that the working tree is unchanged":
      "Kısmi parmak izi, çalışma ağacının değişmediğini kanıtlamak için yeterli değildir.",
    "HEAD commit changed": "Git HEAD commit değeri değişti.",
    "branch changed": "Git dalı (branch) değişti.",
    "working tree changed": "Çalışma ağacındaki dosyalar değişti.",
    "working tree status changed": "Çalışma ağacı durumu değişti.",
    "staged files changed": "Hazırlanmış (staged) dosyalar değişti.",
    "unstaged files changed": "Hazırlanmamış (unstaged) dosyalar değişti.",
    "untracked files changed": "İzlenmeyen (untracked) dosyalar değişti.",
    "deleted files changed": "Silinen dosyalar değişti.",
    "no current checkpoint": "Kayıtlı kontrol noktası yok.",
  };
  return map[reason] ?? reason;
}

export function localizeAgentBackendMessage(locale: Locale, text: string): string {
  if (locale !== "tr" || !text) return text;
  if (text.startsWith("AGENTS.md is shared with ")) {
    const rest = text.slice("AGENTS.md is shared with ".length);
    const dotIdx = rest.indexOf(".");
    const hosts = dotIdx >= 0 ? rest.slice(0, dotIdx) : rest;
    if (text.includes("Removing Owlog's managed block")) {
      return `AGENTS.md dosyası şu asistanlarla ortaktır: ${hosts}. Owlog bloğunu kaldırmak bu asistanların da proje bağlantısını keser; kendi metniniz korunur.`;
    }
    if (text.includes("Updating") || text.includes("Writing") || text.includes("Connecting") || text.includes("Applying")) {
      return `AGENTS.md dosyası şu asistanlarla ortaktır: ${hosts}. Owlog bloğunu güncellemek bu asistanların tamamı için geçerli olur; kendi metniniz korunur.`;
    }
    return `AGENTS.md dosyası şu asistanlarla ortaktır: ${hosts}.`;
  }
  if (text.startsWith("CLAUDE.md is shared with ")) {
    const rest = text.slice("CLAUDE.md is shared with ".length);
    const dotIdx = rest.indexOf(".");
    const hosts = dotIdx >= 0 ? rest.slice(0, dotIdx) : rest;
    if (text.includes("Removing Owlog's managed block")) {
      return `CLAUDE.md dosyası şu asistanlarla ortaktır: ${hosts}. Owlog bloğunu kaldırmak bu asistanların da proje bağlantısını keser; kendi metniniz korunur.`;
    }
    return `CLAUDE.md dosyası şu asistanlarla ortaktır: ${hosts}.`;
  }
  if (text.includes("never modifies global") || text.includes("Global assistant settings")) {
    return "OwlogBrain yalnızca proje içi yapılandırma dosyalarını düzenler; global asistan ayarlarına asla dokunmaz.";
  }
  if (text.includes("live-verified on macOS") && text.includes("1.6.3")) {
    return "Google Antigravity CLI (v1.6.3) macOS üzerinde canlı doğrulandı. Daha yeni sürümler, IDE eklentileri ve Windows için canlı doğrulama henüz yapılmadı.";
  }
  if (text.includes("Connecting writes project-local instructions only")) {
    return translate(locale, "agents.enrollmentDisclaimer");
  }
  if (text.includes("already exists without Owlog markers")) {
    return "Bu dosya zaten mevcut ancak Owlog işaretçileri içermiyor. Kendi metninizi koruyarak bloğu sona eklemek için aşağıdaki onay kutusunu işaretleyin.";
  }
  if (text.includes("Already up to date")) {
    return translate(locale, "agents.alreadyUpToDate");
  }
  return text;
}
