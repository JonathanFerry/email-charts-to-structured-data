"""Refuse private data in the repository: sign-ins, emails, pictures, workspace files and addresses.

    python scripts/leak_guard.py            # the files git tracks
    python scripts/leak_guard.py --history  # every version of every file in every commit, and the messages

It prints where a problem is and what kind, never the text itself. Extra words to look for, one per
line, can be kept outside the repository in a file named by EMAIL_CHARTS_PRIVATE_WORDS.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

NAMES = re.compile(
    r"(^|/)(config\.toml|(client|token|credentials)[^/]*\.json|\.env[^/]*|workspace[^/]*/.*|"
    r"workspace\.json|run\.json|results/(\d{4}-\d{2}|SUMMARY)\.md|"
    r"[^/]*\.(jsonl|recovered|eml|mbox|png|jpe?g|gif|webp|bmp|tiff?|pdf|bundle))$",
    re.I,
)
SECRETS = {
    "Google client secret": r"GOCSPX-[\w-]{20,}",
    "Google sign-in token": r"\bya29\.[\w-]{20,}|\b1//0[\w-]{30,}",
    "Google client id": r"\b\d{9,}-[a-z0-9]{20,}\.apps\.googleusercontent\.com",
    "API key": r"\bsk-[\w-]{20,}|\bAIza[\w-]{30,}|\bAKIA[A-Z0-9]{16}\b",
    "GitHub token": r"\bgh[pousr]_\w{30,}|\bgithub_pat_\w{30,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "home folder": r"(?:/Users/|/home/|[A-Z]:\\Users\\)(?!runner\b)[A-Za-z][\w.-]+",
    "Gmail message id": r"\b1[0-9a-f]{15}\b",
}
ADDRESS = re.compile(r"\b[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
# Reserved for examples, plus the made-up ones in the tests and the addresses in commit trailers.
MADE_UP = re.compile(
    r"(^|\.)(example|example\.(com|org|net)|bad\.com|users\.noreply\.github\.com|anthropic\.com)$"
)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def problems(data: bytes, words: list[str]) -> list[tuple[int, str]]:
    """Line numbers and kinds. Never the match."""
    if b"\0" in data[:8000]:
        return [(0, "binary file")]
    out = []
    for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), start=1):
        out += [(n, kind) for kind, p in SECRETS.items() if re.search(p, line)]
        out += [(n, "email address") for m in ADDRESS.finditer(line) if not MADE_UP.search(m[1])]
        out += [(n, "private word") for w in words if w.lower() in line.lower()]
    return out


def tracked() -> list[tuple[str, bytes]]:
    names = [n for n in git("ls-files", "-z").decode().split("\0") if n and os.path.isfile(n)]
    out = []
    for n in names:
        with open(n, "rb") as fh:
            out.append((n, fh.read()))
    return out


def history() -> list[tuple[str, bytes]]:
    """Every file version once, plus every commit's message and author."""
    out, seen = [], set()
    for line in git("rev-list", "--all", "--objects").decode().splitlines():
        sha, _, name = line.partition(" ")
        if name and sha not in seen and git("cat-file", "-t", sha).strip() == b"blob":
            seen.add(sha)
            out.append((f"{name} ({sha[:9]})", git("cat-file", "blob", sha)))
    for sha in git("rev-list", "--all").decode().split():
        out.append((f"commit {sha[:9]}", git("show", "-s", "--format=%an %ae%n%cn %ce%n%B", sha)))
    tags = "--format=%(refname) %(taggername) %(taggeremail)%0a%(contents)"
    out.append(("tags", git("for-each-ref", tags, "refs/tags")))
    return out


def every_name() -> set[str]:
    """Every path in every commit. A file that was renamed later has more than one."""
    log = git("log", "--all", "-m", "--root", "--name-only", "--format=", "-z")
    return {n.strip("\n") for n in log.decode("utf-8", "replace").split("\0") if n.strip("\n")}


def main() -> int:
    ap = argparse.ArgumentParser(description="Refuse private data in the repository.")
    ap.add_argument("--history", action="store_true", help="also check every earlier version")
    a = ap.parse_args()
    words: list[str] = []
    if path := os.environ.get("EMAIL_CHARTS_PRIVATE_WORDS"):
        with open(path, encoding="utf-8") as fh:
            words = [w.strip() for w in fh if w.strip()]
    found = 0
    items = tracked() + (history() if a.history else [])
    names = {n for n, _ in tracked()} | (every_name() if a.history else set())
    for n, name in enumerate(sorted(names), start=1):
        if NAMES.search(name):
            found += 1
            print(f"{name}: a kind of file that must stay private")
        for _, kind in problems(name.encode(), words):  # so the name itself can't be shown
            found += 1
            print(f"file name {n} of {len(names)} in A-Z order: {kind}")
    for name, data in items:
        for line, kind in problems(data, words):
            found += 1
            print(f"{name}, line {line}: {kind}")
    print(f"Checked {len(items)} files and versions: {found or 'no'} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
