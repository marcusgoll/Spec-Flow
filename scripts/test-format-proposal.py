"""Run with Python 3 and Git. Each case uses a private disposable repository."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/format-proposal.py"


class FormatProposalTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="preview test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # Never inherit a caller's repository, index, credential settings or hooks in a fixture.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
        self.git("init", "-q", "--template=")
        self.git("config", "user.name", "Preview test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.write(".markdownlint.json", (ROOT / ".markdownlint.json").read_bytes())
        self.write("unrelated.json", b'{"leave":1}\n')
        self.write("removed.json", b'{"deleted":true}\n')
        self.write("changed file.json", b'{"before":true}\n')
        self.base = self.save()

    def git(self, *args, data=None):
        return subprocess.check_output(["git", *args], cwd=self.root, input=data, env=self.env)

    def write(self, path, data):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def save(self):
        self.git("add", "--", *[p.name for p in self.root.iterdir() if p.name != ".git"])
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD").decode().strip()

    def preview(self, head, base=None, **env):
        return subprocess.run([sys.executable, "-I", "-B", SCRIPT, base or self.base, head],
                              cwd=self.root, env={**self.env, **env}, capture_output=True, timeout=40)

    def test_no_branch_or_comment_write(self):
        yaml = (ROOT / ".github/workflows/auto-fix-ci.yml").read_text(encoding="utf-8")
        self.assertIn("contents: read", yaml)
        self.assertIn("persist-credentials: false", yaml)
        self.assertIn("github.event.pull_request.head.sha", yaml)
        self.assertIn("github.event.pull_request.base.sha", yaml)
        self.assertIn("github.event_name == 'workflow_dispatch' && github.sha || github.event.pull_request.head.sha", yaml)
        self.assertNotIn("github.event.pull_request.head.sha ||", yaml)
        checkout = yaml.index("uses: actions/checkout@")
        for field in ("BASE", "HEAD_SHA"):
            self.assertIn('[[ "$' + field + '" =~ ^[0-9a-f]{40}$ ]]', yaml[:checkout])
        self.assertIn("github.event.pull_request.draft == false", yaml)
        self.assertIn("shellcheck -f diff", yaml)
        for token in (": write", "git add", "git push", "git commit", "createComment"):
            self.assertNotIn(token, yaml)

    def test_only_changed_blobs_and_no_worktree_or_index_input(self):
        self.write("changed file.json", b'{"after":true}\n')
        self.write("added.json", b'{"new":1}\n')
        self.git("rm", "-q", "removed.json")
        for path in [".claude/policy.json", ".codex/tools.json", "package-lock.json",
                     "private.local.json", "sub/node_modules/x.json", ".GitHub/Policy.json",
                     "sub/.Claude/settings.json", ".spec-flow/scripts/bash/README.md"]:
            self.write(path, b'{"excluded":true}\n')
        if os.name != "nt":
            (self.root / "link.json").symlink_to("unrelated.json")
        head = self.save()
        self.write("unrelated.json", b'{"staged":true}\n')
        self.git("add", "unrelated.json")
        self.write("unrelated.json", b'{"unstaged":true}\n')
        self.write("added.json", b'{"modifiedAfterReview":true}\n')
        before = self.git("write-tree"), self.git("diff"), self.git("status", "--porcelain")
        result = self.preview(head)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, self.preview(head).stdout)
        self.assertEqual(result.stdout.count(b"diff --git "), 2)
        self.assertIn(b"changed file.json", result.stdout)
        self.assertIn(b"added.json", result.stdout)
        self.assertIn(b'+  "new": 1', result.stdout)
        self.assertNotIn(b"modifiedAfterReview", result.stdout)
        self.assertEqual(before, (self.git("write-tree"), self.git("diff"),
                                  self.git("status", "--porcelain")))
        self.assertEqual(head, self.git("rev-parse", "HEAD").decode().strip())

    def test_empty_and_wrong_revision(self):
        self.write("no-change.txt", b"not eligible\n")
        head = self.save()
        clean = self.preview(head)
        self.assertEqual((clean.returncode, clean.stdout), (0, b""))
        for result in [self.preview(self.base), self.preview(head, "main"),
                       self.preview(head, "1" * 40)]:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)

    def test_bad_input_does_not_publish_a_partial_patch_or_file_content(self):
        self.write("first.json", b'{"change":true}\n')
        self.write("invalid.json", b"private-test-marker")
        result = self.preview(self.save())
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertNotIn(b"private-test-marker", result.stderr)

    def test_duplicate_keys_and_concatenated_json_fail_closed(self):
        for source in [b'{"field":1,"field":2}', b'{"one":1}\n{"two":2}', b'{"n":NaN}']:
            with self.subTest(source=source):
                self.write("input.json", source)
                result = self.preview(self.save())
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(result.stdout)

    def test_patch_applies_to_reviewed_inputs_only(self):
        self.write("folder/-example file.json", b'{"answer":42}\n')
        head = self.save()
        proposal = self.preview(head)
        self.assertEqual(proposal.returncode, 0, proposal.stderr)
        self.git("apply", "--check", "-", data=proposal.stdout)
        self.git("apply", "-", data=proposal.stdout)
        self.assertIn(b'+  "answer": 42', self.git("diff"))
        stale = subprocess.run(["git", "apply", "--check", "-"], cwd=self.root, env=self.env,
                               input=proposal.stdout, capture_output=True)
        self.assertNotEqual(stale.returncode, 0)
        self.assertFalse(self.git("diff", "--cached"))

    def test_real_markdown_and_powershell_and_failed_formatter(self):
        self.write("docs/guide.md", b"# Title\n\n\n\nText.\n")
        self.write(".spec-flow/scripts/powershell/example.ps1", b"if ($true){Write-Output 1}\n")
        head = self.save()
        preview = self.preview(head)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(preview.stdout.count(b"diff --git "), 2)
        self.assertIn(b"docs/guide.md", preview.stdout)
        self.assertIn(b"example.ps1", preview.stdout)
        self.git("apply", "--check", "-", data=preview.stdout)
        self.assertFalse(self.git("status", "--porcelain"))
        failed = self.preview(head, FORMAT_ANALYZER=str(self.root / "unavailable.psd1"))
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse(failed.stdout)

    def test_head_and_repository_cannot_be_supplied_by_parent_git(self):
        self.write("input.json", b'{"new":1}\n')
        result = self.preview(self.save(), GIT_DIR=str(self.root / ".git"))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
