"""Argument parsing for the Owlog commands."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from owlog import __version__
from owlog.agents import format_preview, format_status
from owlog.audit import append as audit_append
from owlog.bench import record as write_bench
from owlog.bench import record_context
from owlog.checkpoint import DEFAULT_BUDGET as CHECKPOINT_BUDGET
from owlog.checkpoint import HANDOFF_HOSTS
from owlog.checkpoint import handoff as checkpoint_handoff
from owlog.checkpoint import history as checkpoint_history
from owlog.checkpoint import latest as checkpoint_latest
from owlog.checkpoint import render as render_checkpoint
from owlog.checkpoint import render_compact as render_compact_checkpoint
from owlog.checkpoint import save as checkpoint_save
from owlog.context import AGENT_GUIDE, inspect_files, plan_context, render_stats
from owlog.discover import render as render_skills
from owlog.discover import suggest
from owlog.install import approve as approve_skill
from owlog.install import install as install_skill
from owlog.install import list_installed
from owlog.install import preview as preview_skill
from owlog.install import quarantine as quarantine_skill
from owlog.install import remove as remove_skill
from owlog.install import render as render_install
from owlog.install import rollback as rollback_skill
from owlog.install import verify as verify_skill
from owlog.mcp import diff as mcp_diff
from owlog.mcp import inspect_server
from owlog.mcp import render as render_mcp
from owlog.mcp import status as mcp_status
from owlog.mcp import suggest as suggest_mcp
from owlog.errors import Exit, OwlogError
from owlog.identity import init_project, load_bound_project, read_pointer_details, resolve_home_for_project
from owlog.lock import exclusive
from owlog.markdown import accepted_provenance
from owlog.index import rebuild as rebuild_index
from owlog.paths import project_db
from owlog.platform_compat import IS_WINDOWS, is_link_or_reparse
from owlog.policy import advise
from owlog.profiles import by_name
from owlog.search import recall
from owlog.security import refuse_overlapping_home, resolve_home, verify_memory_home
from owlog.session import load_ids, reset as reset_session, store_ids
from owlog.status import render as render_status
from owlog.store import ensure_home, remember
from owlog.stub import apply_managed, remove_managed, render as render_stub, rollback_managed

DEFAULT_BUDGET = 3200

_COMMAND_HINTS: dict[tuple[str, ...], str] = {
    (
        "checkpoint",
        "save",
    ): 'Hint: checkpoint save flags: --id-only, --phase, --task/--current-task, --next/--next-action, --completed, --incomplete, --file, --test-result "cmd :: result", --agent',
    (
        "remember",
    ): 'Hint: remember flags: --project|--global, --type preference|decision|fact|checkpoint|question, --title, --tag, --file, --source user|agent, "body"',
    (
        "recall",
    ): 'Hint: recall flags: "query" [--project|--global] [--include-observed] [--budget-chars N] [--path DIR]',
    (
        "discover",
    ): 'Hint: discover flags: --task "<task>" [--profile quick|standard|deep] [--online] [--json] [--path DIR]',
}
_CHECKPOINT_FLAG_TIPS: dict[str, str] = {
    "--files": "use repeatable --file <path>",
    "--tests": 'use repeatable --test-result "cmd :: result"',
    "--test": 'use repeatable --test-result "cmd :: result"',
    "--summary": "use --task/--current-task or repeatable --completed",
    "--notes": "use repeatable --completed or --incomplete",
    "--status": "use --phase or --task/--current-task",
    "--next-step": "use --next or --next-action",
}


class _OwlogParser(argparse.ArgumentParser):
    """ArgumentParser emitting concise actionable hints instead of full help dumps."""

    _active_argv: list[str] | None = None

    def parse_args(self, args=None, namespace=None):
        _OwlogParser._active_argv = list(sys.argv[1:] if args is None else args)
        try:
            return super().parse_args(args, namespace)
        finally:
            _OwlogParser._active_argv = None

    def error(self, message: str):
        cmd_key = self._detect_command_key()
        hint = _COMMAND_HINTS.get(cmd_key)
        if hint:
            prog = f"owlog {' '.join(cmd_key)}"
            extra = self._flag_tip(cmd_key, message)
            lines = [f"{prog}: error: {message}", hint]
            if extra:
                lines.append(extra)
            self.exit(2, "\n".join(lines) + "\n")
        super().error(message)

    def _detect_command_key(self) -> tuple[str, ...]:
        parts = self.prog.split()[1:]
        if tuple(parts[:2]) in _COMMAND_HINTS:
            return tuple(parts[:2])
        if tuple(parts[:1]) in _COMMAND_HINTS:
            return tuple(parts[:1])
        argv = _OwlogParser._active_argv or []
        pos: list[str] = []
        skip_next = False
        for tok in argv:
            if skip_next:
                skip_next = False
                continue
            if tok == "--home":
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            pos.append(tok)
            if len(pos) >= 2:
                break
        if tuple(pos[:2]) in _COMMAND_HINTS:
            return tuple(pos[:2])
        if tuple(pos[:1]) in _COMMAND_HINTS:
            return tuple(pos[:1])
        return ()

    @staticmethod
    def _flag_tip(cmd_key: tuple[str, ...], message: str) -> str:
        if cmd_key != ("checkpoint", "save"):
            return ""
        tips: list[str] = []
        for bad_flag, suggestion in _CHECKPOINT_FLAG_TIPS.items():
            if bad_flag in message:
                tips.append(f"{bad_flag} -> {suggestion}")
        return ("Did you mean: " + "; ".join(tips)) if tips else ""


def _configure_windows_stdio() -> None:
    if not IS_WINDOWS:
        return
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_windows_stdio()
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "hooks" and args.hook_action == "dispatch":
        from owlog.lifecycle import dispatch

        try:
            hook_home, _ = resolve_home_for_project(args.home, _requested(args.path))
            verify_memory_home(hook_home)
            text = dispatch(
                hook_home,
                _requested(args.path),
                args.agent,
                args.event,
                sys.stdin.buffer,
            )
        except OwlogError:
            text = "{}" if args.agent in {"codex", "antigravity"} else ""
        sys.stdout.write(text)
        if text and not text.endswith("\n"):
            sys.stdout.write("\n")
        return Exit.OK
    try:
        if args.command == "benchmark":
            return _benchmark(args)
        if args.command == "repos":
            return _repos(args)
        if args.command == "readiness":
            from owlog import readiness

            report = readiness.check(_requested(args.path))
            sys.stdout.write(readiness.render(report, as_json=args.as_json))
            return Exit.OK
        if args.command == "discover":
            from owlog.unified import analyze, render

            project_dir = _requested(args.path)
            disc_home, _ = resolve_home_for_project(args.home, project_dir)
            verify_memory_home(disc_home)
            report = analyze(disc_home, project_dir, task=args.task, online=args.online,
                             categories=tuple(args.category), profile=args.profile, agent=args.agent)
            sys.stdout.write(render(report, as_json=args.as_json))
            return Exit.OK
        if args.command == "context" and args.context_action == "guide":
            sys.stdout.write(AGENT_GUIDE)
            return Exit.OK
        home, home_source = _command_home(args)
        verify_memory_home(home)
        if args.command == "resume":
            from owlog import resume as resume_cmd

            report = resume_cmd.build(
                home,
                _requested(args.path),
                home_source=home_source,
                budget=args.budget_chars,
                recipient=args.to,
                include_observed=args.include_observed,
            )
            sys.stdout.write(resume_cmd.render(report, as_json=args.as_json, budget=args.budget_chars))
            return Exit.OK
        if args.command == "init":
            return _init(args, home)
        if args.command == "remember":
            return _remember(args, home)
        if args.command == "recall":
            return _recall(args, home)
        if args.command == "status":
            return _status(args, home, home_source=home_source)
        if args.command == "agents":
            return _agents(args, home)
        if args.command == "context":
            return _context(args, home)
        if args.command == "skills":
            return _skills(args, home)
        if args.command == "checkpoint":
            return _checkpoint(args, home, home_source=home_source)
        if args.command == "hooks":
            from owlog.hooks import manage
            report = manage(home, _requested(args.path), args.agent, args.hook_action, args.decision)
            print(json.dumps(report, indent=2))
            return Exit.OK
        if args.command == "mcp":
            return _mcp(args)
        parser.error(
            "Choose init, remember, recall, status, resume, readiness, agents, context, skills, checkpoint, hooks, mcp, repos, discover, or benchmark."
        )
        return Exit.USAGE
    except OwlogError as exc:
        print(exc.message, file=sys.stderr)
        return exc.code


def _parser() -> argparse.ArgumentParser:
    parser = _OwlogParser(
        prog="owlog",
        description="Local Markdown memory with a rebuildable SQLite FTS5 index.",
    )
    parser.add_argument("--home", help="Memory home. Defaults to ~/.owlog or OWLOG_HOME.")
    parser.add_argument("--version", action="version", version=f"owlog {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="Register a project directory.")
    init.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    init.add_argument(
        "--render-stub",
        action="store_true",
        help="Write the managed region into this project's AGENTS.md and CLAUDE.md.",
    )
    init.add_argument(
        "--share-with",
        help="Use an existing project id. Required before two directories share memory.",
    )

    remember_cmd = commands.add_parser("remember", help="Store one memory record.")
    scope = remember_cmd.add_mutually_exclusive_group(required=True)
    scope.add_argument("--global", dest="scope_global", action="store_true", help="Store in global memory.")
    scope.add_argument("--project", dest="scope_project", action="store_true", help="Store in this project's memory.")
    remember_cmd.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    remember_cmd.add_argument("--type", required=True, dest="type_name")
    remember_cmd.add_argument("--title", required=True)
    remember_cmd.add_argument("--tag", action="append", default=[], help="Repeatable tag.")
    remember_cmd.add_argument(
        "--file",
        action="append",
        default=[],
        help="Optional project-relative file path associated with this note. Repeatable.",
    )
    remember_cmd.add_argument("--supersedes", help="Mark an active record in the same scope as superseded.")
    remember_cmd.add_argument(
        "--source",
        choices=("user", "agent"),
        default="user",
        help="user is confirmed. agent is observed and is omitted from default recall.",
    )
    remember_cmd.add_argument("text", nargs="?", help="Memory text. Read stdin when omitted.")

    recall_cmd = commands.add_parser(
        "recall",
        help="Search memory and print a bounded context.",
        epilog=(
            "Common words such as 'what' and 'the' are dropped. Numbers stay, so Phase 1 and Phase 2 differ. "
            "A note must contain the remaining words, or all but one when the question is longer. "
            "--strict keeps the old rule: every word of two or more characters, and single digits are dropped."
        ),
    )
    recall_cmd.add_argument("query")
    recall_cmd.add_argument(
        "--strict",
        action="store_true",
        help="Require every word of two or more characters. Drop single digits.",
    )
    recall_cmd.add_argument("--global", dest="global_only", action="store_true", help="Search only global memory.")
    recall_cmd.add_argument(
        "--include-global",
        action="store_true",
        help="With a project, also include global preference records.",
    )
    recall_cmd.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    recall_cmd.add_argument(
        "--budget-chars",
        type=int,
        default=None,
        help="Character budget for Owlog output. Default 3200, or the profile budget when --profile is set.",
    )
    recall_cmd.add_argument("--profile", choices=tuple(by_name(name).name for name in (
        "minimal", "bugfix", "feature", "resume", "architecture", "research", "audit"
    )))
    recall_cmd.add_argument("--max-records", type=int, default=None)
    recall_cmd.add_argument(
        "--include-observed",
        action="store_true",
        help="Also return agent observations. Default recall stays user-confirmed.",
    )
    recall_cmd.add_argument(
        "--session",
        help="Skip ids already returned for this session id. Reset after compaction.",
    )
    recall_cmd.add_argument("--record-bench", action="store_true")

    status = commands.add_parser("status", help="Show store health. --rebuild recreates SQLite from Markdown.")
    status.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    status.add_argument("--rebuild", action="store_true")
    status.add_argument("--record-bench", action="store_true")

    resume_parser = commands.add_parser(
        "resume",
        help="Recover checkpoint, environment readiness, and relevant project memory in one bounded command.",
    )
    resume_parser.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    resume_parser.add_argument("--to", choices=HANDOFF_HOSTS, help="Target recipient host label.")
    resume_parser.add_argument(
        "--budget-chars",
        type=int,
        default=3200,
        help="Maximum output characters (600 to 8000). Default 3200.",
    )
    resume_parser.add_argument(
        "--include-observed",
        action="store_true",
        help="Also include relevant agent observations (explicitly labeled).",
    )
    resume_parser.add_argument("--json", action="store_true", dest="as_json")

    readiness_parser = commands.add_parser(
        "readiness",
        help="Check project worktree, dependencies, local cache, and tool presence without running project code.",
    )
    readiness_parser.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    readiness_parser.add_argument("--json", action="store_true", dest="as_json")

    agents = commands.add_parser(
        "agents",
        help="Detect local agents and manage project instruction files. Does not start agents.",
    )
    agents.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=("status", "preview", "apply", "remove", "rollback", "advise"),
    )
    agents.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    agents.add_argument(
        "--merge",
        action="store_true",
        help="With apply, append the region to a file that has zero Owlog markers.",
    )
    agents.add_argument("--task", help="With advise, the task text. Advise does not search memory.")
    agents.add_argument("--summary", action="store_true", help="With preview, show enrollment details without printing the instruction block.")
    agents.add_argument(
        "--agent",
        action="append",
        choices=("codex", "codex-desktop", "claude", "grok", "antigravity", "gemini"),
        default=[],
        help="Target specific host instruction file(s) with preview, apply, remove, or rollback. Repeatable.",
    )
    agents.add_argument(
        "--include-gemini",
        action="store_true",
        help="Include GEMINI.md alongside AGENTS.md and CLAUDE.md for Gemini CLI.",
    )

    context = commands.add_parser(
        "context",
        help="Plan or measure Owlog context. plan does not search memory.",
    )
    context_commands = context.add_subparsers(dest="context_action", required=True)
    context_commands.add_parser("guide", help="Print a short reference for project memory and checkpoints.")
    plan = context_commands.add_parser("plan", help="Choose a profile without searching memory.")
    plan.add_argument("task")
    plan.add_argument("--profile", choices=(
        "minimal", "bugfix", "feature", "resume", "architecture", "research", "audit"
    ))
    plan.add_argument("--session", help="Report how many ids this session already returned.")
    plan.add_argument("--path", type=Path, help="Unused by plan. Accepted so agents can pass a project.")
    plan.add_argument("--record-bench", action="store_true")
    inspect = context_commands.add_parser("inspect", help="List a bounded set of project files.")
    inspect.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    inspect.add_argument("--query", default="", help="Rank file paths by these words. Not a shell path.")
    inspect.add_argument("--excerpt", action="store_true", help="Include a short excerpt from the top matches.")
    inspect.add_argument("--budget-chars", type=int, default=1600)
    inspect.add_argument("--record-bench", action="store_true")
    stats = context_commands.add_parser("stats", help="Show instruction size and unobservable token fields.")
    stats.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    stats.add_argument("--record-bench", action="store_true")
    reset = context_commands.add_parser("reset", help="Forget one session id.")
    reset.add_argument("--session", required=True)

    skills = commands.add_parser(
        "skills",
        help="Suggest, quarantine, preview, approve, or install a skill. Each action is separate.",
    )
    skill_commands = skills.add_subparsers(dest="skills_action", required=True)
    suggest_cmd = skill_commands.add_parser(
        "suggest",
        help="Report skills for one project. Offline unless --online is set. Does not install.",
    )
    suggest_cmd.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    suggest_cmd.add_argument("--task", default="", help="Task words. They are not a shell command.")
    suggest_cmd.add_argument("--agent", default="", help="Agent id to compare. Unknown when omitted.")
    suggest_cmd.add_argument("--limit", type=int, default=5)
    suggest_cmd.add_argument(
        "--budget",
        choices=("quick", "standard", "deep"),
        default="quick",
        help="Discovery cap. quick is 8 requests and 20 seconds. There is no unlimited mode.",
    )
    suggest_cmd.add_argument("--offline", action="store_true", help="Do not use the network. This is the default.")
    suggest_cmd.add_argument("--online", action="store_true", help="Allow the public read-only discovery hosts.")
    suggest_cmd.add_argument("--json", action="store_true", dest="as_json")
    suggest_cmd.add_argument("--url", action="append", default=[], help="Candidate repository URL. Fetched only with --online.")
    for name, help_text in (
        ("quarantine", "Download one pinned skill into the private quarantine. Does not install."),
        ("preview", "Show an installation preview. Does not modify the project."),
        ("approve", "Record approval for one digest. Does not install."),
        ("install", "Install one approved digest. Does not approve."),
        ("list", "List Owlog-managed skills for one project."),
        ("verify", "Compare installed files with the inventory."),
        ("rollback", "Restore the previous managed revision, or remove the managed files."),
        ("remove", "Remove one Owlog-managed skill. Unmanaged files stay."),
    ):
        command = skill_commands.add_parser(name, help=help_text)
        command.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
        command.add_argument("--json", action="store_true", dest="as_json")
        if name in {"quarantine", "preview", "approve", "install"}:
            command.add_argument("--digest", default="", help="Quarantine content digest. Required after quarantine.")
        if name == "quarantine":
            command.add_argument("--repository", required=True, help="owner/name. Not a branch URL.")
            command.add_argument("--commit", required=True, help="40-character commit SHA.")
            command.add_argument("--skill-path", required=True, help="Relative SKILL.md path at that commit.")
        if name == "preview":
            command.add_argument(
                "--agent",
                default="",
                help="codex, claude, grok, antigravity, or gemini. Omitted means unspecified.",
            )
        if name in {"approve", "install"}:
            command.add_argument(
                "--agent",
                default="",
                help="Required. codex, claude, grok, antigravity, or gemini. There is no default.",
            )
        if name == "approve":
            command.add_argument(
                "--decision",
                default="",
                help="Required. The literal explicit. yes, a preview, and a recommendation are not decisions.",
            )
        if name in {"rollback", "remove"}:
            command.add_argument("--destination", required=True, help="Project-relative managed destination.")
        if name == "remove":
            command.add_argument(
                "--agent",
                default="",
                help="Optional owner to detach from a shared destination (e.g. codex or antigravity).",
            )

    benchmark = commands.add_parser(
        "benchmark",
        help="Run local synthetic benchmarks. Does not start an agent or use the network.",
    )
    benchmark_commands = benchmark.add_subparsers(dest="benchmark_action", required=True)
    benchmark_run = benchmark_commands.add_parser("run", help="Run the Phase 8 local scenarios and print JSON.")
    benchmark_run.add_argument("--scale", type=int, action="append", default=[], help="History size. Repeatable. Maximum 1000.")
    benchmark_run.add_argument("--lifecycle-samples", type=int, default=7)

    unified = commands.add_parser("discover", help="Decide which external resources a task needs. Offline by default.")
    unified.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    unified.add_argument("--task", required=True, help="Development task. Only controlled search terms can be sent.")
    unified.add_argument("--category", action="append", choices=("skills", "mcp", "repos"), default=[],
                         help="Restrict eligible categories. Repeatable.")
    unified.add_argument("--profile", choices=("quick", "standard", "deep"), default="quick", help="Shared research budget.")
    unified.add_argument("--agent", choices=("codex", "claude", "grok", "antigravity", "gemini"), default="", help="Use this host's project capability inventory.")
    unified.add_argument("--json", action="store_true", dest="as_json")
    unified_mode = unified.add_mutually_exclusive_group()
    unified_mode.add_argument("--offline", action="store_true", help="Make no network requests. This is the default.")
    unified_mode.add_argument("--online", action="store_true", help="Allow bounded reads from selected public providers.")

    repos = commands.add_parser("repos", help="Research public GitHub repositories. Read-only and offline by default.")
    repo_actions = repos.add_subparsers(dest="repos_action", required=True)
    repo_suggest = repo_actions.add_parser("suggest", help="Rank public repositories for the local stack and task.")
    repo_suggest.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    repo_suggest.add_argument("--task", required=True, help="Task description. Only fixed category terms can be sent.")
    repo_suggest.add_argument("--limit", type=int, default=3, help="Maximum results, up to 3 or 5 with --deep.")
    repo_suggest.add_argument("--deep", action="store_true", help="Use up to 16 requests instead of 8 in online mode.")
    repo_inspect = repo_actions.add_parser("inspect", help="Inspect an explicitly named public repository.")
    repo_inspect.add_argument("--repo", required=True, help="Public owner/repository identifier.")
    repo_compare = repo_actions.add_parser("compare", help="Compare public repository evidence.")
    repo_compare.add_argument("--repos", nargs="+", required=True, help="Two to four public owner/repository identifiers.")
    for command in (repo_suggest, repo_inspect, repo_compare):
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--online", action="store_true", help="Allow read-only requests to api.github.com.")
        mode.add_argument("--offline", action="store_true", help="Make no network requests. This is the default.")
        command.add_argument("--json", action="store_true", dest="as_json")

    mcp = commands.add_parser(
        "mcp",
        help="Report MCP servers and preview configuration. Does not install or write config.",
    )
    mcp_commands = mcp.add_subparsers(dest="mcp_action", required=True)
    mcp_suggest = mcp_commands.add_parser("suggest", help="Rank registry candidates. Offline unless --online.")
    mcp_suggest.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    mcp_suggest.add_argument("--task", default="", help="Task words. They are not sent to the registry as a sentence.")
    mcp_suggest.add_argument("--agent", default="", help="grok, codex, claude, antigravity, or gemini. Omitted does not assume a desktop app.")
    mcp_suggest.add_argument("--limit", type=int, default=3)
    mcp_suggest.add_argument("--offline", action="store_true", help="Do not use the network. This is the default.")
    mcp_suggest.add_argument("--online", action="store_true", help="Allow the official MCP registry only.")
    mcp_suggest.add_argument("--json", action="store_true", dest="as_json")
    mcp_inspect = mcp_commands.add_parser("inspect", help="Show one registry record. Does not download a package.")
    mcp_inspect.add_argument("--server", required=True, help="Registry server name, such as io.github.example/name.")
    mcp_inspect.add_argument("--online", action="store_true", help="Fetch the latest version. Offline is the default.")
    mcp_inspect.add_argument("--json", action="store_true", dest="as_json")
    mcp_status = mcp_commands.add_parser("status", help="List configured server names without printing values.")
    mcp_status.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    mcp_status.add_argument("--agent", required=True, help="grok, codex, claude, antigravity, gemini, or codex-desktop.")
    mcp_status.add_argument("--json", action="store_true", dest="as_json")
    mcp_diff = mcp_commands.add_parser("diff", help="Print a configuration preview. Writes nothing.")
    mcp_diff.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    mcp_diff.add_argument("--agent", required=True, help="grok, codex, claude, antigravity, gemini, or codex-desktop.")
    mcp_diff.add_argument("--server", required=True, help="Registry server name.")
    mcp_diff.add_argument("--online", action="store_true", help="Fetch registry metadata. Offline is the default.")
    mcp_diff.add_argument("--json", action="store_true", dest="as_json")

    checkpoint = commands.add_parser(
        "checkpoint",
        help="Save or read a project checkpoint. Does not search memory or run tests.",
    )
    checkpoint_commands = checkpoint.add_subparsers(dest="checkpoint_action", required=True)
    save_cmd = checkpoint_commands.add_parser("save", help="Write one checkpoint. Does not run project commands.")
    latest_cmd = checkpoint_commands.add_parser("latest", help="Show the current checkpoint within a character budget.")
    list_cmd = checkpoint_commands.add_parser("list", help="List checkpoint history. Old rows are not current status.")
    handoff_cmd = checkpoint_commands.add_parser("handoff", help="Print a compact resume note for another agent.")
    handoff_cmd.add_argument("--to", choices=HANDOFF_HOSTS, help="Print a bounded handoff for this recipient host.")
    for command in (save_cmd, latest_cmd, list_cmd, handoff_cmd):
        command.add_argument("--path", type=Path, help="Project directory. Default: the current directory.")
    save_output = save_cmd.add_mutually_exclusive_group()
    save_output.add_argument("--id-only", action="store_true", help="Print only the saved checkpoint ID.")
    latest_output = latest_cmd.add_mutually_exclusive_group()
    latest_output.add_argument("--compact", action="store_true", help="Print resume facts as short text.")
    for command in (save_output, latest_output, list_cmd, handoff_cmd):
        command.add_argument("--json", action="store_true", dest="as_json")
    for command in (latest_cmd, handoff_cmd):
        command.add_argument("--budget-chars", type=int, default=CHECKPOINT_BUDGET, help="Maximum output characters. Minimum 400.")
    save_cmd.add_argument("--phase", default="", help="Current development phase. Omitted means unknown.")
    save_cmd.add_argument(
        "--task",
        "--current-task",
        dest="task",
        default="",
        help="Current task (alias: --current-task). Stored as an agent observation.",
    )
    save_cmd.add_argument("--completed", action="append", default=[], help="Completed work. Repeatable.")
    save_cmd.add_argument("--incomplete", action="append", default=[], help="Pending work. Repeatable.")
    save_cmd.add_argument("--pending", action="append", default=[], help="Pending decision. Repeatable.")
    save_cmd.add_argument(
        "--approved",
        action="append",
        default=[],
        help="Decision reported by the caller. Grants no authorization.",
    )
    save_cmd.add_argument("--blocker", action="append", default=[], help="Known blocker. Repeatable.")
    save_cmd.add_argument("--file", action="append", default=[], help="Project-relative relevant file. Repeatable.")
    save_cmd.add_argument("--architecture", action="append", default=[], help="Architectural decision. Repeatable.")
    save_cmd.add_argument("--bug", action="append", default=[], help="Known bug. Repeatable.")
    save_cmd.add_argument("--test-command", action="append", default=[], help="Command that was observed. Not run.")
    save_cmd.add_argument(
        "--test-result",
        action="append",
        default=[],
        help="Observed result as 'command :: result'. Owlog does not run it.",
    )
    save_cmd.add_argument(
        "--next",
        "--next-action",
        dest="next",
        default="",
        help="Next recommended action (alias: --next-action).",
    )
    save_cmd.add_argument("--agent", default="", help=f"Source host: {', '.join(HANDOFF_HOSTS)}. Omitted means unknown.")
    hooks = commands.add_parser("hooks", help="Review and manage optional project lifecycle hooks.")
    actions = hooks.add_subparsers(dest="hook_action", required=True)
    for action in ("status", "preview", "apply", "remove", "dispatch"):
        command = actions.add_parser(action)
        command.add_argument("--path", type=Path, required=True, help="Explicit project root.")
        command.add_argument("--agent", choices=("codex", "claude", "grok", "antigravity"), required=True)
        command.set_defaults(decision="")
        if action in ("apply", "remove"):
            command.add_argument(
                "--decision",
                default="",
                help="Required literal: explicit. A preview is not authorization.",
            )
        if action == "dispatch":
            command.add_argument("--event", required=True)
    return parser


def _init(args: argparse.Namespace, home: Path) -> int:
    directory = _requested(args.path)
    if directory.exists():
        refuse_overlapping_home(directory.resolve(), home.resolve() if home.exists() else home)
    ensure_home(home)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = init_project(home, directory, share_with=args.share_with, stamp=stamp)
    db = project_db(home, result.project_id)
    if not db.exists():
        rebuild_index(db, [], [], home=home)
    print(f"project_id: {result.project_id}")
    print(f"shared: {str(result.shared).lower()}")
    for item in result.duplicates:
        print(
            f"possible_duplicate id={item.project_id} origin={item.origin} paths={','.join(item.paths)}",
            file=sys.stderr,
        )
    if result.duplicates and not result.shared:
        print("not_shared", file=sys.stderr)
    if result.shared:
        print(f"confirmed_share id={result.project_id}", file=sys.stderr)
    if args.render_stub:
        render_stub(directory.resolve())
    return Exit.OK


def _remember(args: argparse.Namespace, home: Path) -> int:
    ensure_home(home)
    text = args.text
    if text is None:
        if sys.stdin.isatty():
            raise OwlogError(Exit.USAGE, "Missing memory text. Pass it as an argument or on stdin.")
        text = sys.stdin.read()
    if args.scope_global:
        result = remember(
            home,
            scope="global",
            project_id=None,
            type_name=args.type_name,
            title=args.title,
            body=text,
            tags=list(args.tag),
            supersedes=args.supersedes,
            source=args.source,
            files=list(args.file),
        )
    else:
        project_dir = _requested(args.path)
        registration = _require_project(home, project_dir)
        result = remember(
            home,
            scope="project",
            project_id=registration.project_id,
            type_name=args.type_name,
            title=args.title,
            body=text,
            tags=list(args.tag),
            supersedes=args.supersedes,
            source=args.source,
            files=list(args.file),
            project_root=project_dir,
        )
    prefix = "dedup " if result.dedup else ""
    print(f"{prefix}{result.record_id}")
    source, trust = accepted_provenance(args.source)
    print(f"stored source={source} trust={trust}", file=sys.stderr)
    return Exit.OK


def _recall(args: argparse.Namespace, home: Path) -> int:
    if not home.exists():
        raise OwlogError(Exit.INDEX, "Memory home does not exist. Run: owlog init")
    if args.global_only and args.include_global:
        raise OwlogError(Exit.USAGE, "Use either --global or --include-global.")
    budget, max_records = _recall_limits(args)
    if budget < 200 or budget > 20000:
        raise OwlogError(Exit.USAGE, "Budget must be from 200 to 20000 characters.")
    project_id = None
    explicit = args.path is not None
    directory = _requested(args.path) if explicit or not args.global_only else None
    if not args.global_only and directory is not None:
        if not directory.exists() or not directory.is_dir():
            raise OwlogError(Exit.PATH, "Directory does not exist.")
        registration = load_bound_project(home, directory)
        if registration is None:
            if explicit:
                raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        else:
            project_id = registration.project_id
    session_skip = set(load_ids(home, args.session)) if args.session else None
    result = recall(
        home,
        args.query,
        project_id=project_id,
        global_only=args.global_only,
        include_global=args.include_global,
        budget=budget,
        strict=args.strict,
        include_observed=args.include_observed,
        max_records=max_records,
        session_skip=session_skip,
        project_root=directory if project_id is not None else None,
    )
    sys.stdout.write(result.text)
    print(f"latency_ms: {result.latency_ms}", file=sys.stderr)
    if args.session:
        print(f"duplicates_skipped: {result.duplicates_skipped}", file=sys.stderr)
        if result.included_ids:
            ensure_home(home)
            store_ids(home, args.session, list(result.included_ids))
    if _bench_on(args.record_bench):
        write_bench(
            home,
            {
                "command": "recall",
                "ts": _ts(),
                "records": result.records,
                "chars": result.chars,
                "token_estimate": result.token_estimate,
                "budget_chars": result.budget_chars,
                "budget_exceeded": result.budget_exceeded,
                "latency_ms": result.latency_ms,
                "sqlite_bytes": result.sqlite_bytes,
                "duplicates_skipped": result.duplicates_skipped,
                "provider_note": "rough chars/4 estimate only",
            },
        )
        record_context(
            home,
            {
                "command": "recall",
                "ts": _ts(),
                "records": result.records,
                "chars": result.chars,
                "token_estimate": result.token_estimate,
                "budget_chars": result.budget_chars,
                "budget_exceeded": result.budget_exceeded,
                "latency_ms": result.latency_ms,
                "duplicates_skipped": result.duplicates_skipped,
            },
        )
    return Exit.OK


def _recall_limits(args: argparse.Namespace) -> tuple[int, int | None]:
    profile = by_name(args.profile) if args.profile else None
    max_records = args.max_records
    if max_records is None and profile is not None and profile.retrieve:
        max_records = profile.max_records
    if max_records is not None and (max_records < 1 or max_records > 20):
        raise OwlogError(Exit.USAGE, "Max records must be from 1 to 20.")
    if args.budget_chars is not None:
        return args.budget_chars, max_records
    if profile is None:
        return DEFAULT_BUDGET, max_records
    if not profile.retrieve:
        raise OwlogError(
            Exit.USAGE,
            "This profile does not recommend retrieval. Pass --budget-chars to recall anyway.",
        )
    return profile.budget_chars, max_records


def _context(args: argparse.Namespace, home: Path) -> int:
    action = args.context_action
    if action == "plan":
        session_ids = len(load_ids(home, args.session)) if args.session and home.exists() else 0
        if args.session and not home.exists():
            load_ids(home, args.session)
        result = plan_context(args.task, profile=args.profile, session_ids=session_ids)
        sys.stdout.write(result.text)
        print(f"latency_ms: {result.latency_ms}", file=sys.stderr)
        if _bench_on(args.record_bench):
            ensure_home(home)
            record_context(
                home,
                {
                    "command": "context-plan",
                    "ts": _ts(),
                    "profile": result.profile,
                    "retrieve": result.retrieve,
                    "budget_chars": result.budget_chars,
                    "max_records": result.max_records,
                    "query_chars": len(result.query),
                    "chars": len(result.text),
                    "token_estimate": len(result.text) // 4,
                    "latency_ms": result.latency_ms,
                    "code": result.code,
                    "session_ids": session_ids,
                },
            )
        return Exit.OK
    if action == "inspect":
        directory = _requested(args.path)
        text, stats = inspect_files(
            directory,
            args.query,
            excerpt=args.excerpt,
            budget=args.budget_chars,
        )
        sys.stdout.write(text)
        print(f"latency_ms: {stats['latency_ms']}", file=sys.stderr)
        if _bench_on(args.record_bench):
            ensure_home(home)
            record_context(home, {"ts": _ts(), **stats})
        return Exit.OK
    if action == "stats":
        directory = _requested(args.path)
        target = directory if directory.exists() else None
        text = render_stats(home if home.exists() else None, target)
        sys.stdout.write(text)
        return Exit.OK
    if action == "reset":
        if not home.exists():
            load_ids(home, args.session)
            print("absent")
            return Exit.OK
        print(reset_session(home, args.session))
        return Exit.OK
    raise OwlogError(Exit.USAGE, "Unknown context action.")


def _skills(args: argparse.Namespace, home: Path) -> int:
    action = args.skills_action
    if action == "suggest":
        if args.online and args.offline:
            raise OwlogError(Exit.USAGE, "Use either --online or --offline.")
        directory = _requested(args.path)
        report = suggest(
            directory,
            task=args.task,
            agent=args.agent,
            limit=args.limit,
            online=args.online,
            urls=list(args.url),
            budget=args.budget,
        )
        sys.stdout.write(render_skills(report, as_json=args.as_json))
        return Exit.OK
    directory = _requested(args.path)
    if action == "quarantine":
        report = quarantine_skill(
            home,
            directory,
            repository=args.repository,
            commit_sha=args.commit,
            skill_path=args.skill_path,
        )
    elif action == "preview":
        report = preview_skill(home, directory, digest=args.digest, agent=args.agent)
    elif action == "approve":
        report = approve_skill(
            home,
            directory,
            digest=args.digest,
            agent=args.agent,
            decision=args.decision,
        )
    elif action == "install":
        report = install_skill(home, directory, digest=args.digest, agent=args.agent)
    elif action == "list":
        report = list_installed(home, directory)
    elif action == "verify":
        report = verify_skill(home, directory)
    elif action == "rollback":
        report = rollback_skill(home, directory, destination=args.destination)
    elif action == "remove":
        report = remove_skill(home, directory, destination=args.destination, agent=args.agent)
    else:
        raise OwlogError(Exit.USAGE, "Unknown skills action.")
    sys.stdout.write(render_install(report, as_json=args.as_json))
    return Exit.OK


def _checkpoint(args: argparse.Namespace, home: Path, *, home_source: str = "default") -> int:
    directory = _requested(args.path)
    action = args.checkpoint_action
    if action == "save":
        if home_source == "default" and directory.exists() and not is_link_or_reparse(directory) and directory.is_dir():
            details = read_pointer_details(directory.resolve(strict=True))
            if details is not None and details[1] is not None:
                raise OwlogError(
                    Exit.PATH,
                    "Project pointer references an unavailable or unverified custom home. Pass --home explicitly or restore that home.",
                )
        report = checkpoint_save(
            home,
            directory,
            phase=args.phase,
            task=args.task,
            completed=list(args.completed),
            incomplete=list(args.incomplete),
            pending=list(args.pending),
            approved=list(args.approved),
            blockers=list(args.blocker),
            files=list(args.file),
            architecture=list(args.architecture),
            bugs=list(args.bug),
            test_commands=list(args.test_command),
            test_results=list(args.test_result),
            next_action=args.next,
            agent=args.agent,
        )
        if args.id_only:
            print(report["checkpoint_id"])
            return Exit.OK
    elif action == "latest":
        if args.compact:
            report = checkpoint_latest(home, directory, budget=max(CHECKPOINT_BUDGET, args.budget_chars))
            sys.stdout.write(render_compact_checkpoint(report, args.budget_chars))
            return Exit.OK
        report = checkpoint_latest(home, directory, budget=args.budget_chars)
    elif action == "list":
        report = checkpoint_history(home, directory)
    elif action == "handoff":
        report = checkpoint_handoff(home, directory, budget=args.budget_chars, recipient=args.to)
    else:
        raise OwlogError(Exit.USAGE, "Unknown checkpoint action.")
    sys.stdout.write(render_checkpoint(report, as_json=args.as_json, budget=getattr(args, "budget_chars", None)))
    return Exit.OK


def _repos(args: argparse.Namespace) -> int:
    from owlog import repos

    if args.repos_action == "suggest":
        report = repos.suggest(_requested(args.path), task=args.task, online=args.online, limit=args.limit, deep=args.deep)
    elif args.repos_action == "inspect":
        report = repos.inspect([args.repo], online=args.online)
    else:
        report = repos.inspect(args.repos, online=args.online, compare=True)
    sys.stdout.write(repos.render(report, as_json=args.as_json))
    return Exit.OK


def _benchmark(args: argparse.Namespace) -> int:
    from owlog.benchmark import render as render_benchmark
    from owlog.benchmark import run as run_benchmark

    scales = tuple(args.scale) if args.scale else None
    report = run_benchmark(
        **({"scales": scales} if scales else {}),
        lifecycle_samples=args.lifecycle_samples,
    )
    sys.stdout.write(render_benchmark(report))
    return Exit.OK


def _mcp(args: argparse.Namespace) -> int:
    action = args.mcp_action
    if action == "suggest":
        if args.online and args.offline:
            raise OwlogError(Exit.USAGE, "Use either --online or --offline.")
        report = suggest_mcp(
            _requested(args.path),
            task=args.task,
            agent=args.agent,
            online=args.online,
            limit=args.limit,
        )
    elif action == "inspect":
        report = inspect_server(args.server, online=args.online)
    elif action == "status":
        report = mcp_status(_requested(args.path), args.agent)
    elif action == "diff":
        report = mcp_diff(_requested(args.path), args.agent, args.server, online=args.online)
    else:
        raise OwlogError(Exit.USAGE, "Unknown mcp action.")
    sys.stdout.write(render_mcp(report, as_json=args.as_json))
    return Exit.OK


def _status(args: argparse.Namespace, home: Path, *, home_source: str | None = None) -> int:
    directory = _requested(args.path)
    text, code, stats = render_status(home, directory, rebuild_index=args.rebuild, home_source=home_source)
    sys.stdout.write(text)
    if _bench_on(args.record_bench):
        stats["ts"] = _ts()
        write_bench(home, stats)
    return code


def _command_home(args: argparse.Namespace) -> tuple[Path, str]:
    if args.command == "remember" and getattr(args, "scope_global", False):
        if args.home:
            return resolve_home(args.home), "flag"
        return resolve_home(None), "env" if os.environ.get("OWLOG_HOME") else "default"
    if args.command == "recall" and getattr(args, "global_only", False) and args.path is None:
        if args.home:
            return resolve_home(args.home), "flag"
        return resolve_home(None), "env" if os.environ.get("OWLOG_HOME") else "default"
    if args.command == "context" and args.context_action == "reset":
        if args.home:
            return resolve_home(args.home), "flag"
        return resolve_home(None), "env" if os.environ.get("OWLOG_HOME") else "default"
    project = _requested(getattr(args, "path", None))
    return resolve_home_for_project(args.home, project)


def _agents(args: argparse.Namespace, home: Path) -> int:
    action = args.action
    selected_agents = tuple(args.agent)
    include_gemini = bool(args.include_gemini)
    if args.summary and action != "preview":
        raise OwlogError(Exit.USAGE, "--summary is only valid with preview.")
    if args.merge and action not in {"apply", "preview"}:
        raise OwlogError(Exit.USAGE, "--merge is only valid with preview or apply.")
    if args.task is not None and action != "advise":
        raise OwlogError(Exit.USAGE, "--task is only valid with advise.")
    if (selected_agents or include_gemini) and action not in {"preview", "apply", "remove", "rollback"}:
        raise OwlogError(Exit.USAGE, "--agent and --include-gemini are only valid with preview, apply, remove, or rollback.")
    if action == "advise":
        if not args.task:
            raise OwlogError(Exit.USAGE, "advise requires --task.")
        retrieve, save, reason = advise(args.task)
        print(f"retrieve: {'yes' if retrieve else 'no'}")
        print(f"save: {'yes' if save else 'no'}")
        print(f"reason: {reason}")
        print("hint: advise does not call recall and does not block recall")
        return Exit.OK
    directory = _requested(args.path)
    if not directory.exists() or not directory.is_dir():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    if is_link_or_reparse(directory):
        raise OwlogError(Exit.PATH, "Refusing a symlinked project directory.")
    if action == "status" or (action == "preview" and args.summary):
        registration = load_bound_project(home, directory) if home.exists() else None
        project_id = registration.project_id if registration is not None else None
        if action == "status":
            sys.stdout.write(format_status(directory.resolve(), project_id, home=home))
        else:
            sys.stdout.write(
                format_preview(
                    directory.resolve(),
                    project_id,
                    merge=args.merge,
                    summary=True,
                    home=home,
                    agents=selected_agents,
                    include_gemini=include_gemini,
                )
            )
        return Exit.OK
    registration = _require_project(home, directory)
    target = directory.resolve()
    if action == "preview":
        sys.stdout.write(
            format_preview(
                target,
                registration.project_id,
                merge=args.merge,
                agents=selected_agents,
                include_gemini=include_gemini,
            )
        )
        return Exit.OK
    from owlog.stub import resolve_target_names, shared_readers

    target_names = resolve_target_names(selected_agents, include_gemini=include_gemini)
    with exclusive(home):
        if action == "apply":
            results = apply_managed(target, merge=args.merge, names=target_names)
        elif action == "remove":
            results = remove_managed(target, names=target_names)
        elif action == "rollback":
            results = rollback_managed(target, names=target_names)
        else:
            raise OwlogError(Exit.USAGE, "Unknown agents action.")
    changed = [name for name, result in results if result not in {"unchanged", "absent", "no-backup", "kept"}]
    if changed:
        ensure_home(home)
        audit_append(
            home,
            command=f"agents-{action}",
            project_id=registration.project_id,
            record_id=None,
            title=None,
            paths=changed,
            exit_code=Exit.OK,
        )
    for name, result in results:
        print(f"{name}: {result}")
        if action == "remove" and selected_agents and result in {"removed", "deleted"}:
            readers = shared_readers(name)
            others = [host for host in readers if host not in selected_agents]
            if others:
                print(
                    f"note: {name} is shared by {', '.join(readers)}; removing its managed region affects {', '.join(others)} as well.",
                    file=sys.stderr,
                )
    return Exit.OK


def _require_project(home: Path, directory: Path):
    if not directory.exists() or not directory.is_dir():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    registration = load_bound_project(home, directory)
    if registration is None:
        raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
    return registration


def _requested(raw: Path | None) -> Path:
    return raw if raw is not None else Path.cwd()


def _bench_on(flag: bool) -> bool:
    return flag or os.environ.get("OWLOG_BENCH") == "1"


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


