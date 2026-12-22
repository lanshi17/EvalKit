#!/usr/bin/env python3
"""Privacy gate for git-auto-commit: scan exactly what is about to leave the machine.

Fail closed. A checker that prints "clean" while it inspected nothing is worse than
a red run - it becomes a permanent green light. Hence the exit codes:

    0  clean
    1  findings           -> block the push, report file:line, wait for a human
    2  could not scan     -> also blocks (not a repo, empty scope, git missing,
                            bad ignore regex)

Usage
    secrets_scan.py                 # staged index (pre-commit)
    secrets_scan.py --range A..B    # committed but unpushed (pre-push, the real gate)
    secrets_scan.py --worktree      # staged + unstaged + untracked (local dirt)

What is read is the content that would actually be published: the index blob for
`staged`, the tip blob for `range`, the file on disk for `worktree`. Reading the
blob rather than the working tree is what stops a dirty tree from hiding a hit.

Optional `.secrets-scan-ignore` at the repo root: one regex per line, `#` starts a
comment. Suppressed lines are always counted and printed, because an ignore filter
that silently swallows a real secret is the exact failure this gate exists to catch.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path
from shutil import which

ASSIGN = re.compile(
    r"(?:api[_-]?key|apikey|secret|password|passwd|pwd|token|credential|"
    r"access[_-]?key|private[_-]?key|auth)[\"' ]*[:=][\"' ]*[^\"' ]{8,}",
    re.IGNORECASE,
)
# Credential *shapes*: cloud keys, GitHub/Slack tokens, JWT, PEM blocks, presigned
# query strings (capability URLs, not passwords), and inlined bearer tokens.
SHAPE = re.compile(
    r"LTAI[A-Za-z0-9]{12,}|AKIA[0-9A-Z]{16}|AKID[A-Za-z0-9]{10,}|"
    r"gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|AIza[0-9A-Za-z_-]{30,}|"
    r"sk-[A-Za-z0-9]{24,}|"
    r"[?&](?:X-Amz-Signature|Signature|Sig|access_token|token|key)=[A-Za-z0-9%_+.~-]{16,}|"
    r"Bearer[ =][A-Za-z0-9._~-]{25,}"
)
MAX_SCAN_BYTES = 8 * 1024 * 1024
NUL = "\x00"


class ScanError(RuntimeError):
    """Anything that prevents a real scan. Always exits 2, never 0."""


def run_git(*args: str) -> bytes:
    try:
        proc = subprocess.run(("git", *args), capture_output=True, check=True)
    except FileNotFoundError as exc:
        raise ScanError("git is not available") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip()
        raise ScanError(f"git {' '.join(args)} failed: {detail}") from exc
    return proc.stdout


def split_nul(blob: bytes) -> list[str]:
    return [name for name in blob.decode(errors="replace").split(NUL) if name]


def parse_mode(argv: list[str]) -> tuple[str, str]:
    if len(argv) < 2:
        return "staged", ""
    flag = argv[1]
    if flag == "--worktree":
        return "worktree", ""
    if flag == "--range":
        if len(argv) < 3 or not argv[2]:
            raise ScanError("--range needs a revision range, e.g. origin/dev..dev")
        return "range", argv[2]
    raise ScanError(f"unknown argument: {flag}")


def scope_files(mode: str, rev: str) -> list[str]:
    if mode == "staged":
        batches = [run_git("diff", "--staged", "--name-only", "--diff-filter=ACMR", "-z")]
    elif mode == "range":
        run_git("rev-parse", "--verify", "--quiet", f"{range_tip(rev)}^0")
        batches = [run_git("diff", "--name-only", "--diff-filter=ACMR", "-z", rev)]
    else:
        batches = [
            run_git("diff", "--staged", "--name-only", "--diff-filter=ACMR", "-z"),
            run_git("diff", "--name-only", "--diff-filter=ACMR", "-z"),
            run_git("ls-files", "--others", "--exclude-standard", "-z"),
        ]
    files: OrderedDict[str, None] = OrderedDict()
    for blob in batches:
        for name in split_nul(blob):
            files.setdefault(name, None)
    return list(files)


def range_tip(rev: str) -> str:
    """The tip whose blobs get published: B in A..B, or the rev itself."""
    normalized = rev.replace("...", "..") if "..." in rev else rev
    return normalized.split("..", 1)[1] if ".." in normalized else rev


def content_for(name: str, mode: str, rev: str, truncated: list[str]) -> str | None:
    """Bytes that would actually be published, or None for binary/unreadable.

    Every mode caps the read so a huge artifact cannot stall the gate; anything capped is
    named on stdout and makes the result PARTIAL, never "clean".
    """
    if mode == "staged":
        spec = f":{name}"
    elif mode == "range":
        spec = f"{range_tip(rev)}:{name}"
    else:
        try:
            with Path(name).open("rb") as fh:
                data = fh.read(MAX_SCAN_BYTES + 1)
        except OSError:
            return None
        return decode_capped(data, name, truncated)
    try:
        data = run_git("show", spec)
    except ScanError:
        return None
    return decode_capped(data, name, truncated)


def decode_capped(data: bytes, name: str, truncated: list[str]) -> str | None:
    if len(data) > MAX_SCAN_BYTES:
        truncated.append(name)
        data = data[:MAX_SCAN_BYTES]
    if NUL.encode() in data:
        return None
    return data.decode("utf-8", errors="replace")


def load_ignore(root: str) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    try:
        with Path(root, ".secrets-scan-ignore").open(encoding="utf-8") as fh:
            for raw in fh:
                line = raw.split("#", 1)[0].strip()
                if not line:
                    continue
                try:
                    patterns.append(re.compile(line))
                except re.error as exc:
                    raise ScanError(f".secrets-scan-ignore: bad regex {line!r}: {exc}") from exc
    except FileNotFoundError:
        pass
    return patterns


def ggshield_status() -> str:
    if which("ggshield") is None:
        return "ggshield absent: pattern scan only (weaker gate, no entropy detection)"
    probe = subprocess.run(("ggshield", "--version"), capture_output=True, text=True, check=False)
    if probe.returncode != 0:
        return "ggshield present but broken: pattern scan only"
    lines = probe.stdout.strip().splitlines()
    version = lines[0] if lines else "unknown version"
    return f"ggshield available ({version}) - run its own scan for entropy-based results"


def main(argv: list[str]) -> int:
    mode, rev = parse_mode(argv)
    root = run_git("rev-parse", "--show-toplevel").decode().strip()
    os.chdir(root)

    files = scope_files(mode, rev)
    if not files:
        raise ScanError("no changed files in scope - nothing checked (refusing to report clean)")

    hits: list[str] = []
    truncated: list[str] = []
    scanned = 0
    for name in files:
        body = content_for(name, mode, rev, truncated)
        if body is None:
            continue
        scanned += 1
        for lineno, line in enumerate(body.splitlines(), start=1):
            if ASSIGN.search(line) or SHAPE.search(line):
                hits.append(f"{name}:{lineno}: {line.strip()[:200]}")

    patterns = load_ignore(root)
    keep: list[str] = []
    dropped: list[str] = []
    for hit in hits:
        (dropped if any(p.search(hit) for p in patterns) else keep).append(hit)

    # worktree mode is advisory: it reports local dirt that is NOT being published, so an
    # incomplete pass there must not block a push of content the range scan already cleared.
    # staged/range cover what actually leaves the machine, so they fail closed.
    advisory = mode == "worktree"
    print(f"== scope: {mode}, {scanned} text file(s) inspected")
    print(f"== {ggshield_status()}")
    # Findings dominate: a detected secret is reported even when the scan was incomplete,
    # so "PARTIAL" can never bury a hit. Only after that does an incomplete pass become the
    # reason to refuse a clean verdict.
    if dropped:
        print(f"== suppressed by .secrets-scan-ignore ({len(dropped)}) - confirm false positives:")
        for line in dropped:
            print(f"   {line}")
    if keep:
        print(f"== FINDINGS ({len(keep)})")
        for line in keep:
            print(f"   {line}")
        print("BLOCK PUSH: remove the secret, read it from the environment, or justify it")
        print("in .secrets-scan-ignore only after confirming it is a false positive.")
        return 1
    if truncated:
        detail = (
            f"read capped at {MAX_SCAN_BYTES // (1024 * 1024)} MB for {len(truncated)} file(s); "
            f"their tails were NOT scanned: {', '.join(truncated[:5])}"
        )
        if advisory:
            print(f"== PARTIAL (advisory): {detail}")
            return 0
        raise ScanError("incomplete scan is never clean: " + detail)
    if scanned == 0:
        message = (
            f"scope held {len(files)} path(s) but none were readable text - nothing was inspected"
        )
        if advisory:
            print(f"== {message}; local dirt only, nothing to report")
            return 0
        raise ScanError(message + " (refusing to report clean)")
    if dropped:
        # Suppression is the documented remedy for a confirmed false positive, and the
        # ignore file is version-controlled so the decision stays auditable - the list
        # above is always printed. Blocking here would make the remedy unpassable.
        print(
            f"== clean ({len(dropped)} finding(s) suppressed by .secrets-scan-ignore) - "
            "verify that list is still accurate before pushing"
        )
        return 0
    print("clean")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except ScanError as exc:
        print(f"SCAN ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
