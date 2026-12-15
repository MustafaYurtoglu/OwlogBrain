import json
import tempfile
import unittest
from pathlib import Path

from owlog.errors import Exit
from owlog.identity import init_project, normalize_origin, path_project_id
from owlog.platform_compat import same_canonical_path
from tests.helpers import git_repo, run_cli


class IdentityTests(unittest.TestCase):
    def test_origin_vectors(self) -> None:
        self.assertEqual(
            normalize_origin("https://GitHub.com/Owlog/Brain.git"),
            "https://github.com/Owlog/Brain",
        )
        self.assertEqual(
            normalize_origin("git@GitHub.com:Owlog/Brain.git"),
            "git@github.com:Owlog/Brain",
        )
        self.assertEqual(
            normalize_origin("ssh://git@GitHub.com/Owlog/Brain/"),
            "ssh://git@github.com/Owlog/Brain",
        )

    def test_non_git_project_uses_path_id(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "notes"
            project.mkdir()
            completed = run_cli(home, ["init", "--path", str(project)])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            expected = path_project_id(project.resolve())
            self.assertIn(f"project_id: {expected}", completed.stdout)
            self.assertIn("shared: false", completed.stdout)
            again = run_cli(home, ["init", "--path", str(project)])
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn(f"project_id: {expected}", again.stdout)
            reg = json.loads((home / "projects" / expected / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(len(reg["paths"]), 1)
            self.assertTrue(same_canonical_path(reg["paths"][0], project.resolve()))

    def test_same_origin_does_not_merge_until_confirmed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            origin = "https://GitHub.com/Owlog/Brain.git"
            first = root / "one"
            second = root / "two"
            git_repo(first, origin)
            git_repo(second, origin)
            left = run_cli(home, ["init", "--path", str(first)])
            right = run_cli(home, ["init", "--path", str(second)])
            self.assertEqual(left.returncode, 0, left.stderr)
            self.assertEqual(right.returncode, 0, right.stderr)
            left_id = _id(left.stdout)
            right_id = _id(right.stdout)
            self.assertNotEqual(left_id, right_id)
            self.assertIn("possible_duplicate", right.stderr)
            self.assertIn("not_shared", right.stderr)
            self.assertNotIn("confirmed_share", right.stderr)
            run_cli(
                home,
                ["remember", "--project", "--path", str(first), "--type", "fact", "--title", "Local", "alpha-only"],
            )
            recalled = run_cli(home, ["recall", "--path", str(second), "alpha-only"])
            self.assertEqual(recalled.returncode, 0, recalled.stderr)
            self.assertNotIn("alpha-only", recalled.stdout)
            shared = run_cli(home, ["init", "--path", str(second), "--share-with", left_id])
            self.assertEqual(shared.returncode, 0, shared.stderr)
            self.assertIn(f"project_id: {left_id}", shared.stdout)
            self.assertIn("shared: true", shared.stdout)
            self.assertIn("confirmed_share", shared.stderr)
            recalled_again = run_cli(home, ["recall", "--path", str(second), "alpha-only"])
            self.assertIn("alpha-only", recalled_again.stdout)
            third = root / "three"
            git_repo(third, origin)
            run_cli(home, ["init", "--path", str(third)])
            run_cli(
                home,
                ["remember", "--project", "--path", str(third), "--type", "fact", "--title", "Kept", "do not rebind"],
            )
            blocked = run_cli(home, ["init", "--path", str(third), "--share-with", left_id])
            self.assertEqual(blocked.returncode, Exit.PATH, blocked.stderr)
            self.assertIn("stored memory", blocked.stderr)

    def test_copied_pointer_is_not_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            first = root / "one"
            second = root / "two"
            first.mkdir()
            second.mkdir()
            run_cli(home, ["init", "--path", str(first)])
            (second / ".owlog").mkdir()
            pointer = (first / ".owlog" / "project.json").read_text(encoding="utf-8")
            (second / ".owlog" / "project.json").write_text(pointer, encoding="utf-8")
            refused = run_cli(home, ["init", "--path", str(second)])
            self.assertEqual(refused.returncode, Exit.PATH, refused.stderr)
            remembered = run_cli(
                home,
                ["remember", "--project", "--path", str(second), "--type", "fact", "--title", "Nope", "hidden"],
            )
            self.assertEqual(remembered.returncode, Exit.UNREGISTERED)

    def test_moved_directory_keeps_id_only_after_share(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            source = root / "place-a"
            source.mkdir()
            first = run_cli(home, ["init", "--path", str(source)])
            project_id = _id(first.stdout)
            moved = root / "place-b"
            source.rename(moved)
            blocked = run_cli(home, ["init", "--path", str(moved)])
            self.assertEqual(blocked.returncode, Exit.PATH, blocked.stderr)
            self.assertIn("--share-with", blocked.stderr)
            confirmed = run_cli(home, ["init", "--path", str(moved), "--share-with", project_id])
            self.assertEqual(confirmed.returncode, 0, confirmed.stderr)
            self.assertIn(project_id, confirmed.stdout)

    def test_init_library_refuses_root_overlap_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            project = Path(raw)
            home = project / "owlog-home"
            completed = run_cli(home, ["init", "--path", str(project)])
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            self.assertFalse((project / ".owlog").exists())

    def test_normalize_used_by_registration(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            project = root / "repo"
            git_repo(project, "git@GitHub.com:Owlog/Brain.git")
            result = init_project(root / "home", project, share_with=None, stamp="2026-12-05T00:00:00Z")
            reg = (root / "home" / "projects" / result.project_id / "project.json").read_text(encoding="utf-8")
            self.assertIn("git@github.com:Owlog/Brain", reg)


def _id(stdout: str) -> str:
    for line in stdout.splitlines():
        if line.startswith("project_id: "):
            return line.split(": ", 1)[1]
    raise AssertionError(stdout)
