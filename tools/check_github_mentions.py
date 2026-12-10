#!/usr/bin/env python3
"""Reject undeclared GitHub mentions and AI attribution in outbound text.

Fails when outbound GitHub text (a pull request's title or description, a commit message) holds a
token GitHub can read as an account or team reference: an at-sign followed by a login, alone or as
org/team, case-insensitive. Such a token notifies or links whoever holds that name, now or after
they register it, so none is allowed unless it is named, for this repository, in
.github/mention-allowlist (or with --allow). The check is offline and deny by default: it never
asks GitHub whether a name exists, and it stays strict inside Markdown code spans and fences,
which a later copy (a pull request description becoming a merge commit) need not keep. E-mail-like
text and a token glued to a word (an address, a package path) are not references and pass.
CONTRIBUTING.md, *Commits and pull requests*; .github/workflows/metadata.yml runs it on every pull
request.

It also fails on AI attribution (AGENTS.md, *UXor publication*): a `<Word>-by:` trailer whose name
or address is an AI assistant's or a tool's, or a "Generated with" footer crediting one, as the
list names them (--ai-credits-file, or else .github/ai-credits beside this tool; a copy of the
tool alone, with neither, applies the mention rule). Only those two forms are read, and a trailer
is matched by its whole identity, so prose that names a product or its files passes, and so does a
person whose name holds a product's word. With --commit, the message comes from the repository in
the working directory, and the attribution rule applies only to a commit that neither origin/dev
nor origin/main holds yet: older commits keep the text they were merged with. The mention rule
applies to every commit.

Usage:
    python3 tools/check_github_mentions.py [--allow NAME] [--allow-file FILE]
        [--ai-credits-file FILE] [--surface NAME] [--json] [--redact]
        [--commit REV ...] [file ...]

Exit status 0 when nothing undeclared is found, 1 naming each finding, 2 on bad usage.
"""

from collections.abc import Callable, Iterable
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
import unicodedata

_LOGIN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"
_MENTION_RE = re.compile(
    rf"(^|[^A-Za-z0-9_])@({_LOGIN})(?:/({_LOGIN}))?(?![A-Za-z0-9-])",
    re.MULTILINE,
)

# The products, vendors, qualifiers and no-reply addresses of the AI assistants and tools a credit must not name.
CREDITS_FILE = Path(__file__).resolve().parent.parent / ".github" / "ai-credits"

# A trailer of the `<Word>-by:` family (Co-authored-by, Assisted-by, Generated-by), a line of its own.
_CREDIT_TRAILER_RE = re.compile(
    r"^[ \t]*([A-Za-z]+(?:-[A-Za-z]+)*-by)[ \t]*:[ \t]*(.*?)[ \t]*\r?$",
    re.IGNORECASE | re.MULTILINE,
)

# A footer line phrase saying how the work was produced (following optional non-letter/non-number prefix).
_CREDIT_FOOTER_PHRASE_RE = re.compile(
    r"((?:generated|created|made|written|built|assisted)[ \t]+(?:with|by|using)[ \t]+)([^\r\n]*)",
    re.IGNORECASE,
)

# A line of a trailer block (Key: value), or the continuation of one.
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

_VALUE_OPTIONS = frozenset({"--allow", "--allow-file", "--ai-credits-file", "--surface", "--commit"})


def _normalize(value: str) -> str:
    return value[1:].lower() if value.startswith("@") else value.lower()


def _location_at(text: str, offset: int) -> dict[str, int]:
    before = text[:offset]
    lines = before.split("\n")
    return {"line": len(lines), "column": len(lines[-1]) + 1}


def find_disallowed_mentions(text: str, allowed: Iterable[str] = ()) -> list[dict[str, Any]]:
    """Return all undeclared GitHub mention-shaped tokens in text with 1-based line and column."""
    allowlist = {_normalize(item) for item in allowed}
    findings: list[dict[str, Any]] = []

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


def read_credits(filename: str | os.PathLike[str] = CREDITS_FILE, *, required: bool | None = None) -> dict[str, list[str]]:
    """Read the lists of an AI credits file.

    A named file must be present and readable; the default file beside this tool may be absent,
    leaving empty lists so only the mention rule applies.
    """
    path = Path(filename)
    if required is None:
        required = path != CREDITS_FILE
    credits: dict[str, list[str]] = {"product": [], "vendor": [], "qualifier": [], "address": []}
    if not required and not path.exists():
        return credits
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
    except OSError as exc:
        raise ValueError(f"cannot read the AI credits file {filename}: {exc}") from exc

    for line in _LINE_SPLIT_RE.split(text):
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        parts = entry.split()
        if len(parts) != 2 or parts[0] not in credits:
            raise ValueError(f"{filename}: not an entry: {entry}")
        kind, value = parts
        credits[kind].append(value.lower())
    return credits


def _any_escaped(values: Iterable[str]) -> str:
    return "|".join(re.escape(value) for value in values)


def _product_name_pattern(credits: dict[str, list[str]]) -> re.Pattern[str]:
    """Compile the whole-name matcher for a credited AI product (trailer or footer)."""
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


def _trailer_credit(value: str, credits: dict[str, list[str]], is_product: Callable[[str], bool]) -> bool:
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
        (who and is_product(who))
        or (address in credits["address"])
        or (bot and is_product(bot.group(1)))
    )


def _footer_name(rest: str) -> str:
    link = _FOOTER_LINK_RE.match(rest)
    target = link.group(1) if link else rest
    words = _FOOTER_SPLIT_RE.split(target, maxsplit=1)[0]
    return _FOOTER_STRIP_RE.sub("", words)


def _skip_non_letter_lines(segment: str) -> int:
    """Equivalent to JS `/^(?:[^\\p{L}\\n]*\\n)*/u` length."""
    pos = 0
    while True:
        nl = segment.find("\n", pos)
        if nl == -1:
            return pos
        if any(unicodedata.category(ch).startswith("L") for ch in segment[pos:nl]):
            return pos
        pos = nl + 1


def _match_credit_footer(segment: str) -> tuple[int, str, str] | None:
    """Equivalent to JS `/^[^\\p{L}\\p{N}\\n]*((?:generated|...)[ \\t]+(?:with|by|using)[ \\t]+)(.*)/iu`."""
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


def _footer_starts(text: str, end: int | None = None) -> list[int]:
    if end is None:
        end = len(text.rstrip())
    prefix = text[:end]
    starts = [0] + [gap.end() for gap in _PARAGRAPH_GAP_RE.finditer(prefix)]
    last = starts[-1]
    last_lines = _LINE_SPLIT_RE.split(text[last:end])
    trailers = all(_TRAILER_LINE_RE.match(line) is not None for line in last_lines)
    start = starts[-2] if (trailers and len(starts) > 1) else last
    lettered = _skip_non_letter_lines(text[start:end])
    return [start + lettered]


def find_attribution(text: str, credits: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    """Find disallowed AI attribution trailers and last-paragraph footers."""
    if credits is None:
        credits = read_credits()
    if not credits["product"]:
        return []

    pattern = _product_name_pattern(credits)
    is_product = lambda name: pattern.match(name.strip()) is not None
    findings: list[dict[str, Any]] = []

    for match in _CREDIT_TRAILER_RE.finditer(text):
        if not _trailer_credit(match.group(2), credits, is_product):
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
        if not is_product(_footer_name(rest)):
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

    findings.sort(key=lambda item: item["offset"])
    return findings


def redact_disallowed_mentions(text: str, allowed: Iterable[str] = ()) -> str:
    """Replace disallowed account tokens so CI diagnostics keep locations without echoing mentions."""
    output = text
    for finding in reversed(find_disallowed_mentions(text, allowed)):
        offset = finding["offset"]
        token = finding["token"]
        output = f"{output[:offset]}[redacted mention]{output[offset + len(token):]}"
    return output


def _usage() -> str:
    return (
        "Usage: python3 tools/check_github_mentions.py [options] [file ...]\n"
        "\n"
        "Reject undeclared GitHub mention-shaped tokens in outbound text. With no files,\n"
        "read standard input.\n"
        "\n"
        "Options:\n"
        "  --allow NAME       Allow one account or org/team (repeatable)\n"
        "  --allow-file FILE  Read allowed names, one per line (# comments permitted)\n"
        "  --ai-credits-file FILE\n"
        "                     Read the AI credits list (default: .github/ai-credits\n"
        "                     beside this tool, if there)\n"
        "  --surface NAME     Label findings with the destination surface\n"
        "  --commit REV       Check that commit's message (repeatable); attribution only if\n"
        "                     neither origin/dev nor origin/main holds it\n"
        "  --json             Emit findings as JSON Lines\n"
        "  --redact           Remove rejected account tokens from diagnostic output\n"
        "  --help             Show this help\n"
    )


def _read_allow_file(filename: str) -> list[str]:
    with open(filename, "r", encoding="utf-8", newline="") as fh:
        text = fh.read()
    return [
        entry
        for line in _LINE_SPLIT_RE.split(text)
        if (entry := line.strip()) and not entry.startswith("#")
    ]


def _parse_arguments(argv: list[str]) -> dict[str, Any]:
    options: dict[str, Any] = {
        "allowed": [],
        "files": [],
        "commits": [],
        "surface": "github-metadata",
        "json": False,
        "redact": False,
        "help": False,
        "credits_file": None,
    }

    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--help":
            options["help"] = True
        elif argument == "--json":
            options["json"] = True
        elif argument == "--redact":
            options["redact"] = True
        elif argument in _VALUE_OPTIONS:
            if index + 1 >= len(argv) or not argv[index + 1]:
                raise ValueError(f"{argument} requires a value")
            value = argv[index + 1]
            index += 1
            if argument == "--allow":
                options["allowed"].append(value)
            elif argument == "--allow-file":
                options["allowed"].extend(_read_allow_file(value))
            elif argument == "--surface":
                options["surface"] = value
            elif argument == "--commit":
                options["commits"].append(value)
            elif argument == "--ai-credits-file":
                options["credits_file"] = value
        elif argument.startswith("-") and argument != "-":
            raise ValueError(f"unknown option: {argument}")
        else:
            options["files"].append(argument)
        index += 1

    return options


def _report(diagnostic: str, options: dict[str, Any]) -> None:
    output = redact_disallowed_mentions(diagnostic, options["allowed"]) if options["redact"] else diagnostic
    stream = sys.stdout if options["json"] else sys.stderr
    stream.write(output)


def _check_input(label: str, text: str, options: dict[str, Any], *, attribution: bool = True) -> int:
    findings = find_disallowed_mentions(text, options["allowed"])
    for finding in findings:
        if options["json"]:
            payload = {"surface": options["surface"], "source": label, **finding}
            line = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        else:
            line = (
                f"{label}:{finding['line']}:{finding['column']}: "
                f"disallowed GitHub mention {finding['token']} on {options['surface']}\n"
            )
        _report(line, options)

    credits = find_attribution(text, options["credits"]) if attribution else []
    for credit in credits:
        if options["json"]:
            payload = {"surface": options["surface"], "source": label, "rule": "attribution", **credit}
            line = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        else:
            line = (
                f"{label}:{credit['line']}:{credit['column']}: "
                f"disallowed AI attribution ({credit['kind']}) on {options['surface']}\n"
            )
        _report(line, options)

    return len(findings) + len(credits)


def _git(args: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], capture_output=True, check=False)


def _merged(rev: str) -> bool:
    """Return True if origin/dev or origin/main already holds rev; fail closed (False) otherwise."""
    return any(_git(["merge-base", "--is-ancestor", rev, ref]).returncode == 0 for ref in ("origin/dev", "origin/main"))


def _check_commit(rev: str, options: dict[str, Any]) -> int:
    log = _git(["log", "-1", "--format=%B", "--end-of-options", rev])
    if log.returncode != 0:
        raise ValueError(f"cannot read the message of commit {rev}")
    return _check_input(
        f"commit {rev}",
        log.stdout.decode("utf-8", errors="replace"),
        options,
        attribution=not _merged(rev),
    )


def _read_stdin() -> str:
    buf = getattr(sys.stdin, "buffer", None)
    if buf is not None:
        return buf.read().decode("utf-8")
    return sys.stdin.read()


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    try:
        options = _parse_arguments(argv)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"{exc}\n{_usage()}")
        return 2

    if options["help"]:
        sys.stdout.write(_usage())
        return 0

    try:
        if options["credits_file"] is not None:
            options["credits"] = read_credits(options["credits_file"], required=True)
        else:
            options["credits"] = read_credits()
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    count = 0
    if (not options["files"] and not options["commits"]) or "-" in options["files"]:
        count += _check_input("<stdin>", _read_stdin(), options)

    for filename in options["files"]:
        if filename == "-":
            continue
        try:
            with open(filename, "r", encoding="utf-8", newline="") as fh:
                text = fh.read()
        except OSError as exc:
            sys.stderr.write(f"cannot read {filename}: {exc}\n")
            return 2
        count += _check_input(filename, text, options)

    try:
        for rev in options["commits"]:
            count += _check_commit(rev, options)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    return 0 if count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
