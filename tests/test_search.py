import json
import tempfile
import unittest
from pathlib import Path

from owlog.budget import TOKEN_METHOD, compose, fit
from owlog.errors import Exit
from owlog.index import analyze_terms, assert_fts5, fts_query
from owlog.search import recall
from owlog.store import ensure_home
from tests.helpers import clock_at, run_cli
import sqlite3


class SearchTests(unittest.TestCase):
    def test_empty_results_are_success(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            completed = run_cli(home, ["recall", "--path", str(project), "missing"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("# records: 0", completed.stdout)
            self.assertIn(TOKEN_METHOD, completed.stdout)
            self.assertNotIn("provider_input_tokens", completed.stdout)
            chars = _field(completed.stdout, "chars")
            estimate = _field(completed.stdout, "token_estimate")
            self.assertEqual(int(estimate), int(chars) // 4)
            self.assertEqual(int(chars), len(completed.stdout))

    def test_budget_includes_formatting_and_stops_on_a_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Alpha", "alpha body"],
            )
            run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Beta", "beta body"],
            )
            wide = run_cli(home, ["recall", "--path", str(project), "--budget-chars", "3200", "body"])
            self.assertEqual(wide.returncode, 0, wide.stderr)
            self.assertIn("alpha body", wide.stdout)
            self.assertIn("beta body", wide.stdout)
            self.assertLessEqual(len(wide.stdout), 3200)
            tight = run_cli(home, ["recall", "--path", str(project), "--budget-chars", "280", "body"])
            self.assertEqual(tight.returncode, 0, tight.stderr)
            self.assertLessEqual(len(tight.stdout), 280)
            self.assertEqual(len(tight.stdout), int(_field(tight.stdout, "chars")))
            bodies = int("alpha body" in tight.stdout) + int("beta body" in tight.stdout)
            self.assertLessEqual(bodies, 1)
            if bodies == 0:
                self.assertIn("# budget_exceeded: true", tight.stdout)

    def test_oversize_record_is_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Huge",
                body="x" * 500,
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T00:00:00Z"),
            )
            completed = run_cli(home, ["recall", "--global", "--budget-chars", "200", "Huge"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn("xxx", completed.stdout)
            self.assertIn("# budget_exceeded: true", completed.stdout)
            self.assertLessEqual(len(completed.stdout), 200)

    def test_title_ranks_above_a_long_body_mention(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="alpha widget",
                body="short note",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T00:00:01Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="misc",
                body="alpha " + ("filler " * 400),
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T00:00:02Z"),
            )
            result = recall(home, "alpha", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertLess(result.text.find("alpha widget"), result.text.find("filler"))

    def test_english_stem_and_turkish_limits(self) -> None:
        self.assertEqual(analyze_terms("memory"), analyze_terms("memories"))
        self.assertNotEqual(analyze_terms("bellek"), analyze_terms("bellekler"))
        self.assertNotEqual(analyze_terms("kaydı"), analyze_terms("kaydi"))
        self.assertEqual(analyze_terms("ağaç"), analyze_terms("agac"))
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Proje belleği",
                body="Bu bellek kaydı İstanbul kararını tutar.\n",
                tags=["turkce"],
                supersedes=None,
                clock=clock_at("2026-12-05T03:00:00Z"),
            )
            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Memory model",
                body="Persistence notes",
                tags=[],
                supersedes=None,
                clock=clock_at("2026-12-05T03:00:01Z"),
            )
            turkish = recall(home, "bellek", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertIn("İstanbul", turkish.text)
            plural = recall(home, "bellekler", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertNotIn("İstanbul", plural.text)
            english = recall(home, "memories", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertIn("Memory model", english.text)
            folded = recall(home, "istanbul", project_id=None, global_only=True, include_global=False, budget=3200)
            self.assertIn("bellek", folded.text)

    def test_query_operators_are_literals(self) -> None:
        query = fts_query('title:secret OR *')
        self.assertNotIn(" OR ", query)
        self.assertIn('"title:secret"', query)
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="other",
                body="other",
                tags=[],
                supersedes=None,
            )
            completed = run_cli(home, ["recall", "--global", "title:secret OR *"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn("\nother\n", completed.stdout)

    def test_fts5_probe_failure(self) -> None:
        class Fake:
            def execute(self, _sql, *_args):
                raise sqlite3.OperationalError("no such module: fts5")

            def close(self) -> None:
                return None

        with self.assertRaises(Exception) as caught:
            assert_fts5(Fake())  # type: ignore[arg-type]
        self.assertEqual(caught.exception.code, Exit.INDEX)
        self.assertIn("FTS5", caught.exception.message)

    def test_header_fits_minimum_budget(self) -> None:
        for scope in ("global", "project", "project+preferences"):
            text = compose(scope, [], 200, False)
            self.assertLessEqual(len(text), 200)
        text, exceeded = fit("project", ["---\nid: x\ntitle: t\ntype: fact\n---\n" + ("y" * 5000)], 200)
        self.assertTrue(exceeded)
        self.assertLessEqual(len(text), 200)

    def test_relevance_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            queries = [f"topic{i:02d}" for i in range(10)]
            for i, word in enumerate(queries):
                remember(
                    home,
                    scope="global",
                    project_id=None,
                    type_name="fact",
                    title=f"{word} note",
                    body=f"relevant record number {i} only",
                    tags=[],
                    supersedes=None,
                    clock=clock_at(f"2026-12-05T04:00:{i:02d}Z"),
                )
            for i in range(5):
                remember(
                    home,
                    scope="global",
                    project_id=None,
                    type_name="fact",
                    title=f"distractor {i}",
                    body=f"unrelated filler words about weather {i}",
                    tags=[],
                    supersedes=None,
                    clock=clock_at(f"2026-12-05T05:00:{i:02d}Z"),
                )
            hits = 0
            polluted = 0
            for word in queries:
                result = recall(home, word, project_id=None, global_only=True, include_global=False, budget=3200)
                if word in result.text:
                    hits += 1
                if "distractor" in result.text:
                    polluted += 1
                self.assertFalse(result.budget_exceeded)
            self.assertEqual(hits, 10)
            self.assertEqual(polluted, 0)

    def test_bench_file_marks_provider_tokens_unobservable(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            from owlog.store import remember

            remember(
                home,
                scope="global",
                project_id=None,
                type_name="fact",
                title="Bench",
                body="measure me",
                tags=[],
                supersedes=None,
            )
            completed = run_cli(home, ["recall", "--global", "--record-bench", "measure"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            line = json.loads((home / "bench.jsonl").read_text(encoding="utf-8"))
            self.assertEqual(line["provider_input_tokens"], "unobservable")
            self.assertEqual(line["subscription_usage"], "unobservable")
            self.assertEqual(line["token_estimate"], line["chars"] // 4)
            self.assertNotIn("measure me", json.dumps(line))
            if __import__("sys").platform == "darwin":
                self.assertEqual(line["ru_maxrss_unit"], "bytes")
            status = run_cli(home, ["status", "--rebuild", "--record-bench"])
            self.assertEqual(status.returncode, 0, status.stderr)
            rows = (home / "bench.jsonl").read_text(encoding="utf-8").splitlines()
            rebuilt = json.loads(rows[-1])
            self.assertIn("index_latency_ms", rebuilt)
            self.assertGreaterEqual(rebuilt["index_latency_ms"], 0)


def _field(text: str, name: str) -> str:
    prefix = f"# {name}: "
    for line in text.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :]
    raise AssertionError(name)
