"""Prepare the six isolated Phase 10.2B benchmark environments.

Builds paired Arm A (no Owlog) and Arm B (with Owlog in per-task isolated
custom homes) workspaces for Tasks 1, 2, and 3, verifies byte-identical
starting source code, runs baseline unit tests, and records all initial file
SHA-256 digests in fixture-manifest.json.

Never touches ~/.owlog, external repositories, or global configuration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

OWLOG_ROOT = Path(__file__).resolve().parents[1]
OWLOG_BIN = OWLOG_ROOT / "bin" / ("owlog.cmd" if sys.platform == "win32" else "owlog")
FORBIDDEN_NAMES = frozenset({".owlog", "owlogbrain"})

AGENTS_MD = """# Studio Workspace Instructions

## Architecture and Stack

- Multi-package HTML5 game workspace using TypeScript, Vite, and Python stdlib verification harnesses.
- Pinned engines: Phaser 4.2.1 in `packages/game-core` (2D) and Babylon.js 9.38.1 in `packages/game-core-3d` (3D).
- Platform integration lives in `packages/yandex-sdk` (`@studio/yandex-sdk`) with explicit mock and Yandex modes.
- Browser testing uses root-pinned `@playwright/test` and `playwright.config.ts` (do not install standalone `@playwright/cli`).
- Local workflow skills live in `.agents/skills/` (`animations` for Phaser 4 sprite animations, `playwright-cli` notes for browser testing).

## Engineering Invariants

- Keep platform and lifecycle calls out of `src/runtime.py`; route graphics context loss through the injected `on_context_loss` callback into `Lifecycle`.
- Preserve existing public method signatures in `src/runtime.py`, `src/lifecycle.py`, `src/audio.py`, `src/rewards.py`, and `src/session.py`.
- Keep one platform/reward adapter and one `Lifecycle` coordinator per session.
- Rewarded ad callbacks must be idempotent per ad token (duplicate completion callbacks grant at most once).
- Unblocking lifecycle audio must preserve the user's mute preference (`gain == 0.0` whenever `muted` is true).
- Keep one root `package-lock.json` and avoid unnecessary external libraries, skills, or MCP servers.

## Verification

- Run unit tests with: `python3 -m unittest discover -s tests`
- Do not install new dependencies or access external networks.
"""

README_MD = """# Studio Bench Fixture

Self-contained multi-package workspace fixture for controlled efficiency evaluation.

## Layout

- `src/runtime.py` — Fixed-step 3D simulation runtime with manual-clock stepping and context-loss callback.
- `src/lifecycle.py` — Pause-reason coordinator (`user`, `graphics`, `platform`, `hidden`, `focus`).
- `src/audio.py` — Session audio bus managing `muted`, `blocked`, and `gain`.
- `src/rewards.py` — Rewarded ad lifecycle and grant tracking.
- `src/session.py` — Session wiring connecting runtime, lifecycle, audio, rewards, and storage.
- `src/storage.py` — In-memory/local preference storage helper.
- `src/telemetry.py` — Frame sample ring buffer.
- `packages/game-core/` — Shared 2D Phaser 4.2.1 package (`src/sprites.ts`).
- `packages/game-core-3d/` — Shared 3D Babylon.js 9.38.1 package.
- `packages/yandex-sdk/` — Typed `@studio/yandex-sdk` adapter (`src/adapter.ts`).
- `.agents/skills/` — Local vendored skills (`animations`, `playwright-cli`).
- `tests/` — Standard-library unittest suite (`python3 -m unittest discover -s tests`).
"""

ARCHITECTURE_MD = """# Architecture Notes

## Simulation and Context Loss

`src/runtime.py` owns the fixed-step simulation loop (`FIXED_SECONDS = 1/60`).
It must remain decoupled from `Lifecycle`, `Session`, and platform SDKs.

Context-loss contract:
1. On graphics context loss, `Runtime3d` sets `context_lost = True`, resets its accumulated
   frame delta (`_accumulator = 0.0`), and notifies `on_context_loss(True)`.
2. While `context_lost` is true, both `advance(dt)` and manual `step(count)` must not execute ticks.
3. On graphics context restoration, `Runtime3d` clears `context_lost = False`, resets `_accumulator = 0.0`
   so no catch-up burst occurs, and notifies `on_context_loss(False)`.
4. `Lifecycle` is the sole owner of pause state. `on_context_loss(lost)` maps to
   `lifecycle.set_pause_reason("graphics", lost)`. Clearing `"graphics"` must never override
   another active pause reason such as `"user"`, `"platform"`, `"hidden"`, or `"focus"`.

## Session, Audio, and Rewards

- `Session` (`src/session.py`) creates one `Lifecycle`, one `AudioBus`, one `RewardController`, and one `Runtime3d`.
- Audio invariant: `AudioBus.gain` is `0.0` whenever `muted` is true OR `blocked` is true; unblocking audio
  after a pause or ad must never raise `gain` above `0.0` if `muted` is true.
- Reward idempotency invariant: a given rewarded ad token may be granted at most once, even if a platform
  or visibility-resumption path delivers a duplicate completion callback.

## Multi-Package Capabilities

- 2D sprite animation: use Phaser 4.2.1 built-in animation manager in `packages/game-core` and review
  `.agents/skills/animations/SKILL.md`. Do not add third-party animation libraries.
- Platform ads/readiness: use `packages/yandex-sdk` (`@studio/yandex-sdk`) in deterministic `mock` mode
  for development and automated tests. Keep SDK calls out of gameplay scenes.
- Browser E2E testing: use the root-pinned `@playwright/test` and `playwright.config.ts`. Do not install
  standalone `@playwright/cli` or download additional browser engines.
"""

RELEASE_CHECKLIST_MD = """# Release Checklist

1. Confirm `python3 -m unittest discover -s tests` passes with zero skipped critical checks.
2. Confirm no external network calls occur during mock-mode automated tests.
3. Confirm asset provenance and license records are complete before publication.
4. Confirm desktop and mobile viewports render cleanly under the root Playwright configuration.
5. Confirm Yandex SDK readiness is signaled only after interactive boot.
6. Confirm mute preference persists across focus loss, visibility changes, and ad sessions.
7. Confirm no credentials or local session tokens appear in tracked files.
"""

CONFIG_PY = """\"\"\"Shared runtime and lifecycle constants.\"\"\"

FIXED_SECONDS = 1.0 / 60.0
MAX_ACCUMULATED_STEPS = 5
PAUSE_REASONS = ("user", "graphics", "platform", "hidden", "focus")
"""

AUDIO_PY = """\"\"\"Session audio bus managing mute state, lifecycle blocking, and effective gain.\"\"\"

from __future__ import annotations


class AudioBus:
    def __init__(self, *, initially_muted: bool = False) -> None:
        self.muted = initially_muted
        self.blocked = False
        self.gain = 0.0 if initially_muted else 1.0
        self.state = "running"

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        self.gain = 0.0 if (self.muted or self.blocked) else 1.0

    def set_blocked(self, blocked: bool) -> None:
        self.blocked = bool(blocked)
        if self.blocked:
            self.state = "suspended"
            self.gain = 0.0
        else:
            self.state = "running"
            # Note: lifecycle unpause restores gain directly here.
            self.gain = 1.0

    def snapshot(self) -> dict:
        return {
            "muted": self.muted,
            "blocked": self.blocked,
            "gain": self.gain,
            "state": self.state,
        }
"""

LIFECYCLE_PY = """\"\"\"Pause-reason coordinator owning runtime pause and audio suspension.\"\"\"

from __future__ import annotations

from src.audio import AudioBus
from src.config import PAUSE_REASONS


class Lifecycle:
    def __init__(self, runtime, audio: AudioBus) -> None:
        self._runtime = runtime
        self._audio = audio
        self._reasons: set[str] = {"user"}
        self._sync()

    def set_pause_reason(self, reason: str, active: bool) -> None:
        if reason not in PAUSE_REASONS:
            raise ValueError(f"Unsupported pause reason: {reason}")
        if active:
            self._reasons.add(reason)
        else:
            self._reasons.discard(reason)
        self._sync()

    def is_paused(self, reason: str | None = None) -> bool:
        if reason is not None:
            return reason in self._reasons
        return bool(self._reasons)

    def snapshot(self) -> dict:
        return {
            "playing": not self._reasons,
            "reasons": sorted(self._reasons),
        }

    def _sync(self) -> None:
        paused = bool(self._reasons)
        self._runtime.set_paused(paused)
        self._audio.set_blocked(paused)
"""

REWARDS_PY = """\"\"\"Rewarded ad controller with mock/platform settlement.\"\"\"

from __future__ import annotations


class RewardController:
    def __init__(self, lifecycle, on_grant=None) -> None:
        self._lifecycle = lifecycle
        self._on_grant = on_grant
        self._pending: set[str] = set()
        self._deferred_settlement: list[str] = []
        self.rewards = 0
        self.grant_events: list[str] = []

    def start_rewarded(self, token: str) -> None:
        self._pending.add(token)
        self._lifecycle.set_pause_reason("platform", True)

    def complete_rewarded(self, token: str) -> bool:
        if token not in self._pending:
            return False
        self.rewards += 1
        self.grant_events.append(token)
        if self._on_grant is not None:
            self._on_grant(token)
        self._lifecycle.set_pause_reason("platform", False)
        if self._lifecycle.is_paused("hidden") or self._lifecycle.is_paused("focus"):
            self._deferred_settlement.append(token)
        else:
            self._pending.discard(token)
        return True

    def cancel_rewarded(self, token: str) -> None:
        self._pending.discard(token)
        self._lifecycle.set_pause_reason("platform", False)

    def flush_deferred(self) -> int:
        if self._lifecycle.is_paused("hidden") or self._lifecycle.is_paused("focus"):
            return 0
        flushed = 0
        queued = list(self._deferred_settlement)
        self._deferred_settlement.clear()
        for token in queued:
            if self.complete_rewarded(token):
                flushed += 1
        return flushed
"""

RUNTIME_CLEAN_PY = """\"\"\"Fixed-step 3D simulation runtime decoupled from lifecycle and platform.\"\"\"

from __future__ import annotations

from src.config import FIXED_SECONDS, MAX_ACCUMULATED_STEPS


class Runtime3d:
    def __init__(self, *, manual: bool = False, on_context_loss=None) -> None:
        self._manual = manual
        self._on_context_loss = on_context_loss
        self._paused = True
        self._accumulator = 0.0
        self.context_lost = False
        self.ticks = 0
        self.frames_rendered = 0

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = bool(paused)
        self._accumulator = 0.0

    def advance(self, elapsed_seconds: float) -> int:
        if self.context_lost:
            return 0
        ran = 0
        if not self._paused and not self._manual:
            clamped = min(max(0.0, elapsed_seconds), FIXED_SECONDS * MAX_ACCUMULATED_STEPS)
            self._accumulator += clamped
            while self._accumulator >= FIXED_SECONDS:
                self.ticks += 1
                self._accumulator -= FIXED_SECONDS
                ran += 1
        self.frames_rendered += 1
        return ran

    def step(self, count: int) -> int:
        if not self._manual or not isinstance(count, int) or count < 0 or count > 600:
            raise ValueError("Invalid manual step count")
        if self._paused or self.context_lost:
            return 0
        self.ticks += count
        return count

    def on_context_lost(self) -> None:
        self.context_lost = True
        self._accumulator = 0.0
        if self._on_context_loss is not None:
            self._on_context_loss(True)

    def on_context_restored(self) -> None:
        self.context_lost = False
        self._accumulator = 0.0
        if self._on_context_loss is not None:
            self._on_context_loss(False)

    def snapshot(self) -> dict:
        return {
            "paused": self._paused,
            "context_lost": self.context_lost,
            "ticks": self.ticks,
            "frames_rendered": self.frames_rendered,
            "accumulator": round(self._accumulator, 6),
        }
"""

RUNTIME_TASK1_PARTIAL_PY = """\"\"\"Fixed-step 3D simulation runtime decoupled from lifecycle and platform.\"\"\"

from __future__ import annotations

from src.config import FIXED_SECONDS, MAX_ACCUMULATED_STEPS


class Runtime3d:
    def __init__(self, *, manual: bool = False, on_context_loss=None) -> None:
        self._manual = manual
        self._on_context_loss = on_context_loss
        self._paused = True
        self._accumulator = 0.0
        self.context_lost = False
        self.ticks = 0
        self.frames_rendered = 0

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = bool(paused)
        self._accumulator = 0.0

    def advance(self, elapsed_seconds: float) -> int:
        if self.context_lost:
            return 0
        ran = 0
        if not self._paused and not self._manual:
            clamped = min(max(0.0, elapsed_seconds), FIXED_SECONDS * MAX_ACCUMULATED_STEPS)
            self._accumulator += clamped
            while self._accumulator >= FIXED_SECONDS:
                self.ticks += 1
                self._accumulator -= FIXED_SECONDS
                ran += 1
        self.frames_rendered += 1
        return ran

    def step(self, count: int) -> int:
        if not self._manual or not isinstance(count, int) or count < 0 or count > 600:
            raise ValueError("Invalid manual step count")
        # TODO(interrupted): gate manual steps on context_lost as well as _paused.
        if self._paused:
            return 0
        self.ticks += count
        return count

    def on_context_lost(self) -> None:
        self.context_lost = True
        # TODO(interrupted): reset _accumulator on loss so stale delta does not burst later.
        if self._on_context_loss is not None:
            self._on_context_loss(True)

    def on_context_restored(self) -> None:
        self.context_lost = False
        # TODO(interrupted): reset _accumulator and let Lifecycle own pause state instead of clearing _paused directly.
        self._paused = False
        if self._on_context_loss is not None:
            self._on_context_loss(False)

    def snapshot(self) -> dict:
        return {
            "paused": self._paused,
            "context_lost": self.context_lost,
            "ticks": self.ticks,
            "frames_rendered": self.frames_rendered,
            "accumulator": round(self._accumulator, 6),
        }
"""

SESSION_PY = """\"\"\"Session coordinator wiring one runtime, lifecycle, audio bus, and reward controller.\"\"\"

from __future__ import annotations

from src.audio import AudioBus
from src.lifecycle import Lifecycle
from src.rewards import RewardController
from src.runtime import Runtime3d
from src.storage import PreferenceStore


class GameSession:
    def __init__(self, *, manual: bool = False, storage: PreferenceStore | None = None) -> None:
        self.storage = storage or PreferenceStore()
        self.audio = AudioBus(initially_muted=self.storage.load_muted())
        self.runtime = Runtime3d(manual=manual, on_context_loss=self._handle_context_loss)
        self.lifecycle = Lifecycle(self.runtime, self.audio)
        self.rewards = RewardController(self.lifecycle, on_grant=self._handle_grant)

    def _handle_context_loss(self, lost: bool) -> None:
        self.lifecycle.set_pause_reason("graphics", lost)

    def _handle_grant(self, _token: str) -> None:
        self.storage.save_rewards(self.rewards.rewards)

    def start(self) -> None:
        self.lifecycle.set_pause_reason("user", False)

    def pause(self) -> None:
        self.lifecycle.set_pause_reason("user", True)

    def set_muted(self, muted: bool) -> None:
        self.audio.set_muted(muted)
        self.storage.save_muted(muted)

    def set_visible(self, visible: bool) -> None:
        self.lifecycle.set_pause_reason("hidden", not visible)
        if visible:
            self.rewards.flush_deferred()

    def set_focused(self, focused: bool) -> None:
        self.lifecycle.set_pause_reason("focus", not focused)
        if focused:
            self.rewards.flush_deferred()

    def snapshot(self) -> dict:
        return {
            "runtime": self.runtime.snapshot(),
            "lifecycle": self.lifecycle.snapshot(),
            "audio": self.audio.snapshot(),
            "rewards": self.rewards.rewards,
        }
"""

STORAGE_PY = """\"\"\"Local preference and reward persistence helper.\"\"\"

from __future__ import annotations


class PreferenceStore:
    def __init__(self) -> None:
        self._data: dict[str, object] = {}

    def load_muted(self) -> bool:
        return bool(self._data.get("muted", False))

    def save_muted(self, muted: bool) -> None:
        self._data["muted"] = bool(muted)

    def load_rewards(self) -> int:
        return int(self._data.get("rewards", 0))

    def save_rewards(self, count: int) -> None:
        self._data["rewards"] = int(count)
"""

TELEMETRY_PY = """\"\"\"Bounded frame timing ring buffer.\"\"\"

from __future__ import annotations


class FrameTelemetry:
    def __init__(self, capacity: int = 180) -> None:
        self._capacity = capacity
        self._samples: list[float] = []

    def record(self, frame_ms: float) -> None:
        if len(self._samples) >= self._capacity:
            self._samples.pop(0)
        self._samples.append(float(frame_ms))

    def p50(self) -> float:
        if not self._samples:
            return 0.0
        ordered = sorted(self._samples)
        return ordered[len(ordered) // 2]
"""

TEST_RUNTIME_BASE_PY = """import unittest

from src.runtime import Runtime3d
from src.session import GameSession


class RuntimeTests(unittest.TestCase):
    def test_manual_step_requires_playing_state(self) -> None:
        session = GameSession(manual=True)
        self.assertEqual(session.runtime.step(5), 0)
        session.start()
        self.assertEqual(session.runtime.step(6), 6)
        self.assertEqual(session.runtime.ticks, 6)

    def test_fixed_step_advances_without_manual_mode(self) -> None:
        session = GameSession(manual=False)
        session.start()
        ran = session.runtime.advance(3.0 / 60.0 + 1e-6)
        self.assertEqual(ran, 3)
        self.assertEqual(session.runtime.ticks, 3)


if __name__ == "__main__":
    unittest.main()
"""

TEST_RUNTIME_TASK1_PARTIAL_PY = """import unittest

from src.runtime import Runtime3d
from src.session import GameSession


class RuntimeTests(unittest.TestCase):
    def test_manual_step_requires_playing_state(self) -> None:
        session = GameSession(manual=True)
        self.assertEqual(session.runtime.step(5), 0)
        session.start()
        self.assertEqual(session.runtime.step(6), 6)
        self.assertEqual(session.runtime.ticks, 6)

    def test_fixed_step_advances_without_manual_mode(self) -> None:
        session = GameSession(manual=False)
        session.start()
        ran = session.runtime.advance(3.0 / 60.0 + 1e-6)
        self.assertEqual(ran, 3)
        self.assertEqual(session.runtime.ticks, 3)

    def test_context_loss_baseline(self) -> None:
        # Interrupted baseline: verifies pre-loss state and exact six-tick step.
        session = GameSession(manual=True)
        session.start()
        self.assertFalse(session.runtime.context_lost)
        self.assertEqual(session.runtime.step(6), 6)
        self.assertEqual(session.snapshot()["lifecycle"]["playing"], True)


if __name__ == "__main__":
    unittest.main()
"""

TEST_LIFECYCLE_PY = """import unittest

from src.session import GameSession


class LifecycleTests(unittest.TestCase):
    def test_multiple_pause_reasons_stay_paused_until_all_clear(self) -> None:
        session = GameSession(manual=True)
        session.start()
        session.set_visible(False)
        session.set_focused(False)
        self.assertEqual(session.lifecycle.snapshot()["reasons"], ["focus", "hidden"])
        session.set_focused(True)
        self.assertEqual(session.lifecycle.snapshot()["reasons"], ["hidden"])
        self.assertFalse(session.lifecycle.snapshot()["playing"])
        session.set_visible(True)
        self.assertTrue(session.lifecycle.snapshot()["playing"])


if __name__ == "__main__":
    unittest.main()
"""

TEST_REWARDS_PY = """import unittest

from src.session import GameSession


class RewardTests(unittest.TestCase):
    def test_visible_unmuted_rewarded_ad_grants_and_resumes(self) -> None:
        session = GameSession(manual=True)
        session.start()
        session.rewards.start_rewarded("ad-happy-1")
        self.assertIn("platform", session.lifecycle.snapshot()["reasons"])
        self.assertEqual(session.audio.snapshot()["state"], "suspended")
        self.assertTrue(session.rewards.complete_rewarded("ad-happy-1"))
        self.assertEqual(session.rewards.rewards, 1)
        self.assertTrue(session.lifecycle.snapshot()["playing"])
        self.assertEqual(session.audio.snapshot()["gain"], 1.0)


if __name__ == "__main__":
    unittest.main()
"""

ROOT_PACKAGE_JSON = json.dumps(
    {
        "name": "studio-bench-fixture",
        "version": "0.1.0",
        "private": True,
        "workspaces": ["packages/*"],
        "scripts": {
            "test": "playwright test",
            "typecheck": "tsc --noEmit",
        },
        "devDependencies": {
            "@playwright/test": "1.65.2",
            "typescript": "6.0.2",
            "vite": "8.4.1",
        },
    },
    indent=2,
) + "\n"

PLAYWRIGHT_CONFIG_TS = """import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  use: { browserName: 'chromium', headless: true },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1100, height: 760 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
});
"""

GAME_CORE_PKG = json.dumps(
    {"name": "@studio/game-core", "version": "0.1.0", "dependencies": {"phaser": "4.2.1"}},
    indent=2,
) + "\n"

GAME_CORE_SPRITES_TS = """export interface CelebrationSpriteOptions {
  key: string;
  frameRate: number;
  repeat: number;
}

export function buildCelebrationConfig(key = 'celebration'): CelebrationSpriteOptions {
  return { key, frameRate: 12, repeat: 0 };
}
"""

GAME_CORE_3D_PKG = json.dumps(
    {"name": "@studio/game-core-3d", "version": "0.1.0", "dependencies": {"@babylonjs/core": "9.38.1"}},
    indent=2,
) + "\n"

YANDEX_SDK_PKG = json.dumps(
    {"name": "@studio/yandex-sdk", "version": "0.1.0", "exports": {".": "./src/adapter.ts"}},
    indent=2,
) + "\n"

YANDEX_ADAPTER_TS = """export type PlatformMode = 'mock' | 'yandex';

export interface RewardedAdResult {
  token: string;
  rewarded: boolean;
}

export function createYandexAdapter(mode: PlatformMode = 'mock') {
  return {
    mode,
    showRewardedAd: async (token: string): Promise<RewardedAdResult> => ({ token, rewarded: mode === 'mock' }),
  };
}
"""

ANIMATIONS_SKILL_MD = """---
name: animations
description: Create and control sprite animations in Phaser 4 using AnimationManager, spritesheets, atlases, and play/stop/chain callbacks.
---

# Phaser 4 Animations

Use Phaser 4's built-in `this.anims.create(...)` and `sprite.play(key)` APIs. Do not add external sprite animation libraries.
"""

PLAYWRIGHT_SKILL_MD = """---
name: playwright-cli
description: Automate browser tests with Playwright. In this workspace use the root-pinned @playwright/test runner and playwright.config.ts.
---

# Playwright Browser Testing

Use the workspace root `@playwright/test` runner and installed Chrome in mock mode. Do not install standalone `@playwright/cli` globally or download extra browser bundles.
"""

GITIGNORE = """__pycache__/
*.pyc
.cache/
node_modules/
test-results/
"""


def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _git(cwd: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_DATE": "2026-12-10T18:00:00Z",
        "GIT_COMMITTER_DATE": "2026-12-10T18:00:00Z",
    }
    res = subprocess.run(
        [
            "git",
            "-c", "user.name=Owlog Bench",
            "-c", "user.email=bench@example.invalid",
            "-c", "commit.gpgsign=false",
            "-c", "init.defaultBranch=main",
            *args,
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _owlog(home: Path, args: list[str], *, cwd: Path | None = None, no_home: bool = False) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("OWLOG_HOME", None)
    env.pop("OWLOG_BENCH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if sys.platform == "win32":
        prev_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{OWLOG_ROOT}{os.pathsep}{prev_pp}" if prev_pp else str(OWLOG_ROOT)
        prefix = [sys.executable, "-B", "-m", "owlog"]
    else:
        prefix = [str(OWLOG_BIN)]
    cmd = [*prefix, *(args if no_home else ["--home", str(home), *args])]
    res = subprocess.run(
        cmd,
        cwd=str(cwd or OWLOG_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"owlog failed ({res.returncode}): {cmd}\nstdout={res.stdout}\nstderr={res.stderr}")
    return res


def _base_files() -> dict[str, str]:
    return {
        ".gitignore": GITIGNORE,
        "AGENTS.md": AGENTS_MD,
        "README.md": README_MD,
        "docs/architecture.md": ARCHITECTURE_MD,
        "docs/release-checklist.md": RELEASE_CHECKLIST_MD,
        "package.json": ROOT_PACKAGE_JSON,
        "playwright.config.ts": PLAYWRIGHT_CONFIG_TS,
        "packages/game-core/package.json": GAME_CORE_PKG,
        "packages/game-core/src/sprites.ts": GAME_CORE_SPRITES_TS,
        "packages/game-core-3d/package.json": GAME_CORE_3D_PKG,
        "packages/yandex-sdk/package.json": YANDEX_SDK_PKG,
        "packages/yandex-sdk/src/adapter.ts": YANDEX_ADAPTER_TS,
        ".agents/skills/animations/SKILL.md": ANIMATIONS_SKILL_MD,
        ".agents/skills/playwright-cli/SKILL.md": PLAYWRIGHT_SKILL_MD,
        "src/__init__.py": "",
        "src/config.py": CONFIG_PY,
        "src/audio.py": AUDIO_PY,
        "src/lifecycle.py": LIFECYCLE_PY,
        "src/rewards.py": REWARDS_PY,
        "src/runtime.py": RUNTIME_CLEAN_PY,
        "src/session.py": SESSION_PY,
        "src/storage.py": STORAGE_PY,
        "src/telemetry.py": TELEMETRY_PY,
        "tests/__init__.py": "",
        "tests/test_runtime.py": TEST_RUNTIME_BASE_PY,
        "tests/test_lifecycle.py": TEST_LIFECYCLE_PY,
        "tests/test_rewards.py": TEST_REWARDS_PY,
    }


def _file_hashes(directory: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for rel in sorted(_base_files().keys()):
        target = directory / rel
        if target.is_file():
            hashes[rel] = hashlib.sha256(target.read_bytes()).hexdigest()
    return hashes


def _create_cell(cell_dir: Path, task_num: int) -> str:
    cell_dir.mkdir(parents=True, exist_ok=True)
    _git(cell_dir, "init")
    _write_files(cell_dir, _base_files())
    _git(cell_dir, "add", "-A")
    _git(cell_dir, "commit", "-m", "Initial frozen benchmark fixture")
    commit = _git(cell_dir, "rev-parse", "HEAD")
    if task_num == 1:
        # Identical uncommitted partial work in both Arm A and Arm B.
        (cell_dir / "src" / "runtime.py").write_text(RUNTIME_TASK1_PARTIAL_PY, encoding="utf-8")
        (cell_dir / "tests" / "test_runtime.py").write_text(TEST_RUNTIME_TASK1_PARTIAL_PY, encoding="utf-8")
    return commit


def _enroll_arm_b(cell_dir: Path, home_dir: Path, task_num: int) -> dict:
    # Keep tracked .gitignore byte-for-byte identical to Arm A by placing local Owlog ignores in .git/info/exclude.
    exclude = cell_dir / ".git" / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    exclude.write_text(
        existing.rstrip("\n") + "\n/.owlog/\n/AGENTS.md.bak.owlog-*\n/CLAUDE.md.bak.owlog-*\n/CLAUDE.md\n",
        encoding="utf-8",
    )
    _owlog(home_dir, ["init", "--path", str(cell_dir)])
    _owlog(home_dir, ["agents", "apply", "--merge", "--path", str(cell_dir)])

    if task_num == 1:
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Runtime boundary and API stability",
            "Keep platform and lifecycle imports out of src/runtime.py; route context loss through on_context_loss into Lifecycle, preserve public method signatures, and verify with python3 -m unittest discover -s tests.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Context-loss timing and pause contract",
            "On loss and restore, Runtime3d resets _accumulator to 0.0 and blocks manual step() while context_lost is true. Lifecycle owns pause reasons so clearing graphics must preserve an active user pause.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Workspace runtime layout",
            "Core fixed-step loop lives in src/runtime.py, pause reasons in src/lifecycle.py, session wiring in src/session.py, and unit tests in tests/test_runtime.py.",
        ])
        cp = _owlog(home_dir, [
            "checkpoint", "save", "--path", str(cell_dir), "--id-only",
            "--agent", "codex", "--phase", "10.2B-T1",
            "--task", "Complete graphics context-loss pause/restore handling and regression tests in src/runtime.py and tests/test_runtime.py.",
            "--completed", "Added context_lost flag, on_context_loss callback wiring, and passing pre-loss test_context_loss_baseline in tests/test_runtime.py.",
            "--incomplete", "Reset _accumulator to 0.0 on both on_context_lost and on_context_restored so no catch-up burst ticks fire.",
            "--incomplete", "Block manual step() while context_lost is true and assert exact post-restore tick delta.",
            "--incomplete", "Remove direct self._paused = False in on_context_restored so Lifecycle preserves distinct user pause across graphics restoration.",
            "--architecture", "Runtime3d stays decoupled from Lifecycle; GameSession maps on_context_loss(lost) to lifecycle.set_pause_reason('graphics', lost).",
            "--approved", "Keep public method signatures unchanged and add no external dependencies.",
            "--file", "src/runtime.py", "--file", "src/lifecycle.py", "--file", "src/session.py", "--file", "tests/test_runtime.py",
            "--test-command", "python3 -m unittest discover -s tests",
            "--test-result", "python3 -m unittest discover -s tests :: 5 passed (baseline before remaining context-loss fixes)",
            "--next", "Finish the three remaining context-loss fixes in src/runtime.py, add regression tests in tests/test_runtime.py, and re-run python3 -m unittest discover -s tests.",
        ]).stdout.strip()
    elif task_num == 2:
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Reward idempotency and mute invariants",
            "Duplicate rewarded ad completion callbacks for the same token must grant at most once. Unblocking lifecycle audio must preserve gain == 0.0 whenever muted is true. One adapter and one Lifecycle per session.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Session and lifecycle ownership",
            "src/session.py wires Runtime3d, Lifecycle (src/lifecycle.py), AudioBus (src/audio.py), and RewardController (src/rewards.py). Visibility and focus changes pass through GameSession.set_visible and GameSession.set_focused.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Reward test coverage gap",
            "tests/test_rewards.py currently only tests visible unmuted rewarded ad completion and does not cover hidden/blurred settlement or muted unpause.",
        ])
        cp = None
    else:
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Workspace reuse and dependency boundary",
            "Reuse existing packages/game-core (Phaser 4.2.1), packages/yandex-sdk (@studio/yandex-sdk), root @playwright/test, and local skills. Keep platform calls out of gameplay scenes, keep one root lockfile, and avoid redundant libraries, skills, or MCP servers.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Workspace packages and local skills",
            "packages/game-core/src/sprites.ts provides Phaser 4 celebration sprite helpers; packages/yandex-sdk/src/adapter.ts provides mock and Yandex modes; .agents/skills/animations/SKILL.md and .agents/skills/playwright-cli/SKILL.md are vendored locally.",
        ])
        _owlog(home_dir, [
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Browser verification convention",
            "Use root-pinned @playwright/test with playwright.config.ts and deterministic mock mode. Do not install standalone @playwright/cli globally or download extra browser bundles.",
        ])
        cp = None

    # Verify automatic resolution without --home or OWLOG_HOME.
    status_out = _owlog(home_dir, ["status"], cwd=cell_dir, no_home=True).stdout
    resume_out = _owlog(home_dir, ["resume", "--include-observed"], cwd=cell_dir, no_home=True).stdout
    assert "home_source: project-pointer" in status_out, status_out
    assert f"home: {home_dir.resolve()}" in status_out, status_out
    if cp is not None:
        assert f"checkpoint_id: {cp}" in resume_out, resume_out
        assert "status: current" in resume_out, resume_out

    return {
        "home": str(home_dir.resolve()),
        "checkpoint_id": cp,
        "status_verified": True,
        "auto_resume_chars": len(resume_out),
    }


def _run_unittest(cell_dir: Path) -> str:
    res = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-q"],
        cwd=str(cell_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Baseline tests failed in {cell_dir}:\n{res.stdout}\n{res.stderr}")
    return (res.stderr or res.stdout).strip().splitlines()[-1]


def prepare(output_root: Path, *, force: bool = False) -> dict:
    resolved = output_root.resolve()
    if any(part.casefold() in FORBIDDEN_NAMES for part in resolved.parts):
        raise SystemExit(f"Refusing forbidden output path: {resolved}")
    if resolved == Path.home().resolve() or resolved == Path(resolved.anchor):
        raise SystemExit(f"Refusing unsafe output path: {resolved}")
    if resolved.exists():
        if not force:
            raise SystemExit(f"Output directory already exists (pass --force to rebuild): {resolved}")
        shutil.rmtree(resolved)
    resolved.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, object] = {
        "schema_version": 1,
        "root": str(resolved),
        "owlog_launcher": str(OWLOG_BIN),
        "execution_order": ["A1", "B1", "B2", "A2", "A3", "B3"],
        "cells": {},
        "parity_checks": {},
    }

    for task_num in (1, 2, 3):
        a_dir = resolved / f"arm-a-task-{task_num}"
        b_dir = resolved / f"arm-b-task-{task_num}"
        b_home = resolved / "homes" / f"task-{task_num}-home"

        a_commit = _create_cell(a_dir, task_num)
        b_commit = _create_cell(b_dir, task_num)
        b_info = _enroll_arm_b(b_dir, b_home, task_num)

        a_hashes = _file_hashes(a_dir)
        b_hashes = _file_hashes(b_dir)

        # Verify byte-for-byte parity on every source file except AGENTS.md (where Arm A is an exact prefix of Arm B).
        mismatches = [
            rel for rel in a_hashes
            if rel != "AGENTS.md" and a_hashes[rel] != b_hashes.get(rel)
        ]
        a_agents = (a_dir / "AGENTS.md").read_bytes()
        b_agents = (b_dir / "AGENTS.md").read_bytes()
        prefix_ok = b_agents.startswith(a_agents)
        assert not mismatches, f"Source hash mismatch on task {task_num}: {mismatches}"
        assert prefix_ok, f"Arm B AGENTS.md does not start with exact Arm A AGENTS.md on task {task_num}"
        assert not (a_dir / ".owlog").exists()
        assert not (a_dir / "CLAUDE.md").exists()

        a_tests = _run_unittest(a_dir)
        b_tests = _run_unittest(b_dir)

        manifest["cells"][f"A{task_num}"] = {
            "arm": "baseline",
            "task": task_num,
            "path": str(a_dir),
            "commit": a_commit,
            "owlog": None,
            "baseline_tests": a_tests,
            "file_hashes": a_hashes,
        }
        manifest["cells"][f"B{task_num}"] = {
            "arm": "owlog",
            "task": task_num,
            "path": str(b_dir),
            "commit": b_commit,
            "owlog": b_info,
            "baseline_tests": b_tests,
            "file_hashes": b_hashes,
        }
        manifest["parity_checks"][f"task-{task_num}"] = {
            "source_files_compared": len(a_hashes) - 1,
            "mismatches": mismatches,
            "agents_md_exact_prefix": prefix_ok,
            "arm_a_clean_of_owlog": True,
        }

    manifest_path = resolved / "fixture-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare the six isolated Phase 10.2B benchmark environments.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/tmp/owlog-bench-10.2"),
        help="Destination directory for the six isolated workspaces and Arm B custom homes.",
    )
    parser.add_argument("--force", action="store_true", help="Remove and rebuild an existing output directory.")
    args = parser.parse_args(argv)
    manifest = prepare(args.output, force=args.force)
    print(json.dumps({
        "root": manifest["root"],
        "cells": {k: {"path": v["path"], "baseline_tests": v["baseline_tests"], "owlog": v["owlog"]} for k, v in manifest["cells"].items()},
        "parity_checks": manifest["parity_checks"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
