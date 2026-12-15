"""Print a reviewable patch for eligible committed changes. Never edit the checkout."""

from decimal import Decimal
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MARKDOWNLINT = ROOT / ".github/formatters/node_modules/markdownlint-cli/markdownlint.js"


def run(*args, cwd=None, data=b""):
    return subprocess.run(args, cwd=cwd, input=data, capture_output=True, check=True).stdout


def git(*args):
    return run("git", "--no-optional-locks", "--no-replace-objects", *args)


def check_head(head):
    if git("rev-parse", "HEAD").decode().strip() != head:
        raise ValueError("head moved")


def eligible(path):
    parts = tuple(part.casefold().rstrip(" .") for part in path.parts)
    if (set(parts) & {".claude", ".codex", ".git", ".github", "node_modules"}
            or parts[-1] == "package-lock.json" or parts[-1].endswith(".local.json")):
        return False
    if path.suffix == ".ps1":
        return path.parts[:3] == (".spec-flow", "scripts", "powershell")
    if path.suffix == ".md":
        return parts[:2] != (".spec-flow", "scripts")
    return path.suffix == ".json"


def changed_blobs(base, head):
    records = git("diff", "--raw", "--no-abbrev", "--no-renames", "--no-ext-diff",
                  "--diff-filter=AM", "-z", base, head, "--").split(b"\0")
    if records.pop():
        raise ValueError("incomplete diff")
    for index in range(0, len(records), 2):
        _, mode, _, oid, _ = records[index].split()
        name = records[index + 1].decode()
        path = PurePosixPath(name)
        if mode not in (b"100644", b"100755") or not eligible(path):
            continue
        if (path.as_posix() != name or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
                or not name.isprintable()):
            raise ValueError("unsupported filename")
        yield path, git("cat-file", "blob", oid.decode())


def json_value(source):
    # A dictionary would hide dropped duplicate keys. Float rounding can hide precision loss.
    return json.loads(source, object_pairs_hook=tuple, parse_float=Decimal)


def format_blob(path, source, scratch, base):
    if path.suffix == ".json":
        result = run("jq", ".", data=source).replace(b"\r\n", b"\n")
        if json_value(source) != json_value(result):
            raise ValueError("JSON value changed")
        return result
    if path.suffix == ".md":
        # Fixed filenames keep user-controlled paths out of CLI options and glob expansion.
        document = scratch / "document.md"
        document.write_bytes(source)
        (scratch / "rules.json").write_bytes(git("cat-file", "blob", base + ":.markdownlint.json"))
        run("node", MARKDOWNLINT, "--fix", "--config", "rules.json", "document.md", cwd=scratch)
        return document.read_bytes()
    return run("pwsh", "-NoProfile", "-NonInteractive", "-Command",
               "$ErrorActionPreference = 'Stop'; "
               "Import-Module $env:FORMAT_ANALYZER; "
               "[Console]::Write((Invoke-Formatter -ScriptDefinition ([Console]::In.ReadToEnd())))",
               data=source, cwd=scratch)


def proposal(base, head):
    if any(key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                                         "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")):
        raise ValueError("repository override")
    if not all(re.fullmatch("[0-9a-f]{40}", value) for value in (base, head)):
        raise ValueError("full revisions required")
    check_head(head)
    if git("cat-file", "-t", base).strip() != b"commit":
        raise ValueError("base must be a commit")
    ancestor, = git("merge-base", "--all", base, head).decode().splitlines()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        for side in ("a", "b"):
            (scratch / side).mkdir()
        for path, source in changed_blobs(ancestor, head):
            result = format_blob(path, source, scratch, ancestor)
            if result == source:
                continue
            if not result.strip() or b"\0" in source + result:
                raise ValueError("invalid text")
            for side, content in (("a", source), ("b", result)):
                target = scratch / side / path
                target.parent.mkdir(exist_ok=True, parents=True)
                with target.open("xb") as stream:
                    stream.write(content)
        patch = subprocess.run(
            ["git", "-c", "core.autocrlf=false", "diff", "--no-index", "--no-prefix",
             "--no-ext-diff", "--no-textconv", "--no-renames", "--", "a", "b"],
            cwd=scratch, capture_output=True)
        if patch.stderr or patch.returncode != int(bool(patch.stdout)):
            raise ValueError("diff unavailable")
        check_head(head)
        return patch.stdout


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(proposal(*sys.argv[1:]))
    except (ArithmeticError, ValueError, OSError, RecursionError, subprocess.CalledProcessError):
        sys.exit("Could not verify revisions or format all eligible files. No patch issued.")
