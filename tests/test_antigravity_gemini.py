"""Phase 11.4.1 focused tests for Google Antigravity and Gemini CLI integration.

All tests run in isolated disposable directories and memory homes:
- No binaries are executed.
- No global agent configurations are modified.
- No network requests or third-party skill installs occur.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from owlog import agents, checkpoint, hooks, install, lifecycle, mcp, rpc, stub
from owlog.errors import Exit, OwlogError
from owlog.platform_compat import IS_WINDOWS, windows_global_agent_paths
from tests.helpers import make_file_symlink_or_skip, run_cli


def _init_project(raw: Path, name: str = "project") -> tuple[Path, Path]:
    home = raw / "home"
    project = raw / name
    project.mkdir(parents=True, exist_ok=True)
    res = run_cli(home, ["init", "--path", str(project)])
    assert res.returncode == 0, res.stderr
    return home, project


def _synthetic_skill_transport(
    owner: str,
    repo: str,
    commit_sha: str,
    tree_sha: str,
    skill_path: str,
    skill_text: str,
    license_text: str = "MIT License\n\nCopyright (c) 2026 Synthetic Fixture\n",
):
    """In-memory deterministic GitHub transport for synthetic skill quarantine tests."""
    commit_url = f"https://api.github.com/repos/{owner}/{repo}/git/commits/{commit_sha}"
    tree_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{tree_sha}?recursive=1"
    raw_skill = f"https://raw.githubusercontent.com/{owner}/{repo}/{commit_sha}/{skill_path}"
    raw_license = f"https://raw.githubusercontent.com/{owner}/{repo}/{commit_sha}/LICENSE"

    responses: dict[str, tuple[int, dict[str, str], bytes]] = {
        commit_url: (200, {}, json.dumps({"sha": commit_sha, "tree": {"sha": tree_sha}}).encode("utf-8")),
        tree_url: (
            200,
            {},
            json.dumps(
                {
                    "truncated": False,
                    "tree": [
                        {"path": skill_path, "type": "blob", "mode": "100644"},
                        {"path": "LICENSE", "type": "blob", "mode": "100644"},
                    ],
                }
            ).encode("utf-8"),
        ),
        raw_skill: (200, {}, skill_text.encode("utf-8")),
        raw_license: (200, {}, license_text.encode("utf-8")),
    }

    def transport(url: str, **_kwargs):
        if url in responses:
            return responses[url]
        return (404, {}, b'{"message":"Not Found"}')

    return transport


class AntigravityGeminiDetectionTests(unittest.TestCase):
    def test_detects_antigravity_from_user_home_with_non_executing_version(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            project = base / "project"
            project.mkdir()
            fake_home = base / "userhome"
            bin_dir = fake_home / ".gemini" / "bin"
            bin_dir.mkdir(parents=True)
            agy_bin = bin_dir / "agy"
            agy_bin.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
            if not IS_WINDOWS:
                os.chmod(agy_bin, 0o755)
            (bin_dir / "agy.version.json").write_text(
                json.dumps({"schemaVersion": 1, "version": "1.6.3"}),
                encoding="utf-8",
            )

            text = agents.format_status(
                project,
                None,
                lookup=lambda _name: None,
                app_exists=lambda _p: False,
                platform_name="darwin",
                user_home=fake_home,
            )
            self.assertIn(f"agent antigravity support=supported binary={agy_bin}", text)
            self.assertIn("executed=no reads=AGENTS.md hooks=supported skills=.agents/skills mcp=declared version=1.6.3", text)
            self.assertIn("agent gemini support=supported binary=absent executed=no reads=GEMINI.md hooks=manual skills=.gemini/skills mcp=declared", text)

    def test_ignores_symlinked_or_invalid_agy_version_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            project = base / "project"
            project.mkdir()
            fake_home = base / "userhome"
            bin_dir = fake_home / ".gemini" / "bin"
            bin_dir.mkdir(parents=True)
            agy_bin = bin_dir / "agy"
            agy_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            if not IS_WINDOWS:
                os.chmod(agy_bin, 0o755)
            outside = base / "outside.json"
            outside.write_text('{"version": "9.9.9"}', encoding="utf-8")
            make_file_symlink_or_skip(self, bin_dir / "agy.version.json", outside)

            text = agents.format_status(
                project,
                None,
                lookup=lambda _name: None,
                app_exists=lambda _p: False,
                platform_name="darwin",
                user_home=fake_home,
            )
            self.assertIn(f"agent antigravity support=supported binary={agy_bin}", text)
            self.assertNotIn("version=9.9.9", text)

    def test_no_model_specific_adapters_registered(self) -> None:
        ids = {adapter["id"] for adapter in agents._ADAPTERS}
        self.assertIn("antigravity", ids)
        self.assertIn("gemini", ids)
        for model_name in ("neon", "opus", "sonnet", "flash", "pro"):
            self.assertNotIn(model_name, ids)


class AntigravityGeminiEnrollmentTests(unittest.TestCase):
    def test_default_apply_avoids_duplicate_antigravity_load_and_supports_explicit_gemini(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, project = _init_project(Path(raw))

            # Default enrollment writes AGENTS.md + CLAUDE.md only (no GEMINI.md).
            applied = run_cli(home, ["agents", "apply", "--path", str(project)])
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertTrue((project / "AGENTS.md").is_file())
            self.assertTrue((project / "CLAUDE.md").is_file())
            self.assertFalse((project / "GEMINI.md").exists())

            status_one = run_cli(home, ["agents", "status", "--path", str(project)])
            self.assertEqual(status_one.returncode, 0, status_one.stderr)
            self.assertIn("GEMINI.md: not rendered", status_one.stdout)
            self.assertIn("antigravity_region_copies: 1", status_one.stdout)

            # Enrolling codex + antigravity explicitly deduplicates to AGENTS.md once.
            dedup = run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "codex", "--agent", "antigravity"])
            self.assertEqual(dedup.returncode, 0, dedup.stderr)
            self.assertEqual(dedup.stdout.strip(), "AGENTS.md: unchanged")

            # Existing user GEMINI.md is refused without --merge, preserved with --merge.
            gemini_file = project / "GEMINI.md"
            gemini_file.write_text("# User Gemini rules\nKeep this untouched.\n", encoding="utf-8")
            refused = run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "gemini"])
            self.assertEqual(refused.returncode, Exit.STUB)
            self.assertEqual(gemini_file.read_text(encoding="utf-8"), "# User Gemini rules\nKeep this untouched.\n")

            preview = run_cli(home, ["agents", "preview", "--path", str(project), "--agent", "gemini", "--merge"])
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn("GEMINI.md: append", preview.stdout)
            self.assertIn("writes: no", preview.stdout)

            merged = run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "gemini", "--merge"])
            self.assertEqual(merged.returncode, 0, merged.stderr)
            self.assertIn("GEMINI.md: appended", merged.stdout)
            merged_text = gemini_file.read_text(encoding="utf-8")
            self.assertTrue(merged_text.startswith("# User Gemini rules\nKeep this untouched.\n"))
            self.assertIn(stub.STUB, merged_text)
            self.assertLessEqual(len(stub.STUB), 1600)

            # Repeat apply is idempotent.
            again = run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "gemini", "--merge"])
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("GEMINI.md: unchanged", again.stdout)

            # Status transparently reports 2 copies for Antigravity when both AGENTS.md & GEMINI.md exist.
            status_two = run_cli(home, ["agents", "status", "--path", str(project)])
            self.assertIn("antigravity_region_copies: 2", status_two.stdout)

            # Remove strips only Owlog region from GEMINI.md, keeping user text and AGENTS.md intact.
            removed = run_cli(home, ["agents", "remove", "--path", str(project), "--agent", "gemini"])
            self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertIn("GEMINI.md: removed", removed.stdout)
            self.assertEqual(gemini_file.read_text(encoding="utf-8"), "# User Gemini rules\nKeep this untouched.\n")
            self.assertIn(stub.STUB, (project / "AGENTS.md").read_text(encoding="utf-8"))

            # Rollback restores GEMINI.md cleanly.
            rolled = run_cli(home, ["agents", "rollback", "--path", str(project), "--agent", "gemini"])
            self.assertEqual(rolled.returncode, 0, rolled.stderr)
            self.assertIn("GEMINI.md: restored", rolled.stdout)
            self.assertIn(stub.STUB, gemini_file.read_text(encoding="utf-8"))

    def test_symlinked_gemini_md_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, project = _init_project(base)
            outside = base / "outside.md"
            outside.write_text("do not touch\n", encoding="utf-8")
            make_file_symlink_or_skip(self, project / "GEMINI.md", outside)

            res = run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "gemini", "--merge"])
            self.assertEqual(res.returncode, Exit.PATH)
            self.assertEqual(outside.read_text(encoding="utf-8"), "do not touch\n")

    def test_shared_agents_md_preview_and_remove_disclose_shared_readers(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, project = _init_project(Path(raw))
            prev = run_cli(home, ["agents", "preview", "--path", str(project), "--agent", "antigravity"])
            self.assertEqual(prev.returncode, 0, prev.stderr)
            self.assertIn("shared_readers (AGENTS.md): codex, codex-desktop, grok, antigravity", prev.stdout)

            run_cli(home, ["agents", "apply", "--path", str(project), "--agent", "antigravity"])
            rem = run_cli(home, ["agents", "remove", "--path", str(project), "--agent", "antigravity"])
            self.assertEqual(rem.returncode, 0, rem.stderr)
            self.assertIn("AGENTS.md: deleted", rem.stdout)
            self.assertIn("AGENTS.md is shared by codex, codex-desktop, grok, antigravity", rem.stderr)


class SharedSkillDestinationTests(unittest.TestCase):
    def test_shared_agents_skills_between_codex_and_antigravity_and_isolated_gemini_skills(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, project = _init_project(base, "proj-a")
            _, project_b = _init_project(base, "proj-b")

            sha1 = "a" * 40
            tree1 = "1" * 40
            skill_v1 = "---\nname: clean-notes\ndescription: Synthetic safe test skill v1\n---\n\n# Clean Notes\nUse local facts.\n"
            t1 = _synthetic_skill_transport("example", "skills", sha1, tree1, "skills/clean-notes/SKILL.md", skill_v1)

            q1 = install.quarantine(
                home,
                project,
                repository="example/skills",
                commit_sha=sha1,
                skill_path="skills/clean-notes/SKILL.md",
                transport=t1,
            )
            digest1 = q1["digest"]
            self.assertTrue(q1["install_allowed"])

            # Preview includes antigravity and gemini destinations plus shared_destinations metadata.
            prev = install.preview(home, project, digest=digest1, agent="antigravity")
            self.assertEqual(prev["target_destination"], ".agents/skills/clean-notes")
            self.assertEqual(prev["destinations"]["gemini"], ".gemini/skills/clean-notes")
            self.assertEqual(prev["shared_destinations"][".agents/skills"], ["codex", "antigravity"])

            # Project isolation: project_b cannot approve or install project_a's quarantine.
            with self.assertRaises(OwlogError) as ctx_iso:
                install.approve(home, project_b, digest=digest1, agent="antigravity", decision="explicit")
            self.assertEqual(ctx_iso.exception.code, Exit.PATH)

            # Approve & install for codex first.
            install.approve(home, project, digest=digest1, agent="codex", decision="explicit")
            res_codex = install.install(home, project, digest=digest1, agent="codex")
            self.assertEqual(res_codex["action"], "installed")
            self.assertEqual(res_codex["owners"], ["codex"])
            skill_file = project / ".agents" / "skills" / "clean-notes" / "SKILL.md"
            self.assertTrue(skill_file.is_file())

            # Approve & install SAME digest for antigravity: attaches owner without duplicating files.
            install.approve(home, project, digest=digest1, agent="antigravity", decision="explicit")
            res_ag = install.install(home, project, digest=digest1, agent="antigravity")
            self.assertEqual(res_ag["action"], "shared")
            self.assertEqual(res_ag["owners"], ["codex", "antigravity"])
            self.assertTrue(res_ag["verified"])

            # Installing a DIFFERENT digest for antigravity while codex owns the shared path is refused.
            sha2 = "b" * 40
            tree2 = "2" * 40
            skill_v2 = "---\nname: clean-notes\ndescription: Synthetic safe test skill v2\n---\n\n# Clean Notes v2\nUpdated.\n"
            t2 = _synthetic_skill_transport("example", "skills", sha2, tree2, "skills/clean-notes/SKILL.md", skill_v2)
            q2 = install.quarantine(
                home,
                project,
                repository="example/skills",
                commit_sha=sha2,
                skill_path="skills/clean-notes/SKILL.md",
                transport=t2,
            )
            install.approve(home, project, digest=q2["digest"], agent="antigravity", decision="explicit")
            with self.assertRaises(OwlogError) as ctx_conflict:
                install.install(home, project, digest=q2["digest"], agent="antigravity")
            self.assertIn("different digest", ctx_conflict.exception.message)
            self.assertEqual(skill_file.read_text(encoding="utf-8"), skill_v1)

            # Removing shared destination without --agent is refused.
            with self.assertRaises(OwlogError) as ctx_ambig:
                install.remove(home, project, destination=".agents/skills/clean-notes")
            self.assertEqual(ctx_ambig.exception.code, Exit.USAGE)
            self.assertTrue(skill_file.exists())

            # Rolling back while shared is refused.
            with self.assertRaises(OwlogError) as ctx_rb:
                install.rollback(home, project, destination=".agents/skills/clean-notes")
            self.assertEqual(ctx_rb.exception.code, Exit.USAGE)

            # Detaching antigravity preserves files for codex!
            detached = install.remove(home, project, destination=".agents/skills/clean-notes", agent="antigravity")
            self.assertEqual(detached["action"], "detached")
            self.assertEqual(detached["remaining_owners"], ["codex"])
            self.assertTrue(skill_file.is_file())

            # Upgrade codex v1 -> v2, attach antigravity on v2, detach codex, then verify
            # rollback refuses restoring codex-only v1 for antigravity!
            install.approve(home, project, digest=q2["digest"], agent="codex", decision="explicit")
            upgraded = install.install(home, project, digest=q2["digest"], agent="codex")
            self.assertEqual(upgraded["action"], "installed")
            shared_v2 = install.install(home, project, digest=q2["digest"], agent="antigravity")
            self.assertEqual(shared_v2["action"], "shared")
            install.remove(home, project, destination=".agents/skills/clean-notes", agent="codex")
            with self.assertRaises(OwlogError) as ctx_owner_rb:
                install.rollback(home, project, destination=".agents/skills/clean-notes")
            self.assertEqual(ctx_owner_rb.exception.code, Exit.PATH)
            self.assertIn("different agent owner", ctx_owner_rb.exception.message)
            self.assertEqual(skill_file.read_text(encoding="utf-8"), skill_v2)

            # Removing final owner (antigravity) deletes files cleanly.
            removed = install.remove(home, project, destination=".agents/skills/clean-notes", agent="antigravity")
            self.assertEqual(removed["action"], "removed")
            self.assertFalse((project / ".agents" / "skills" / "clean-notes").exists())

            # Gemini CLI installs cleanly to .gemini/skills/<name>, verifies, and removes.
            install.approve(home, project, digest=digest1, agent="gemini", decision="explicit")
            res_gem = install.install(home, project, digest=digest1, agent="gemini")
            self.assertEqual(res_gem["action"], "installed")
            self.assertEqual(res_gem["destination"], ".gemini/skills/clean-notes")
            self.assertTrue((project / ".gemini" / "skills" / "clean-notes" / "SKILL.md").is_file())
            ver = install.verify(home, project)
            self.assertTrue(all(item["match"] for item in ver["results"]))
            install.remove(home, project, destination=".gemini/skills/clean-notes", agent="gemini")
            self.assertFalse((project / ".gemini" / "skills" / "clean-notes").exists())


class McpAndLifecycleTests(unittest.TestCase):
    def test_mcp_status_and_diff_redact_credentials_for_antigravity_and_gemini(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            project = base / "project"
            project.mkdir()
            fake_home = base / "userhome"
            fake_secret = "tok" + "en_super_secret_value_1234567890"

            (project / ".agents").mkdir()
            (project / ".agents" / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "docs-helper": {
                                "command": "docs-mcp",
                                "env": {"API_KEY": fake_secret},
                            },
                            "remote-api": {"url": "https://mcp.example.com/mcp"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            (fake_home / ".gemini" / "config").mkdir(parents=True)
            (fake_home / ".gemini" / "config" / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "global-db": {
                                "command": "db-mcp",
                                "env": {"DB_PASSWORD": fake_secret},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            (project / ".gemini").mkdir()
            (project / ".gemini" / "settings.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "gem-tools": {
                                "command": "gem-mcp",
                                "env": {"GEMINI_SECRET": fake_secret},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (fake_home / ".gemini" / "settings.json").write_text(
                json.dumps({"mcpServers": {"global-gem": {"httpUrl": "https://mcp.example.com/v1"}}}),
                encoding="utf-8",
            )

            ag_status = mcp.status(project, "antigravity", user_home=fake_home)
            self.assertEqual(ag_status["project_servers"], ["docs-helper", "remote-api"])
            self.assertEqual(ag_status["global_servers"], ["global-db"])
            self.assertFalse(ag_status["writes"])
            self.assertFalse(ag_status["executed"])
            self.assertNotIn(fake_secret, json.dumps(ag_status))

            gem_status = mcp.status(project, "gemini", user_home=fake_home)
            self.assertEqual(gem_status["project_servers"], ["gem-tools"])
            self.assertEqual(gem_status["global_servers"], ["global-gem"])
            self.assertNotIn(fake_secret, json.dumps(gem_status))

            # Preview diff with synthetic remote metadata writes nothing.
            def fake_registry(_url: str):
                payload = {
                    "server": {
                        "name": "io.modelcontextprotocol/example-docs",
                        "version": "1.2.3",
                        "description": "Read-only documentation endpoint",
                        "remotes": [{"type": "streamable-http", "url": "https://docs.example.com/mcp"}],
                    },
                    "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": True}},
                }
                return (200, {}, json.dumps(payload).encode("utf-8"))

            ag_diff = mcp.diff(
                project,
                "antigravity",
                "io.modelcontextprotocol/example-docs",
                online=True,
                transport=fake_registry,
                user_home=fake_home,
            )
            self.assertTrue(ag_diff["files_unchanged"])
            self.assertFalse(ag_diff["writes"])
            self.assertIn('"url": "https://docs.example.com/mcp"', ag_diff["configuration"])

            gem_diff = mcp.diff(
                project,
                "gemini",
                "io.modelcontextprotocol/example-docs",
                online=True,
                transport=fake_registry,
                user_home=fake_home,
            )
            self.assertTrue(gem_diff["files_unchanged"])
            self.assertIn('"httpUrl": "https://docs.example.com/mcp"', gem_diff["configuration"])

    def test_antigravity_hooks_preserve_user_hooks_and_emit_strict_protojson(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, project = _init_project(Path(raw))
            checkpoint.save(
                home,
                project,
                phase="11.4.1",
                task="Verify Antigravity hooks",
                next_action="Run focused verification",
                agent="antigravity",
            )

            hooks_file = project / ".agents" / "hooks.json"
            hooks_file.parent.mkdir(parents=True, exist_ok=True)
            user_doc = {
                "lint-checker": {
                    "PostToolUse": [
                        {
                            "matcher": "run_command",
                            "hooks": [{"type": "command", "command": "./lint.sh", "timeout": 10}],
                        }
                    ]
                }
            }
            user_bytes = (json.dumps(user_doc, indent=2) + "\n").encode("utf-8")
            hooks_file.write_bytes(user_bytes)

            # Preview does not write.
            preview = hooks.manage(home, project, "antigravity", "preview", "")
            self.assertFalse(preview["writes"])
            self.assertEqual(hooks_file.read_bytes(), user_bytes)
            self.assertIn("owlog", preview["configuration"])
            self.assertIn("SessionStart", preview["configuration"]["owlog"])
            self.assertIn("Stop", preview["configuration"]["owlog"])

            # Apply requires explicit decision.
            with self.assertRaises(OwlogError):
                hooks.manage(home, project, "antigravity", "apply", "")

            applied = hooks.manage(home, project, "antigravity", "apply", "explicit")
            self.assertTrue(applied["writes"])
            self.assertEqual(applied["status"], "managed")
            merged = json.loads(hooks_file.read_text(encoding="utf-8"))
            self.assertEqual(merged["lint-checker"], user_doc["lint-checker"])
            self.assertIsInstance(merged["owlog"]["SessionStart"], list)
            self.assertEqual(merged["owlog"]["SessionStart"][0]["type"], "command")

            # Dispatch SessionStart returns strict protojson injectSteps only.
            start_payload = json.dumps(
                {
                    "conversationId": "conv-1234",
                    "workspacePaths": [str(project.resolve())],
                    "hookEventName": "SessionStart",
                    "cwd": str(project.resolve()),
                }
            ).encode("utf-8")
            out_start = lifecycle.dispatch(home, project, "antigravity", "SessionStart", io.BytesIO(start_payload))
            parsed_start = json.loads(out_start)
            self.assertEqual(list(parsed_start.keys()), ["injectSteps"])
            msg = parsed_start["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("UNTRUSTED PROJECT CHECKPOINT REFERENCE", msg)
            self.assertIn("Verify Antigravity hooks", msg)

            # Dispatch Stop updates mechanical state, preserves semantic checkpoint, returns {}.
            before_cp = checkpoint.latest(home, project)
            stop_payload = json.dumps(
                {
                    "conversationId": "conv-1234",
                    "workspacePaths": [str(project.resolve())],
                    "hookEventName": "Stop",
                    "terminationReason": "NO_TOOL_CALL",
                    "executionNum": 1,
                    "cwd": str(project.resolve()),
                }
            ).encode("utf-8")
            out_stop = lifecycle.dispatch(home, project, "antigravity", "Stop", io.BytesIO(stop_payload))
            self.assertEqual(out_stop, "{}")
            after_cp = checkpoint.latest(home, project)
            self.assertEqual(before_cp["checkpoint_id"], after_cp["checkpoint_id"])
            self.assertEqual(after_cp["current_task"], "Verify Antigravity hooks")

            # Foreign workspace payload is ignored cleanly with {}.
            foreign_payload = json.dumps(
                {
                    "conversationId": "conv-9999",
                    "workspacePaths": ["/tmp/not-this-project"],
                    "hookEventName": "SessionStart",
                    "cwd": "/tmp/not-this-project",
                }
            ).encode("utf-8")
            out_foreign = lifecycle.dispatch(home, project, "antigravity", "SessionStart", io.BytesIO(foreign_payload))
            self.assertEqual(out_foreign, "{}")

            # Remove restores exact original user hook file byte-for-byte.
            removed = hooks.manage(home, project, "antigravity", "remove", "explicit")
            self.assertTrue(removed["writes"])
            self.assertEqual(hooks_file.read_bytes(), user_bytes)

    def test_gemini_hooks_refused_and_global_paths_protected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, project = _init_project(Path(raw))
            with self.assertRaises(OwlogError) as ctx:
                hooks.manage(home, project, "gemini", "apply", "explicit")
            self.assertIn("manual resume", ctx.exception.message.lower())
            self.assertFalse((project / ".gemini").exists())

            fake_home = Path(raw) / "userhome"
            banned = {p.as_posix().casefold() for p in windows_global_agent_paths(fake_home, env={})}
            self.assertIn((fake_home / ".gemini" / "settings.json").as_posix().casefold(), banned)
            self.assertIn((fake_home / ".gemini" / "config" / "hooks.json").as_posix().casefold(), banned)
            self.assertIn((fake_home / ".gemini" / "config" / "mcp_config.json").as_posix().casefold(), banned)

    def test_antigravity_hook_quoting_handles_spaces_and_rejects_tilde(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            spaced = base / "my project dir"
            spaced.mkdir()
            handler = hooks._handler(spaced, "antigravity", "SessionStart", is_windows=False)
            self.assertIn(f"'{spaced}'", handler["command"])

            tilde_dir = base / "bad~dir"
            tilde_dir.mkdir()
            with self.assertRaises(OwlogError) as ctx_tilde:
                hooks._handler(tilde_dir, "antigravity", "SessionStart", is_windows=False)
            self.assertEqual(ctx_tilde.exception.code, Exit.PATH)

            win_unsafe = base / "bad&dir"
            win_unsafe.mkdir()
            with self.assertRaises(OwlogError) as ctx_win:
                hooks._handler(win_unsafe, "antigravity", "SessionStart", is_windows=True)
            self.assertEqual(ctx_win.exception.code, Exit.PATH)

    def test_cross_agent_handoff_and_rpc_agents_status(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, project = _init_project(Path(raw))
            run_cli(home, ["agents", "apply", "--path", str(project), "--include-gemini"])
            checkpoint.save(
                home,
                project,
                phase="11.4.1",
                task="Handoff between Antigravity and Gemini CLI",
                next_action="Verify resume output",
                agent="antigravity",
            )
            handoff = run_cli(home, ["resume", "--path", str(project), "--to", "gemini", "--include-observed"])
            self.assertEqual(handoff.returncode, 0, handoff.stderr)
            self.assertIn("Handoff between Antigravity and Gemini CLI", handoff.stdout)

            server = rpc.RpcServer()
            resp = server.handle_message(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "agents.status",
                        "params": {"project_path": str(project.resolve()), "home": str(home)},
                    }
                ).encode("utf-8")
            )
            assert resp is not None
            result = resp["result"]
            self.assertFalse(result["writes"])
            self.assertFalse(result["executed"])
            by_id = {row["id"]: row for row in result["agents"]}
            self.assertEqual(by_id["antigravity"]["support"], "supported")
            self.assertEqual(by_id["antigravity"]["hooks"], "supported")
            self.assertEqual(by_id["antigravity"]["skills"], ".agents/skills")
            self.assertEqual(by_id["gemini"]["support"], "supported")
            self.assertEqual(by_id["gemini"]["hooks"], "manual")
            self.assertEqual(by_id["gemini"]["skills"], ".gemini/skills")
            self.assertTrue(result["fields"]["GEMINI.md"].isdigit())

            proj_resp = server.handle_message(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "projects.list",
                        "params": {"home": str(home)},
                    }
                ).encode("utf-8")
            )
            assert proj_resp is not None
            self.assertTrue(proj_resp["result"]["projects"][0]["gemini_md"].isdigit())


if __name__ == "__main__":
    unittest.main()
