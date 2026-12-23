export type ThemePreference = "system" | "light" | "dark";

export interface DetectedAgent {
  id: string;
  support: string;
  binary: string | null;
  app: string | null;
  bundle: string | null;
  reads: string;
  detected: boolean;
  executed: boolean;
}

export interface DesktopSnapshot {
  engine_version: string;
  protocol_version: string;
  mode: string;
  status: string;
  python_version: string;
  sqlite_version: string;
  fts5: boolean;
  fts5vocab: boolean;
  os_platform: string;
  arch: string;
  runtime_source: string;
  transport: string;
  offline_only: boolean;
  listening_network_ports: boolean;
  telemetry: boolean;
  writes_enabled: boolean;
  allowlisted_methods: string[];
  memory_home_source: string;
  memory_home_exists: boolean;
  agents_executed: boolean;
  agents_writes: boolean;
  agents: DetectedAgent[];
}

export interface WorkerError {
  code: string;
  message: string;
  actionable_hint: string;
  diagnostics: string[];
}
