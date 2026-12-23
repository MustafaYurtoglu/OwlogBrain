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
  "engine.readonlyTag": "Read-only preview",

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
    "Interactive folder enrollment arrives in Phase 11.5 with explicit approval prompts. You can enroll any project today via CLI (owlog init --path <folder>) and it will appear here automatically.",
  "projects.addDeferredTitle": "Project enrollment opens in Phase 11.5",
  "projects.addDeferredBody":
    "Phase 11.4 is strictly read-only. Native folder selection, duplicate-origin prompts, and explicit project initialization are scheduled for Phase 11.5.",
  "projects.memoriesLabel": "Memories",
  "projects.confirmedShort": "confirmed",
  "projects.observedShort": "observed",
  "projects.checkpointLabel": "Latest checkpoint",
  "projects.agentsLabel": "Agent files",
  "projects.enrolled": "Enrolled",
  "projects.notEnrolled": "Not connected",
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
  "memory.filesHeading": "Referenced files",
  "memory.tagsHeading": "Tags",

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
  "checkpoints.absent": "No checkpoint",
  "checkpoints.latestHeading": "Latest State",
  "checkpoints.historyHeading": "Checkpoint History",
  "checkpoints.handoffHeading": "Bounded Resume Handoff",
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
  "agents.subtitle": "Non-executing local detection separated cleanly from project enrollment.",
  "agents.connectDeferred":
    "Writing managed AGENTS.md / CLAUDE.md / GEMINI.md regions and lifecycle hooks requires two-phase explicit approval in Phase 11.5.",
  "agents.projectIntegration": "Active project integration",
  "agents.detectedGroup": "Detected on this machine",
  "agents.notDetectedGroup": "Not installed",
  "agents.stateDetected": "Installed",
  "agents.stateSupported": "Supported",
  "agents.stateManual": "Manual handoff",
  "agents.stateEnrolled": "Connected to project",
  "agents.stateNotConnected": "Not connected",
  "agents.hooksSupported": "Hooks available",
  "agents.hooksManual": "Manual resume",
  "agents.skillsLabel": "Skills",
  "agents.skillsShared": "shared",
  "agents.neverExecuted": "Presence checked read-only · Zero binaries executed · Global configs untouched",
  "agents.connectAction": "Connect…",
  "agents.hooksLabel": "Lifecycle hooks",

  // Discover view
  "discover.title": "Discover",
  "discover.subtitle": "Offline-first workspace analysis across skills, MCP servers, and repositories.",
  "discover.placeholder": "Describe what you are building or investigating…",
  "discover.run": "Analyze Offline",
  "discover.catSkills": "Skills",
  "discover.catMcp": "MCP",
  "discover.catRepos": "Repositories",
  "discover.offlineBadge": "Offline mode",
  "discover.onlineToggle": "Allow online search (GitHub & official MCP registry)",
  "discover.onlineConsentNote":
    "Online discovery requires explicit per-search consent and bounded approval controls arriving in Phase 11.5. Offline workspace analysis works right now with zero network requests.",
  "discover.emptyTitle": "Start with a task",
  "discover.emptyBody":
    "Enter a task to inspect the active project's stack, local capabilities, readiness gaps, and whether external skills, MCP servers, or repositories are genuinely needed.",
  "discover.resultHeading": "Offline Workspace Analysis",
  "discover.securityNote":
    "All external metadata is treated as untrusted data. No skills, packages, or MCP servers are installed automatically.",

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
  "engine.readonlyTag": "Salt okunur önizleme",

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
    "Etkileşimli klasör kaydı açık onay adımlarıyla Faz 11.5'te açılacak. Bugün CLI (owlog init --path <klasör>) ile kaydettiğiniz projeler burada otomatik görünür.",
  "projects.addDeferredTitle": "Proje kaydı Faz 11.5'te açılacak",
  "projects.addDeferredBody":
    "Faz 11.4 salt okunurdur. Yerel klasör seçici, çakışan depo uyarısı ve açık proje başlatma akışı Faz 11.5'te eklenecek.",
  "projects.memoriesLabel": "Bellek",
  "projects.confirmedShort": "onaylı",
  "projects.observedShort": "gözlem",
  "projects.checkpointLabel": "Son kontrol noktası",
  "projects.agentsLabel": "Ajan dosyaları",
  "projects.enrolled": "Bağlı",
  "projects.notEnrolled": "Bağlı değil",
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
  "memory.filesHeading": "İlgili dosyalar",
  "memory.tagsHeading": "Etiketler",

  "checkpoints.title": "Kontrol Noktaları",
  "checkpoints.subtitle": "Kodlama ajanları arasında anlamsal oturum durumu ve güvenli devir paketleri.",
  "checkpoints.save": "Kontrol Noktası Kaydet",
  "checkpoints.saveDeferred":
    "Etkileşimli kontrol noktası kaydı Faz 11.5'te açılacak. Bugün CLI üzerinden owlog checkpoint save kullanabilirsiniz.",
  "checkpoints.copyHandoff": "Devir Metnini Kopyala",
  "checkpoints.copied": "Kopyalandı",
  "checkpoints.current": "Güncel",
  "checkpoints.stale": "Eski",
  "checkpoints.absent": "Kayıt yok",
  "checkpoints.latestHeading": "Son Durum",
  "checkpoints.historyHeading": "Kontrol Noktası Geçmişi",
  "checkpoints.handoffHeading": "Sınırlı Devam Özeti",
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
  "agents.subtitle": "Kurulu ajan algılaması ile proje entegrasyonunun net ayrımı.",
  "agents.connectDeferred":
    "Yönetilen AGENTS.md / CLAUDE.md / GEMINI.md bölgelerini ve kancaları yazmak Faz 11.5'te iki aşamalı açık onay gerektirir.",
  "agents.projectIntegration": "Aktif proje entegrasyonu",
  "agents.detectedGroup": "Bu bilgisayarda algılananlar",
  "agents.notDetectedGroup": "Kurulu değil",
  "agents.stateDetected": "Kurulu",
  "agents.stateSupported": "Destekleniyor",
  "agents.stateManual": "Manuel devir",
  "agents.stateEnrolled": "Projeye bağlı",
  "agents.stateNotConnected": "Bağlı değil",
  "agents.hooksSupported": "Kanca destekli",
  "agents.hooksManual": "Manuel devam",
  "agents.skillsLabel": "Beceriler",
  "agents.skillsShared": "ortak",
  "agents.neverExecuted": "Salt okunur varlık kontrolü · Hiçbir ikili çalıştırılmadı · Genel ayarlar değiştirilmedi",
  "agents.connectAction": "Bağla…",
  "agents.hooksLabel": "Yaşam döngüsü kancaları",

  "discover.title": "Keşfet",
  "discover.subtitle": "Beceriler, MCP sunucuları ve depolar için çevrimdışı öncelikli analiz.",
  "discover.placeholder": "Üzerinde çalıştığınız görevi veya araştırmayı yazın…",
  "discover.run": "Çevrimdışı Analiz Et",
  "discover.catSkills": "Beceriler",
  "discover.catMcp": "MCP",
  "discover.catRepos": "Depolar",
  "discover.offlineBadge": "Çevrimdışı mod",
  "discover.onlineToggle": "Çevrimiçi aramaya izin ver (GitHub ve resmi MCP dizini)",
  "discover.onlineConsentNote":
    "Çevrimiçi keşif, her arama için açık onay ve sınırlandırılmış güvenlik kontrolleriyle Faz 11.5'te açılacak. Çevrimdışı çalışma alanı analizi şu an ağ isteği olmadan çalışır.",
  "discover.emptyTitle": "Bir görevle başlayın",
  "discover.emptyBody":
    "Aktif projenin teknoloji yığınını, yerel yeteneklerini ve dış beceri/MCP/depo ihtiyacını çevrimdışı incelemek için bir görev girin.",
  "discover.resultHeading": "Çevrimdışı Çalışma Alanı Analizi",
  "discover.securityNote":
    "Tüm dış meta veriler güvenilmez veri olarak işlenir. Hiçbir beceri, paket veya MCP sunucusu otomatik kurulmaz.",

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
  grok: "Grok CLI",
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
