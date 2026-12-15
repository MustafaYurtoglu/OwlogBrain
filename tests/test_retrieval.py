import tempfile
import unittest
from pathlib import Path

from owlog.budget import TOKEN_METHOD
from owlog.errors import Exit, OwlogError
from owlog.paths import global_memory
from owlog.index import fts_query
from owlog.identity import init_project, load_bound_project
from owlog.query import and_expr, parse_query
from owlog.search import recall
from owlog.store import ensure_home, remember
from tests.helpers import clock_at, run_cli
from tests.retrieval_fixture import DISTRACTORS, QUERIES, RECORDS


def _titles(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        if line.startswith("title: "):
            found.append(line[len("title: ") :].strip().strip('"'))
    return found


def _store_fixture(home: Path) -> None:
    ensure_home(home)
    for index, (title, type_name, body) in enumerate(RECORDS):
        remember(
            home,
            scope="global",
            project_id=None,
            type_name=type_name,
            title=title,
            body=body,
            tags=[],
            supersedes=None,
            clock=clock_at(f"2026-12-05T10:00:{index:02d}Z"),
        )


class RetrievalTests(unittest.TestCase):
    def test_bounded_expansion_retains_literals_and_can_abstain(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            options = dict(home=home, scope="global", project_id=None, type_name="fact", tags=[], supersedes=None)
            original = remember(**options, title="Valve control", body="Deactivate the valve after alarm VLV-678.").record_id
            remember(**options, title="Valve detail", body="The valve uses a steel spring.")
            turkish = remember(**options, title="Bağlantı", body="Bağlantı her vardiyada denetlenir.").record_id

            def lookup(query):
                return recall(home, query, project_id=None, global_only=True, include_global=False, budget=520)

            self.assertEqual(lookup("disable valve VLV-678").included_ids, (original,))
            self.assertEqual(lookup("valve alarm VLV-679").included_ids, ())
            self.assertEqual(lookup("vardiyada bağlantılarımız").included_ids, (turkish,))
            self.assertEqual(lookup("deactviate valve").included_ids, (original,))
            self.assertEqual(lookup("deactviate trumpet").included_ids, ())

    def test_optional_backend_is_isolated_and_failure_leaves_lexical_recall(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            local, foreign = root / "local", root / "foreign"
            for path in (local, foreign):
                path.mkdir()
                init_project(home, path, share_with=None, stamp="2026-12-09T00:00:00Z")
            local_id = load_bound_project(home, local).project_id
            foreign_id = load_bound_project(home, foreign).project_id

            def note(project_id, body, *, old=None, source="user"):
                return remember(
                    home, scope="project", project_id=project_id, type_name="decision", title=body,
                    body=body, tags=[], supersedes=old, source=source,
                ).record_id

            old = note(local_id, "Old graphite decision")
            current = note(local_id, "Current graphite decision", old=old)
            observed = note(local_id, "Tentative comment", source="agent")
            other = note(foreign_id, "Foreign project decision")
            calls = []

            class Backend:
                def candidates(self, query, *, project_id, limit):
                    calls.append((query, project_id, limit))
                    yield from ("../outside", other, observed, old, current)

            def lookup(query, backend):
                return recall(
                    home, query, project_id=local_id, global_only=False,
                    include_global=False, budget=1000, semantic_backend=backend,
                )

            self.assertEqual(lookup("graphite", Backend()).included_ids, (current,))
            self.assertEqual(lookup("VLV-678", Backend()).included_ids, ())
            self.assertEqual(calls, [])
            self.assertEqual(lookup("unrelated words", Backend()).included_ids, (current,))
            self.assertEqual(calls, [("unrelated words", local_id, 10)])

            class Unavailable:
                def candidates(self, query, *, project_id, limit):
                    yield current
                    raise ImportError("unavailable")

            self.assertEqual(lookup("unrelated words", Unavailable()).included_ids, ())
            self.assertEqual(lookup("graphite", Unavailable()).included_ids, (current,))

    def test_retired_terms_find_only_the_current_confirmed_successor(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)

            def note(title, body, previous=None, source="user"):
                return remember(
                    home, scope="global", project_id=None, type_name="decision",
                    title=title, body=body, tags=[], supersedes=previous, source=source,
                ).record_id

            def lookup(query):
                return recall(
                    home, query, project_id=None, global_only=True,
                    include_global=False, budget=3200,
                )

            old = note("Original queue", "Use the garnet queue.")
            middle = note("Interim queue", "Use the quartz queue.", old)
            current = note("Current queue", "Use the amber queue.", middle)
            observed = note("Draft queue", "Try the peridot queue.", source="agent")
            note("New draft", "Try the jasper queue.", observed, "agent")
            before = lookup("garnet")
            self.assertEqual(before.included_ids, (current,))
            self.assertNotIn("garnet", before.text)
            self.assertNotIn("quartz", before.text)
            self.assertEqual(lookup("peridot").included_ids, ())
            direct = note("Standalone garnet", "The garnet fixture remains active.")
            self.assertEqual(lookup("garnet").included_ids, (direct,))

    def test_observation_cannot_retire_a_confirmed_decision(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            options = dict(home=home, scope="global", project_id=None, type_name="decision", tags=[])
            confirmed = remember(
                **options, title="Queue policy", body="Use the amber queue.", supersedes=None,
            ).record_id
            with self.assertRaisesRegex(OwlogError, "confirmed"):
                remember(
                    **options, title="My observation", body="Try a different queue.",
                    supersedes=confirmed, source="agent",
                )
            self.assertEqual(len(list(global_memory(home).glob("*.md"))), 1)
            result = recall(home, "amber", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertEqual(result.included_ids, (confirmed,))

    def test_seen_record_does_not_consume_the_character_window(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            options = dict(home=home, scope="global", project_id=None, type_name="fact", tags=[], supersedes=None)
            first = remember(**options, title="Copper valve", body="A copper valve controls this flow. " * 14)
            second = remember(**options, title="Maintenance", body="Inspect the copper valve monthly.")
            query = dict(home=home, query="copper valve", project_id=None, global_only=True, include_global=False, budget=450)
            result = recall(**query, session_skip={first.record_id})
            self.assertEqual(result.included_ids, (second.record_id,))
            self.assertEqual(result.duplicates_skipped, 1)

    def test_fixture_answerable_queries_and_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            _store_fixture(home)
            hits = 0
            answerable = [case for case in QUERIES if case.kind == "answerable"]
            for case in answerable:
                result = recall(home, case.text, project_id=None, global_only=True, include_global=False, budget=3200)
                got = _titles(result.text)
                self.assertLessEqual(len(result.text), 3200)
                self.assertEqual(result.chars, len(result.text))
                self.assertEqual(result.token_estimate, result.chars // 4)
                self.assertIn(TOKEN_METHOD, result.text)
                self.assertFalse(result.budget_exceeded)
                self.assertGreaterEqual(result.latency_ms, 0)
                ok = set(got) == set(case.expect) and not any(title in got for title in case.forbid)
                if ok:
                    hits += 1
                else:
                    self.fail(f"{case.text!r} -> {got}, expected {case.expect}")
            self.assertGreaterEqual(hits / len(answerable), 0.9)
            for case in QUERIES:
                if case.kind != "unanswerable":
                    continue
                result = recall(home, case.text, project_id=None, global_only=True, include_global=False, budget=3200)
                self.assertEqual(_titles(result.text), [], case.text)
                self.assertIn("# records: 0", result.text)
            for case in QUERIES:
                if case.kind != "lexical_limit":
                    continue
                result = recall(home, case.text, project_id=None, global_only=True, include_global=False, budget=3200)
                got = _titles(result.text)
                for title in DISTRACTORS:
                    self.assertNotIn(title, got, case.text)
            ascii_turkish = recall(
                home,
                "hafiza kayit bicimi",
                project_id=None,
                global_only=True,
                include_global=False,
                budget=3200,
            )
            self.assertNotIn("Hafıza kayıt biçimi", ascii_turkish.text)

    def test_natural_language_english_and_strict_mode(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Owlog Brain purpose",
                body="Owlog Brain is a local-first memory CLI. Its purpose is short recall.",
                tags=[],
                supersedes=None,
            )
            question = "What is the purpose of Owlog Brain?"
            smart = run_cli(home, ["recall", "--global", question])
            self.assertEqual(smart.returncode, 0, smart.stderr)
            self.assertIn("short recall", smart.stdout)
            strict = run_cli(home, ["recall", "--global", "--strict", question])
            self.assertEqual(strict.returncode, 0, strict.stderr)
            self.assertNotIn("short recall", strict.stdout)
            self.assertIn("# records: 0", strict.stdout)

    def test_stopword_only_query_returns_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Visible",
                body="visible body",
                tags=[],
                supersedes=None,
            )
            completed = run_cli(home, ["recall", "--global", "what is the"])
            self.assertEqual(completed.returncode, Exit.USAGE)
            self.assertNotIn("visible body", completed.stdout)
            self.assertNotIn("visible body", completed.stderr)

    def test_phase_numbers_and_versions_stay_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Phase 1 release",
                body="Phase 1 shipped the store.",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T11:00:01Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Phase 2 plan",
                body="Phase 2 runs benchmarks.",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T11:00:02Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Runtime",
                body="CPython 3.14.6 is the interpreter. Three tools exist.",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T11:00:03Z"),
            )
            phase_1 = recall(home, "Phase 1", project_id=None, global_only=True, include_global=False, budget=3200)
            phase_2 = recall(home, "Phase 2", project_id=None, global_only=True, include_global=False, budget=3200)
            version = recall(home, "3.14.6", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertIn("Phase 1 release", phase_1.text)
            self.assertNotIn("Phase 2 plan", phase_1.text)
            self.assertIn("Phase 2 plan", phase_2.text)
            self.assertNotIn("Phase 1 release", phase_2.text)
            self.assertIn("CPython", version.text)
            self.assertNotIn("Phase 1 release", version.text)
            strict = recall(
                home,
                "Phase 1",
                project_id=None,
                global_only=True,
                include_global=False,
                budget=3200,
                strict=True,
            )
            self.assertIn("Phase 1 release", strict.text)
            self.assertIn("Phase 2 plan", strict.text)

    def test_turkish_unicode_and_exact_title(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="İstanbul notu",
                body="Bu kayıt İstanbul kararını tutar.",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T12:00:01Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Kayıt özeti",
                body="Bu özet yalnızca kaydı anlatır.",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T12:00:02Z"),
            )
            folded = recall(home, "istanbul", project_id=None, global_only=True, include_global=False, budget=3200)
            upper = recall(home, "İSTANBUL", project_id=None, global_only=True, include_global=False, budget=3200)
            dotless = recall(home, "kaydi", project_id=None, global_only=True, include_global=False, budget=3200)
            exact = recall(home, "İstanbul notu", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertIn("İstanbul kararını", folded.text)
            self.assertIn("İstanbul kararını", upper.text)
            self.assertNotIn("kaydı", dotless.text)
            self.assertEqual(_titles(exact.text), ["İstanbul notu"])

    def test_partial_match_skips_one_extra_word(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="decision",
                title="Security boundaries",
                body="Security boundaries reject unsafe symlinks.",
                tags=[],
                supersedes=None,
            )
            result = recall(
                home,
                "What security boundaries exist?",
                project_id=None,
                global_only=True,
                include_global=False,
                budget=3200,
            )
            self.assertEqual(_titles(result.text), ["Security boundaries"])

    def test_irrelevant_query_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            _store_fixture(home)
            result = recall(
                home,
                "banana smoothie recipe",
                project_id=None,
                global_only=True,
                include_global=False,
                budget=3200,
            )
            self.assertEqual(result.records, 0)
            self.assertNotIn("Office snack", result.text)

    def test_fts_query_injection_stays_quoted(self) -> None:
        parsed = parse_query("zzzz OR canaryunique")
        expr = and_expr(parsed.tokens, expand_i=parsed.expand_i)
        self.assertNotIn(" OR ", expr)
        self.assertIn('"zzzz"', expr)
        self.assertIn('"canaryunique"', expr)
        strict = fts_query('title:secret OR *')
        self.assertNotIn(" OR ", strict)
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="misc",
                body="canaryunique",
                tags=[],
                supersedes=None,
            )
            for payload in (
                "zzzz OR canaryunique",
                'secret" OR "canaryunique',
                "body:canaryunique",
                "NEAR(canaryunique, 5)",
                "* OR *",
            ):
                completed = run_cli(home, ["recall", "--global", payload])
                self.assertNotIn("canaryunique", completed.stdout, payload)
                self.assertNotIn("canaryunique", completed.stderr, payload)
            direct = run_cli(home, ["recall", "--global", "canaryunique"])
            self.assertEqual(direct.returncode, 0, direct.stderr)
            self.assertIn("canaryunique", direct.stdout)

    def test_ranking_is_deterministic_and_prefers_the_title(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="weekly notes",
                body="zebraunique target " + ("filler " * 80),
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T13:00:02Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="zebraunique target",
                body="zebraunique target short",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T13:00:01Z"),
            )
            kwargs = dict(project_id=None, global_only=True, include_global=False, budget=3200)
            first = recall(home, "zebraunique target", **kwargs)
            second = recall(home, "zebraunique target", **kwargs)
            self.assertEqual(first.text, second.text)
            self.assertEqual(_titles(first.text), ["zebraunique target", "weekly notes"])
            tight = recall(home, "zebraunique target", project_id=None, global_only=True, include_global=False, budget=500)
            self.assertLessEqual(len(tight.text), 500)
            self.assertLessEqual(tight.chars, 500)
            self.assertIn("zebraunique target", tight.text)
            self.assertNotIn("weekly notes", tight.text)
            self.assertTrue(tight.budget_exceeded)

    def test_duplicate_body_is_returned_once(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            body = "shared canonical sentence about retries"
            run_cli(
                home,
                ["remember", "--global", "--type", "preference", "--title", "Global copy", body],
            )
            run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Project copy", body],
            )
            result = recall(
                home,
                "canonical sentence retries",
                project_id=_project_id(home),
                global_only=False,
                include_global=True,
                budget=3200,
            )
            self.assertEqual(result.records, 1)
            self.assertIn("Project copy", result.text)
            self.assertNotIn("Global copy", result.text)

    def test_cross_project_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            first = Path(raw) / "one"
            second = Path(raw) / "two"
            first.mkdir()
            second.mkdir()
            run_cli(home, ["init", "--path", str(first)])
            run_cli(home, ["init", "--path", str(second)])
            run_cli(
                home,
                ["remember", "--project", "--path", str(first), "--type", "fact", "--title", "Only one", "alpha-isolation-token"],
            )
            leaked = run_cli(home, ["recall", "--path", str(second), "alpha-isolation-token"])
            self.assertEqual(leaked.returncode, 0, leaked.stderr)
            self.assertNotIn("alpha-isolation-token", leaked.stdout)
            kept = run_cli(home, ["recall", "--path", str(first), "alpha-isolation-token"])
            self.assertIn("alpha-isolation-token", kept.stdout)

    def test_existing_markdown_survives_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Durable", "durable body stays"],
            )
            memory = next((home / "projects").glob("*/memory/*.md"))
            before = memory.read_bytes()
            db = next((home / "projects").glob("*/index.sqlite"))
            db.unlink()
            missed = run_cli(home, ["recall", "--path", str(project), "durable"])
            self.assertEqual(missed.returncode, Exit.INDEX)
            rebuilt = run_cli(home, ["status", "--path", str(project), "--rebuild"])
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            found = run_cli(home, ["recall", "--path", str(project), "What is the durable body?"])
            self.assertEqual(found.returncode, 0, found.stderr)
            self.assertIn("durable body stays", found.stdout)
            self.assertEqual(memory.read_bytes(), before)


def _project_id(home: Path) -> str:
    ids = [path.name for path in (home / "projects").iterdir() if path.is_dir()]
    if len(ids) != 1:
        raise AssertionError(ids)
    return ids[0]
