"""Commit message validation and self-contained hook generator for UXor.

Enforces ``CONTRIBUTING.md#commits-and-pull-requests`` subject format and runs
offline GitHub mention and AI-attribution checks matching
``tools/check_github_mentions.py`` on the cleanup-adjusted commit message.

``./tools/dev hooks install`` renders a self-contained, immutable Python script
directly into the repository's ``.git/hooks/commit-msg`` with a static JSON
snapshot of ``.github/mention-allowlist`` and ``.github/ai-credits`` so the
installed hook never imports or executes files from the mutable working tree.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.check_github_mentions import (  # noqa: E402
    find_attribution,
    find_disallowed_mentions,
    read_credits,
    redact_disallowed_mentions,
)
from tools.lib.kit import REPO_ROOT  # noqa: E402

MANAGED_HOOK_MARKER: str = "# uxor-managed-hook:"
MANAGED_HOOK_HEADER: str = "# uxor-managed-hook: commit-msg v1"

ALLOWED_TYPES: tuple[str, ...] = ("feat", "fix", "docs", "test", "ci", "chore", "refactor")
MAX_SUBJECT_LENGTH: int = 72

_SCISSORS_RE = re.compile(r"^# -+ >8 -+\s*$")
_EXEMPT_PREFIXES: tuple[str, ...] = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")
_SUBJECT_RE = re.compile(
    rf"^(?:{'|'.join(ALLOWED_TYPES)})\([a-z0-9]+(?:-[a-z0-9]+)*\): \S.*$"
)
_GIT_STATUS_HEADER_PREFIXES: tuple[str, ...] = (
    "# Please enter the commit message",
    "# On branch ",
    "# HEAD detached",
    "# Not currently on any branch",
    "# Initial commit",
    "# No commits yet",
    "# Changes to be committed:",
    "# Changes not staged",
    "# Untracked files:",
    "# Unmerged paths:",
    "# Ignored files:",
    "# Conflicts:",
    "# It looks like you may be committing",
    "# You are currently ",
    "# interactive rebase in progress",
    "# rebase in progress",
    "# Last command",
    "# Next command",
    "# All conflicts fixed",
    "# Author:",
    "# Committer:",
    "# Date:",
)


def read_git_commit_cleanup(cwd: Path | None = None) -> str | None:
    """Return effective ``git config --get commit.cleanup`` (lowercased) or ``None``."""
    try:
        proc = subprocess.run(
            ["git", "config", "--get", "commit.cleanup"],
            cwd=str(cwd) if cwd is not None else None,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip().lower()
    return val if val else None


def strip_commit_comments(raw_text: str, *, cleanup: str | None = None) -> str:
    """Strip git scissor diffs and Git comment blocks matching ``commit.cleanup``.

    Always cuts at Git's scissor line (``# --- >8 ---``) and everything after it.
    Only strips arbitrary ``#``-prefixed lines when ``cleanup`` is explicitly
    ``strip``; in default, ``whitespace``, ``scissors``, or ``verbatim`` mode,
    only Git's trailing auto-generated status comment block is stripped so
    ``# Heading`` lines in ``git commit -m`` / ``-F`` messages stay checked.
    """
    lines: list[str] = []
    for line in raw_text.splitlines():
        if _SCISSORS_RE.match(line):
            break
        lines.append(line)

    if (cleanup or "").strip().lower() == "strip":
        kept = [line for line in lines if not line.startswith("#")]
    else:
        end = len(lines)
        while end > 0 and not lines[end - 1].strip():
            end -= 1

        region_start = end
        while region_start > 0:
            candidate = lines[region_start - 1]
            if not candidate.strip() or candidate.startswith("#"):
                region_start -= 1
            else:
                break

        cut_idx: int | None = None
        for idx in range(region_start, end):
            if lines[idx].startswith(_GIT_STATUS_HEADER_PREFIXES):
                cut_idx = idx
                break

        kept = lines[:cut_idx] if cut_idx is not None else lines[:end]

    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept)


def validate_subject(subject: str) -> list[str]:
    """Validate a commit subject line against ``CONTRIBUTING.md``."""
    stripped = subject.strip()
    if not stripped:
        return ["Commit subject must not be empty."]

    if stripped.startswith(_EXEMPT_PREFIXES):
        return []

    problems: list[str] = []
    if _SUBJECT_RE.match(stripped) is None:
        problems.append(
            "Commit subject must match 'type(scope): summary' "
            f"(type in {', '.join(ALLOWED_TYPES)}; scope in lower-kebab-case; "
            "see CONTRIBUTING.md#commits-and-pull-requests)."
        )
    if len(stripped) > MAX_SUBJECT_LENGTH:
        problems.append(
            f"Commit subject must be <= {MAX_SUBJECT_LENGTH} characters (got {len(stripped)})."
        )
    if stripped.endswith("."):
        problems.append("Commit subject must not end with a trailing period.")
    return problems


def _read_allowlist_file(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Required commit-msg policy file cannot be read: {path}: {exc}") from exc
    return [
        entry
        for line in text.splitlines()
        if (entry := line.strip()) and not entry.startswith("#")
    ]


def load_policy_snapshot(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Read ``.github/mention-allowlist`` and ``.github/ai-credits`` into a static snapshot."""
    allow_file = repo_root / ".github" / "mention-allowlist"
    credits_file = repo_root / ".github" / "ai-credits"

    for required in (allow_file, credits_file):
        if not required.is_file():
            raise ValueError(f"Required commit-msg policy file not found: {required}")

    allowed = _read_allowlist_file(allow_file)
    credits = read_credits(credits_file, required=True)
    return {
        "allowed_mentions": allowed,
        "ai_credits": credits,
    }


def _check_policy_on_message(stripped_message: str, policy: Mapping[str, Any]) -> list[str]:
    allowed = policy.get("allowed_mentions", ())
    credits = policy.get("ai_credits", {"product": [], "vendor": [], "qualifier": [], "address": []})
    text = stripped_message + "\n"
    problems: list[str] = []

    for finding in find_disallowed_mentions(text, allowed):
        raw_line = (
            f"commit-msg:{finding['line']}:{finding['column']}: "
            f"disallowed GitHub mention {finding['token']} on commit-message"
        )
        problems.append(redact_disallowed_mentions(raw_line, allowed))

    for credit in find_attribution(text, credits):
        problems.append(
            f"commit-msg:{credit['line']}:{credit['column']}: "
            f"disallowed AI attribution ({credit['kind']}) on commit-message"
        )

    return problems


def check_mentions_and_credits(
    stripped_message: str,
    repo_root: Path = REPO_ROOT,
    *,
    policy: Mapping[str, Any] | None = None,
) -> list[str]:
    """Run offline GitHub mention and AI-attribution checks on ``stripped_message``."""
    if policy is None:
        try:
            policy = load_policy_snapshot(repo_root)
        except ValueError as exc:
            return [str(exc)]
    return _check_policy_on_message(stripped_message, policy)


def validate_commit_message(
    raw_text: str,
    repo_root: Path = REPO_ROOT,
    *,
    cleanup: str | None = None,
    policy: Mapping[str, Any] | None = None,
) -> list[str]:
    """Strip comments/scissors, validate subject format, and run mention/AI-credit checks."""
    stripped = strip_commit_comments(raw_text, cleanup=cleanup)
    if not stripped:
        return ["Commit message is empty."]

    subject = stripped.splitlines()[0]
    problems = validate_subject(subject)
    problems.extend(check_mentions_and_credits(stripped, repo_root=repo_root, policy=policy))
    return problems


_STANDALONE_HOOK_TEMPLATE = r'''#!/usr/bin/env -S python3 -I -S -B
__MANAGED_HEADER__
"""Self-contained immutable UXor commit-msg hook.

Installed by ``./tools/dev hooks install`` with a static snapshot of the
repository's mention allowlist and AI-credit policy. Never imports or executes
files from the mutable working tree.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

_POLICY_JSON = __POLICY_JSON_REPR__
_POLICY = json.loads(_POLICY_JSON)

ALLOWED_TYPES = ("feat", "fix", "docs", "test", "ci", "chore", "refactor")
MAX_SUBJECT_LENGTH = 72

_SCISSORS_RE = re.compile(r"^# -+ >8 -+\s*$")
_EXEMPT_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ", "amend! ")
_SUBJECT_RE = re.compile(
    rf"^(?:{'|'.join(ALLOWED_TYPES)})\([a-z0-9]+(?:-[a-z0-9]+)*\): \S.*$"
)
_GIT_STATUS_HEADER_PREFIXES = __GIT_STATUS_HEADERS_REPR__

_LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
_MENTION_RE = re.compile(
    rf"(^|[^A-Za-z0-9_])@({_LOGIN})(?:/({_LOGIN}))?(?![A-Za-z0-9-])",
    re.MULTILINE,
)
_CREDIT_TRAILER_RE = re.compile(
    r"^[ \t]*([A-Za-z]+(?:-[A-Za-z]+)*-by)[ \t]*:[ \t]*(.*?)[ \t]*\r?$",
    re.IGNORECASE | re.MULTILINE,
)
_CREDIT_FOOTER_PHRASE_RE = re.compile(
    r"((?:generated|created|made|written|built|assisted)[ \t]+(?:with|by|using)[ \t]+)([^\r\n]*)",
    re.IGNORECASE,
)
_TRAILER_LINE_RE = re.compile(r"^(?:[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*:[ \t]*\S|[ \t]+\S)")
_PARAGRAPH_GAP_RE = re.compile(r"\r?\n(?:[ \t]*\r?\n)+")
_LINE_SPLIT_RE = re.compile(r"\r?\n")
_TRAILER_ANGLE_RE = re.compile(r"^(.*?)[ \t]*<([^<>]*)>\Z")
_OUTER_QUOTES_RE = re.compile(r"""^["']|["']\Z""")
_BOT_SUFFIX_RE = re.compile(r"\[bot\]\Z", re.IGNORECASE)
_BARE_ADDRESS_RE = re.compile(r"^\S+@\S+\Z")
_GH_BOT_NOREPLY_RE = re.compile(r"^(?:[0-9]+\+)?(.+)\[bot\]@users\.noreply\.github\.com\Z")
_FOOTER_LINK_RE = re.compile(r"""^[\s*_"']*\[([^\]]*)""")
_FOOTER_SPLIT_RE = re.compile(
    r"[,;:!?()]|\.(?:\s|\Z)|\s(?:and|by|for|from|in|on|via|with|using)\s",
    re.IGNORECASE,
)
_FOOTER_STRIP_RE = re.compile(r"""^[\s*_"'\[]+|[\s*_"'\]]+\Z""")


def _read_git_commit_cleanup() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "config", "--get", "commit.cleanup"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip().lower()
    return val if val else None


def _strip_commit_comments(raw_text: str, cleanup: str | None = None) -> str:
    lines: list[str] = []
    for line in raw_text.splitlines():
        if _SCISSORS_RE.match(line):
            break
        lines.append(line)

    if (cleanup or "").strip().lower() == "strip":
        kept = [line for line in lines if not line.startswith("#")]
    else:
        end = len(lines)
        while end > 0 and not lines[end - 1].strip():
            end -= 1

        region_start = end
        while region_start > 0:
            candidate = lines[region_start - 1]
            if not candidate.strip() or candidate.startswith("#"):
                region_start -= 1
            else:
                break

        cut_idx = None
        for idx in range(region_start, end):
            if lines[idx].startswith(_GIT_STATUS_HEADER_PREFIXES):
                cut_idx = idx
                break

        kept = lines[:cut_idx] if cut_idx is not None else lines[:end]

    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept)


def _validate_subject(subject: str) -> list[str]:
    stripped = subject.strip()
    if not stripped:
        return ["Commit subject must not be empty."]
    if stripped.startswith(_EXEMPT_PREFIXES):
        return []
    problems: list[str] = []
    if _SUBJECT_RE.match(stripped) is None:
        problems.append(
            "Commit subject must match 'type(scope): summary' "
            f"(type in {', '.join(ALLOWED_TYPES)}; scope in lower-kebab-case; "
            "see CONTRIBUTING.md#commits-and-pull-requests)."
        )
    if len(stripped) > MAX_SUBJECT_LENGTH:
        problems.append(
            f"Commit subject must be <= {MAX_SUBJECT_LENGTH} characters (got {len(stripped)})."
        )
    if stripped.endswith("."):
        problems.append("Commit subject must not end with a trailing period.")
    return problems


def _normalize(value: str) -> str:
    return value[1:].lower() if value.startswith("@") else value.lower()


def _location_at(text: str, offset: int) -> dict[str, int]:
    before = text[:offset]
    lines = before.split("\n")
    return {"line": len(lines), "column": len(lines[-1]) + 1}


def _find_disallowed_mentions(text: str, allowed: list[str]) -> list[dict[str, object]]:
    allowlist = {_normalize(item) for item in allowed}
    findings: list[dict[str, object]] = []
    for match in _MENTION_RE.finditer(text):
        prefix = match.group(1)
        account = match.group(2)
        team = match.group(3)
        value = f"{account}/{team}" if team else account
        token = f"@{value}"
        offset = match.start() + len(prefix)
        if _normalize(value) not in allowlist:
            loc = _location_at(text, offset)
            findings.append({"token": token, "offset": offset, "line": loc["line"], "column": loc["column"]})
    return findings


def _redact_disallowed_mentions(text: str, allowed: list[str]) -> str:
    output = text
    for finding in reversed(_find_disallowed_mentions(text, allowed)):
        offset = int(finding["offset"])
        token = str(finding["token"])
        output = f"{output[:offset]}[redacted mention]{output[offset + len(token):]}"
    return output


def _any_escaped(values: list[str]) -> str:
    return "|".join(re.escape(value) for value in values)


def _product_name_pattern(credits: dict[str, list[str]]) -> re.Pattern[str]:
    vendors = _any_escaped(credits["vendor"])
    products = _any_escaped(credits["product"])
    qualifiers = _any_escaped(credits["qualifier"])
    vendor_prefix = f"(?:(?:{vendors})[ \\t]+)?" if vendors else ""
    product_part = f"{vendor_prefix}(?:{products})"
    version_part = r"(?:[ \t-]+\S+)*?[ \t-]+v?[0-9]\S*(?:[ \t-]+\S+)*"
    if qualifiers:
        suffix = f"(?:[ \\t-]+(?:{qualifiers})|{version_part})?"
    else:
        suffix = f"(?:{version_part})?"
    return re.compile(rf"^{product_part}{suffix}\Z", re.IGNORECASE)


def _trailer_credit(value: str, credits: dict[str, list[str]], pattern: re.Pattern[str]) -> bool:
    parts = _TRAILER_ANGLE_RE.match(value)
    who = (parts.group(1) if parts else value).strip()
    who = _OUTER_QUOTES_RE.sub("", who)
    who = _BOT_SUFFIX_RE.sub("", who)
    address = (
        parts.group(2)
        if parts
        else (value if _BARE_ADDRESS_RE.match(value) else "")
    ).strip().lower()
    bot = _GH_BOT_NOREPLY_RE.match(address)
    return bool(
        (who and pattern.match(who.strip()) is not None)
        or (address in credits["address"])
        or (bot and pattern.match(bot.group(1).strip()) is not None)
    )


def _footer_name(rest: str) -> str:
    link = _FOOTER_LINK_RE.match(rest)
    target = link.group(1) if link else rest
    words = _FOOTER_SPLIT_RE.split(target, maxsplit=1)[0]
    return _FOOTER_STRIP_RE.sub("", words)


def _skip_non_letter_lines(segment: str) -> int:
    pos = 0
    while True:
        nl = segment.find("\n", pos)
        if nl == -1:
            return pos
        if any(unicodedata.category(ch).startswith("L") for ch in segment[pos:nl]):
            return pos
        pos = nl + 1


def _match_credit_footer(segment: str) -> tuple[int, str, str] | None:
    idx = 0
    length = len(segment)
    while idx < length:
        ch = segment[idx]
        if ch == "\n":
            break
        category = unicodedata.category(ch)
        if category.startswith("L") or category.startswith("N"):
            break
        idx += 1
    match = _CREDIT_FOOTER_PHRASE_RE.match(segment, idx)
    if not match:
        return None
    return match.start(1), match.group(1), match.group(2)


def _footer_starts(text: str) -> list[int]:
    end = len(text.rstrip())
    prefix = text[:end]
    starts = [0] + [gap.end() for gap in _PARAGRAPH_GAP_RE.finditer(prefix)]
    last = starts[-1]
    last_lines = _LINE_SPLIT_RE.split(text[last:end])
    trailers = all(_TRAILER_LINE_RE.match(line) is not None for line in last_lines)
    start = starts[-2] if (trailers and len(starts) > 1) else last
    lettered = _skip_non_letter_lines(text[start:end])
    return [start + lettered]


def _find_attribution(text: str, credits: dict[str, list[str]]) -> list[dict[str, object]]:
    if not credits.get("product"):
        return []
    pattern = _product_name_pattern(credits)
    findings: list[dict[str, object]] = []

    for match in _CREDIT_TRAILER_RE.finditer(text):
        if not _trailer_credit(match.group(2), credits, pattern):
            continue
        offset = match.start(1)
        loc = _location_at(text, offset)
        findings.append(
            {
                "kind": f"{match.group(1)} trailer",
                "offset": offset,
                "line": loc["line"],
                "column": loc["column"],
            }
        )

    for start in _footer_starts(text):
        footer = _match_credit_footer(text[start:])
        if footer is None:
            continue
        phrase_offset, _phrase, rest = footer
        if pattern.match(_footer_name(rest).strip()) is None:
            continue
        offset = start + phrase_offset
        loc = _location_at(text, offset)
        findings.append(
            {
                "kind": "footer",
                "offset": offset,
                "line": loc["line"],
                "column": loc["column"],
            }
        )

    findings.sort(key=lambda item: int(item["offset"]))
    return findings


def _validate_message(raw_text: str, cleanup: str | None = None) -> list[str]:
    stripped = _strip_commit_comments(raw_text, cleanup=cleanup)
    if not stripped:
        return ["Commit message is empty."]

    subject = stripped.splitlines()[0]
    problems = _validate_subject(subject)
    allowed = list(_POLICY.get("allowed_mentions", []))
    credits = _POLICY.get("ai_credits", {"product": [], "vendor": [], "qualifier": [], "address": []})
    text = stripped + "\n"

    for finding in _find_disallowed_mentions(text, allowed):
        raw_line = (
            f"commit-msg:{finding['line']}:{finding['column']}: "
            f"disallowed GitHub mention {finding['token']} on commit-message"
        )
        problems.append(_redact_disallowed_mentions(raw_line, allowed))

    for credit in _find_attribution(text, credits):
        problems.append(
            f"commit-msg:{credit['line']}:{credit['column']}: "
            f"disallowed AI attribution ({credit['kind']}) on commit-message"
        )

    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        sys.stderr.write("commit-msg: missing commit message file argument\n")
        return 2
    if args[0] in ("-h", "--help"):
        sys.stderr.write("Usage: commit-msg <commit-msg-file>\n")
        return 0
    if len(args) != 1 or args[0].startswith("-"):
        sys.stderr.write("Usage: commit-msg <commit-msg-file>\n")
        return 2

    msg_file = args[0]
    try:
        raw_text = Path(msg_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write(f"commit-msg: cannot read {msg_file}: {exc}\n")
        return 2

    problems = _validate_message(raw_text, cleanup=_read_git_commit_cleanup())
    if problems:
        sys.stderr.write("commit-msg rejected:\n")
        for problem in problems:
            sys.stderr.write(f"  - {problem}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def render_commit_msg_hook(repo_root: Path = REPO_ROOT) -> str:
    """Render a self-contained, immutable Python ``commit-msg`` hook script.

    Embeds a static JSON snapshot of ``.github/mention-allowlist`` and
    ``.github/ai-credits`` read from ``repo_root`` at install time so the
    installed hook executes with zero working-tree imports or file reads.
    """
    snapshot = load_policy_snapshot(repo_root)
    policy_json = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, allow_nan=False)
    script = _STANDALONE_HOOK_TEMPLATE.replace("__MANAGED_HEADER__", MANAGED_HOOK_HEADER)
    script = script.replace("__POLICY_JSON_REPR__", repr(policy_json))
    script = script.replace("__GIT_STATUS_HEADERS_REPR__", repr(_GIT_STATUS_HEADER_PREFIXES))
    return script


def main(
    argv: Sequence[str] | None = None,
    *,
    stderr: Any = None,
) -> int:
    err = sys.stderr if stderr is None else stderr
    args = list(sys.argv[1:] if argv is None else argv)
    repo_root = REPO_ROOT
    msg_file: str | None = None

    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--repo-root":
            if idx + 1 >= len(args):
                err.write("commit-msg: missing value for --repo-root\n")
                return 2
            repo_root = Path(args[idx + 1]).resolve()
            idx += 2
            continue
        if arg.startswith("--repo-root="):
            repo_root = Path(arg.split("=", 1)[1]).resolve()
            idx += 1
            continue
        if arg in ("-h", "--help"):
            err.write("Usage: commit-msg [--repo-root <dir>] <commit-msg-file>\n")
            return 0
        if arg.startswith("-"):
            err.write(f"commit-msg: unknown option: {arg}\n")
            return 2
        if msg_file is not None:
            err.write(f"commit-msg: unexpected extra argument: {arg}\n")
            return 2
        msg_file = arg
        idx += 1

    if msg_file is None:
        err.write("commit-msg: missing commit message file argument\n")
        return 2

    try:
        raw_text = Path(msg_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        err.write(f"commit-msg: cannot read {msg_file}: {exc}\n")
        return 2

    cleanup = read_git_commit_cleanup(cwd=repo_root)
    problems = validate_commit_message(raw_text, repo_root=repo_root, cleanup=cleanup)
    if problems:
        err.write("commit-msg rejected:\n")
        for problem in problems:
            err.write(f"  - {problem}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
