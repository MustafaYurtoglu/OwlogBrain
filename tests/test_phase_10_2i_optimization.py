"""Deterministic regression and holdout tests for Phase 10.2I final evidence-driven optimization."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from owlog import checkpoint, evidence, policy, query, search, unified
from owlog.errors import Exit
from owlog.identity import init_project
from owlog.markdown import Record
from owlog.stub import STUB
from tests.helpers import git_repo, run_cli


def _write_files(root: Path, mapping: dict[str, str]) -> None:
    for rel, body in mapping.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")


def _make_record(title: str, body: str, *, files: tuple[str, ...] = ()) -> Record:
    return Record(
        id="20261214T000000Z-abcdef",
        type="fact",
        scope="project",
        title=title,
        tags=(),
        source="user",
        trust="confirmed",
        created="2026-12-14T00:00:00Z",
        updated="2026-12-14T00:00:00Z",
        valid_to=None,
        supersedes=(),
        content_hash="0" * 64,
        body=body,
        files=files,
    )


class EvidencePathExtractionTests(unittest.TestCase):
    def test_rejects_scoped_npm_names_enums_and_prose_slashes_while_keeping_real_and_stale_paths(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            project = Path(raw) / "repo"
            git_repo(project, None)
            _write_files(
                project,
                {
                    "services/webhooks/circuit_breaker.py": "class CircuitBreaker:\n    def allow(self): return True\n",
                    "services/webhooks/signer.py": "def sign_payload(): return 'ok'\n",
                    ".agents/skills/alert-rule-ui/SKILL.md": "---\nname: alert-rule-ui\n---\n",
                    "docs/adr/ADR-001-signing.md": "# ADR 001\n",
                },
            )
            rec = _make_record(
                "Webhook & UI architecture notes",
                (
                    "Reuse @beaconops/alert-rules, @beaconops/console-ui, and @acme/rate-limiter. "
                    "CircuitBreaker transitions CLOSED/OPEN/HALF_OPEN and invoices use PENDING/PAID/VOID "
                    "over GET/POST requests with auth/session separation and CSV/Excel formatting. "
                    "Verified paths: services/webhooks/circuit_breaker.py, docs/adr/ADR-001-signing.md, "
                    "and skill dir .agents/skills/alert-rule-ui plus .agents/skills/alert-rule-ui/SKILL.md. "
                    "Retired file: services/webhooks/retry_queue.py and services/webhooks/old_worker.py. "
                    "Unsafe refs must be ignored: ../etc/passwd, /etc/shadow, .env, ~/.ssh/id_rsa."
                ),
            )
            ev = evidence.resolve_memory_evidence(project, [rec], max_verified=8, max_stale=8)
            verified_paths = {p.path for p in ev.verified}
            self.assertIn("services/webhooks/circuit_breaker.py", verified_paths)
            self.assertIn("docs/adr/ADR-001-signing.md", verified_paths)
            self.assertIn(".agents/skills/alert-rule-ui/SKILL.md", verified_paths)

            # Genuine stale references are preserved.
            self.assertEqual(
                set(ev.stale_refs),
                {"services/webhooks/retry_queue.py", "services/webhooks/old_worker.py"},
            )
            # Scoped npm names, uppercase enums, prose slashes, existing dirs, and unsafe paths never appear as stale.
            for false_ref in (
                "beaconops/alert-rules",
                "beaconops/console-ui",
                "acme/rate-limiter",
                "CLOSED/OPEN/HALF_OPEN",
                "PENDING/PAID/VOID",
                "GET/POST",
                "auth/session",
                "CSV/Excel",
                "agents/skills/alert-rule-ui",
                ".agents/skills/alert-rule-ui",
                "../etc/passwd",
                "/etc/shadow",
                ".env",
            ):
                self.assertNotIn(false_ref, ev.stale_refs)

    def test_explicit_file_metadata_still_flags_missing_and_rejects_unsafe_paths(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            project = Path(raw) / "repo"
            git_repo(project, None)
            _write_files(project, {"src/app.py": "def run(): return 1\n"})
            rec = _make_record("Explicit missing metadata", "Check module.", files=("src/app.py", "src/removed_mod.py"))
            ev = evidence.resolve_memory_evidence(project, [rec])
            self.assertEqual([p.path for p in ev.verified], ["src/app.py"])
            self.assertEqual(ev.stale_refs, ("src/removed_mod.py",))


class DiscoverOptimizationAndConstraintsTests(unittest.TestCase):
    def test_quick_profile_preserves_readiness_gaps_tooling_packages_and_constraints_within_1750(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "monorepo"
            git_repo(project, None)
            _write_files(
                project,
                {
                    "package.json": json.dumps(
                        {
                            "name": "beaconops-monorepo",
                            "workspaces": ["packages/*"],
                            "scripts": {"build": "vite build", "test:e2e": "playwright test", "typecheck": "tsc --noEmit"},
                            "devDependencies": {
                                "@playwright/test": "^1.48.0",
                                "typescript": "^5.6.0",
                                "vite": "^5.4.0",
                            },
                        }
                    ),
                    "playwright.config.ts": "export default { testDir: 'tests/e2e' };\n",
                    "packages/alert-rules/package.json": json.dumps({"name": "@beaconops/alert-rules"}),
                    "packages/alert-rules/src/index.ts": "export function evaluateAlertRule() { return true; }\n",
                    "packages/console-ui/package.json": json.dumps(
                        {"name": "@beaconops/console-ui", "dependencies": {"react": "^18.3.1"}}
                    ),
                    "packages/console-ui/src/AlertRuleBuilder.tsx": "export function AlertRuleBuilder() { return null; }\n",
                    "packages/incident-client/package.json": json.dumps({"name": "@beaconops/incident-client"}),
                    "packages/incident-client/src/session.ts": "export function fetchSessionToken() { return ''; }\n",
                    "packages/cli-tools/package.json": json.dumps({"name": "@beaconops/cli-tools"}),
                    "packages/cli-tools/src/cli.ts": "export function runCli() { return 0; }\n",
                    ".agents/skills/alert-rule-ui/SKILL.md": "---\nname: alert-rule-ui\ndescription: Alert rule builder UI.\n---\n",
                    ".agents/skills/playwright-verify/SKILL.md": "---\nname: playwright-verify\ndescription: Playwright browser verification.\n---\n",
                    "tests/test_smoke.py": "def test_ok(): pass\n",
                    "AGENTS.md": STUB + "\n",
                },
            )
            subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
            init_project(home, project, share_with=None, stamp="2026-12-14T00:00:00Z")
            for title, body, files in (
                (
                    "Alert rule workspace reuse",
                    "Reuse @beaconops/alert-rules, @beaconops/console-ui, and @beaconops/incident-client.",
                    ("packages/alert-rules/src/index.ts", "packages/console-ui/src/AlertRuleBuilder.tsx"),
                ),
                (
                    "Incident client session boundary",
                    "Keep auth/session helpers in packages/incident-client/src/session.ts separate from pure rules.",
                    ("packages/incident-client/src/session.ts",),
                ),
            ):
                cmd = ["remember", "--project", "--path", str(project), "--type", "decision", "--title", title]
                for f in files:
                    cmd += ["--file", f]
                cmd.append(body)
                res = run_cli(home, cmd)
                self.assertEqual(res.returncode, Exit.OK, res.stderr)

            # Explicit constraints provided -> preserved in report and rendered text.
            task = (
                "Plan a read-only Alert Rule Builder UI panel reusing @beaconops/alert-rules and @beaconops/console-ui "
                "with Playwright browser verification, without installing dependencies or network requests."
            )
            rep = unified.analyze(home, project, task=task, profile="quick")
            txt = unified.render(rep, as_json=False)
            js = unified.render(rep, as_json=True)

            self.assertLessEqual(len(txt), 1750)
            self.assertLessEqual(len(js), 1750)
            self.assertEqual(rep["task_class"], "feature planning")
            self.assertTrue(rep["read_only"])
            self.assertEqual(rep.get("secondary_intents"), ["browser-verification"])
            self.assertEqual(rep.get("constraints"), ["read-only", "no-install", "no-network"])
            self.assertIn("Constraints: no-install, no-network", txt)
            self.assertIn("Tooling:", txt)
            self.assertIn("Readiness gaps:", txt)
            self.assertIn("node_modules missing", txt)
            self.assertIn("react-dom not listed", txt)
            self.assertIn("index.html mount missing", txt)
            self.assertIn("@beaconops/alert-rules", txt)
            self.assertIn("@beaconops/console-ui", txt)
            self.assertIn("@beaconops/incident-client", txt)
            self.assertNotIn("Stale refs", txt)
            # Deduplication: workspace packages & matching project workflow skill not repeated in Existing line.
            existing_line = next((line for line in txt.splitlines() if line.startswith("Existing:")), "")
            self.assertNotIn("workspace packages:", existing_line)
            self.assertNotIn("matching project workflow skill", existing_line)

            # When constraints are omitted by the caller, Owlog does NOT fabricate them.
            unconstrained = unified.analyze(home, project, task="Implement a React Alert Rule Builder panel", profile="quick")
            self.assertEqual(unconstrained["task_class"], "feature implementation")
            self.assertFalse(unconstrained["read_only"])
            self.assertNotIn("constraints", unconstrained)
            self.assertNotIn("Constraints:", unified.render(unconstrained, as_json=False))

    def test_simple_task_abstention_preserved_and_stub_within_644_chars(self) -> None:
        from owlog.stub import launcher_path

        # Path-invariant zero-growth check: stub body excluding checkout-specific launcher path <= 597 chars.
        self.assertLessEqual(len(STUB) - len(str(launcher_path())), 597)
        self.assertIn('discover --task "<task>" +constraints', STUB)
        should_recall, should_save, _reason = policy.advise(
            "Implement a small format_duration_ms helper function in one file with unit tests"
        )
        self.assertFalse(should_recall)
        self.assertFalse(should_save)


class CheckpointCliUsabilityTests(unittest.TestCase):
    def test_aliases_and_concise_actionable_error_hints(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "repo"
            git_repo(project, None)
            _write_files(project, {"src/quota.py": "def check_quota(): return True\n"})
            subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
            init_project(home, project, share_with=None, stamp="2026-12-14T00:00:00Z")

            saved = run_cli(
                home,
                [
                    "checkpoint",
                    "save",
                    "--path",
                    str(project),
                    "--id-only",
                    "--phase",
                    "Phase 10.2I",
                    "--current-task",
                    "Sliding window quota",
                    "--next-action",
                    "Run regression suite",
                    "--file",
                    "src/quota.py",
                ],
            )
            self.assertEqual(saved.returncode, Exit.OK, saved.stderr)
            cid = saved.stdout.strip()
            self.assertTrue(cid)
            latest = checkpoint.latest(home, project)
            self.assertIsNotNone(latest)
            assert latest is not None
            self.assertEqual(latest["current_task"], "Sliding window quota")
            self.assertEqual(latest["next_action"], "Run regression suite")

            # Recoverable flag mistake prints concise actionable hint instead of full help dump.
            bad = run_cli(
                home,
                [
                    "checkpoint",
                    "save",
                    "--path",
                    str(project),
                    "--files",
                    "src/quota.py",
                    "--tests",
                    "pytest :: pass",
                ],
            )
            self.assertEqual(bad.returncode, 2)
            self.assertLess(len(bad.stderr), 450)
            self.assertIn("Hint: checkpoint save flags:", bad.stderr)
            self.assertIn("--task/--current-task", bad.stderr)
            self.assertIn("--next/--next-action", bad.stderr)
            self.assertIn("--files -> use repeatable --file", bad.stderr)
            self.assertIn("--tests -> use repeatable --test-result", bad.stderr)


class RecallRobustnessAndHoldoutTests(unittest.TestCase):
    def test_hyphenated_compounds_signing_signature_and_order_invariance_preserve_anchors_and_precision(self) -> None:
        # Exact anchor boundary checks.
        self.assertEqual(query.exact_anchors(("dead-letter", "rate-limiter", "half-open")), ())
        self.assertEqual(query.exact_anchors(("phase-9", "ADR-001", "v2.1", "format_duration_ms", "c++")), (
            "phase-9", "adr-001", "v2.1", "format_duration_ms", "c++"
        ))

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "webhooks"
            git_repo(project, None)
            _write_files(
                project,
                {
                    "services/webhooks/dispatcher.py": "def dispatch(): return True\n",
                    "services/webhooks/dead_letter.py": "def enqueue_dead_letter(): return True\n",
                    "services/webhooks/circuit_breaker.py": "class CircuitBreaker:\n    pass\n",
                    "services/webhooks/signer.py": "def sign_payload(): return 'sig'\n",
                },
            )
            subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
            reg = init_project(home, project, share_with=None, stamp="2026-12-14T00:00:00Z")

            for title, body, tags, files, source in (
                (
                    "Webhook retry queue retirement and dead-letter handling",
                    "Retired services/webhooks/retry_queue.py; use services/webhooks/dispatcher.py and services/webhooks/dead_letter.py.",
                    ("webhooks", "dead-letter"),
                    ("services/webhooks/dispatcher.py", "services/webhooks/dead_letter.py"),
                    "user",
                ),
                (
                    "Webhook circuit breaker state transitions",
                    "CircuitBreaker uses CLOSED/OPEN/HALF_OPEN in services/webhooks/circuit_breaker.py.",
                    ("webhooks", "circuit-breaker"),
                    ("services/webhooks/circuit_breaker.py",),
                    "user",
                ),
                (
                    "Webhook signing and retry freshness invariants",
                    "Each retry attempt must re-sign payload with a fresh timestamp in services/webhooks/signer.py.",
                    ("webhooks", "signing", "retry"),
                    ("services/webhooks/signer.py",),
                    "user",
                ),
                (
                    "Unconfirmed agent observation on signing",
                    "Agent noticed webhook signing timestamp drift during retry.",
                    ("webhooks", "signing"),
                    ("services/webhooks/signer.py",),
                    "agent",
                ),
            ):
                cmd = [
                    "remember", "--project", "--path", str(project),
                    "--type", "decision" if source == "user" else "fact",
                    "--source", source,
                    "--title", title,
                ]
                for t in tags:
                    cmd += ["--tag", t]
                for f in files:
                    cmd += ["--file", f]
                cmd.append(body)
                self.assertEqual(run_cli(home, cmd).returncode, Exit.OK)

            q1 = search.recall(
                home, "webhook signature circuit breaker dead-letter retry",
                project_id=reg.project_id, global_only=False, include_global=False, budget=3200, project_root=project,
            )
            q2 = search.recall(
                home, "retry dead-letter breaker circuit signature webhook",
                project_id=reg.project_id, global_only=False, include_global=False, budget=3200, project_root=project,
            )
            q3 = search.recall(
                home, "webhook delivery signing circuit breaker dead letter",
                project_id=reg.project_id, global_only=False, include_global=False, budget=3200, project_root=project,
            )
            self.assertEqual(q1.records, 3)
            self.assertEqual(set(q1.included_ids), set(q2.included_ids))
            self.assertEqual(q1.included_ids, q2.included_ids)
            self.assertEqual(set(q1.included_ids), set(q3.included_ids))
            self.assertEqual(q1.stale_refs, ("services/webhooks/retry_queue.py",))
            self.assertEqual(
                set(q1.verified_files),
                {
                    "services/webhooks/circuit_breaker.py",
                    "services/webhooks/dead_letter.py",
                    "services/webhooks/dispatcher.py",
                    "services/webhooks/signer.py",
                },
            )
            # Provenance boundary: default recall never promotes agent observations.
            self.assertNotIn("Unconfirmed agent observation", q1.text)
            with_obs = search.recall(
                home, "webhook signature retry",
                project_id=reg.project_id, global_only=False, include_global=False,
                include_observed=True, budget=3200, project_root=project,
            )
            self.assertIn("Unconfirmed agent observation", with_obs.text)

            # Unrelated distractor returns zero notes.
            none_hit = search.recall(
                home, "kubernetes helm terraform ingress",
                project_id=reg.project_id, global_only=False, include_global=False, budget=3200, project_root=project,
            )
            self.assertEqual(none_hit.records, 0)

    def test_unseen_holdout_billing_rate_limiter_scenario(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            holdout = root / "acme-billing"
            git_repo(holdout, None)
            _write_files(
                holdout,
                {
                    "services/billing/invoice.py": "def finalize_invoice(): return 'PAID'\n",
                    "services/billing/rate_limiter.py": "def enforce_rate_limit(): return True\n",
                },
            )
            subprocess.run(["git", "add", "-A"], cwd=holdout, check=True, capture_output=True)
            reg = init_project(home, holdout, share_with=None, stamp="2026-12-14T00:00:00Z")
            self.assertEqual(
                run_cli(
                    home,
                    [
                        "remember", "--project", "--path", str(holdout), "--type", "fact",
                        "--title", "Billing invoice state machine and rate-limiter architecture",
                        "--tag", "billing", "--tag", "rate-limiter",
                        "--file", "services/billing/invoice.py",
                        "Invoice transitions PENDING/PAID/VOID in services/billing/invoice.py; @acme/billing-ui uses @acme/rate-limiter; retired services/billing/old_queue.py.",
                    ],
                ).returncode,
                Exit.OK,
            )
            self.assertEqual(
                run_cli(
                    home,
                    [
                        "remember", "--project", "--path", str(holdout), "--type", "decision",
                        "--title", "Rate limiter request signing policy",
                        "--tag", "rate-limiter", "--tag", "signing",
                        "--file", "services/billing/rate_limiter.py",
                        "Requests in services/billing/rate_limiter.py require per-attempt signing freshness.",
                    ],
                ).returncode,
                Exit.OK,
            )

            res = search.recall(
                home, "billing signature rate-limiter invoice",
                project_id=reg.project_id, global_only=False, include_global=False, budget=3200, project_root=holdout,
            )
            self.assertEqual(res.records, 2)
            self.assertEqual(
                set(res.verified_files),
                {"services/billing/invoice.py", "services/billing/rate_limiter.py"},
            )
            self.assertEqual(res.stale_refs, ("services/billing/old_queue.py",))


if __name__ == "__main__":
    unittest.main()
