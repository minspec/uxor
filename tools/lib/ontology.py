"""Shared loader, validator, banned-term scanner, and documentation renderer for config/project/ontology.json."""

from collections.abc import Iterable
import os
from pathlib import Path
import posixpath
import re
import stat
import subprocess
from typing import Any

from tools.lib.config import ONTOLOGY_CONFIG_REL
from tools.lib.kit import REPO_ROOT, load_strict_json, read_utf8

VALID_KINDS: frozenset[str] = frozenset({"deliverable", "internal", "external", "concept"})
BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico", ".woff", ".woff2", ".ttf", ".otf", ".pdf", ".zip"}
)
SKIPPED_FILES: frozenset[str] = frozenset({"package-lock.json"})

_ID_RE = re.compile(r"^[a-z0-9-]+\Z")
_HTTPS_RE = re.compile(r"^https://")
_FLAG_MAP: dict[str, int] = {
    "i": re.IGNORECASE,
    "m": re.MULTILINE,
    "s": re.DOTALL,
    "g": 0,
    "u": 0,
}


def load_ontology(root: str | os.PathLike[str] = REPO_ROOT) -> dict[str, Any]:
    """Load and parse ``config/project/ontology.json`` strictly."""
    raw = load_strict_json(Path(root) / ONTOLOGY_CONFIG_REL)
    if not isinstance(raw, dict):
        raise ValueError(f"{ONTOLOGY_CONFIG_REL} must contain a JSON object.")
    return raw


def matches_path_pattern(file_path: str, pattern: str) -> bool:
    """Match a repository-relative POSIX path against an exact path, directory prefix, or ``/**`` glob."""
    if pattern.endswith("/**"):
        return file_path.startswith(pattern[:-2])
    if pattern.endswith("/"):
        return file_path.startswith(pattern)
    return file_path == pattern


def _parse_regex_flags(flags: str | None) -> int:
    if not flags:
        return 0
    combined = 0
    for ch in flags:
        if ch not in _FLAG_MAP:
            raise re.error(f"unsupported regex flag {ch!r}")
        combined |= _FLAG_MAP[ch]
    return combined


def _compile_rule_regex(pattern: str, flags: str | None, label: str, problems: list[str]) -> re.Pattern[str] | None:
    try:
        return re.compile(pattern, _parse_regex_flags(flags))
    except re.error as exc:
        problems.append(f"{label}: invalid regex /{pattern}/{flags or ''}: {exc}")
        return None


def validate_ontology(ontology: dict[str, Any], root: str | os.PathLike[str] = REPO_ROOT) -> list[str]:
    """Validate schema, referential integrity, local paths, and canonical/banned disjointness."""
    root_path = Path(root)
    problems: list[str] = []

    version = ontology.get("version")
    if isinstance(version, bool) or version != 1:
        problems.append(f"{ONTOLOGY_CONFIG_REL}: version must be 1")

    for field in ("authority", "stabilityRule", "amendmentRule"):
        val = ontology.get(field)
        if not isinstance(val, str) or not val.strip():
            problems.append(f'{ONTOLOGY_CONFIG_REL}: missing non-empty "{field}"')

    for field in ("boundaries", "terms", "banned", "exemptPaths"):
        if not isinstance(ontology.get(field), list):
            problems.append(f'{ONTOLOGY_CONFIG_REL}: "{field}" must be an array')

    if problems:
        return problems

    boundary_ids: set[str] = set()
    for entry in ontology["boundaries"]:
        if not isinstance(entry, dict):
            problems.append("boundaries: every entry must be an object")
            continue
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or _ID_RE.match(entry_id) is None:
            problems.append(f'boundaries: invalid id "{entry_id}"')
        elif entry_id in boundary_ids:
            problems.append(f'boundaries: duplicate id "{entry_id}"')
        else:
            boundary_ids.add(entry_id)
        for field in ("title", "rule"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                problems.append(f'boundaries.{entry_id}: missing non-empty "{field}"')
        if not isinstance(entry.get("public"), bool):
            problems.append(f'boundaries.{entry_id}: "public" must be a boolean')

    terms_by_id: dict[str, dict[str, Any]] = {}
    for entry in ontology["terms"]:
        if not isinstance(entry, dict):
            problems.append("terms: every entry must be an object")
            continue
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or _ID_RE.match(entry_id) is None:
            problems.append(f'terms: invalid id "{entry_id}"')
            continue
        if entry_id in terms_by_id:
            problems.append(f'terms: duplicate id "{entry_id}"')
            continue
        terms_by_id[entry_id] = entry

        term_val = entry.get("term")
        if not isinstance(term_val, str) or not term_val.strip():
            problems.append(f'terms.{entry_id}: missing non-empty "term"')

        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in VALID_KINDS:
            expected_kinds = ", ".join(sorted(VALID_KINDS))
            problems.append(f'terms.{entry_id}: invalid kind "{kind}" (expected one of {expected_kinds})')

        for flag in ("public", "inKitArchive"):
            if not isinstance(entry.get(flag), bool):
                problems.append(f'terms.{entry_id}: "{flag}" must be a boolean')

        definition = entry.get("definition")
        if not isinstance(definition, str) or not definition.strip():
            problems.append(f'terms.{entry_id}: missing non-empty "definition"')

        location = entry.get("location")
        if not isinstance(location, str) or not location.strip():
            problems.append(f'terms.{entry_id}: missing non-empty "location"')
        elif _HTTPS_RE.match(location) is None and not (root_path / location).exists():
            problems.append(f'terms.{entry_id}: local location "{location}" does not exist')

        aliases = entry.get("aliases")
        if not isinstance(aliases, list) or any(not isinstance(a, str) or not a.strip() for a in aliases):
            problems.append(f'terms.{entry_id}: "aliases" must be an array of non-empty strings')

        if not isinstance(entry.get("relations"), list):
            problems.append(f'terms.{entry_id}: "relations" must be an array')

        not_list = entry.get("not")
        if not isinstance(not_list, list) or len(not_list) == 0:
            problems.append(f'terms.{entry_id}: "not" (anti-definitions) must be a non-empty array')

    # Referential integrity across term relations and anti-definitions
    for term_id, entry in terms_by_id.items():
        relations = entry.get("relations")
        if isinstance(relations, list):
            for rel in relations:
                if (
                    not isinstance(rel, dict)
                    or not isinstance(rel.get("type"), str)
                    or not rel["type"].strip()
                    or not isinstance(rel.get("target"), str)
                ):
                    problems.append(f'terms.{term_id}: each relation must have non-empty "type" and "target"')
                    continue
                if rel["target"] == term_id:
                    problems.append(f'terms.{term_id}: relation "{rel["type"]}" must not self-reference "{term_id}"')
                elif rel["target"] not in terms_by_id:
                    problems.append(
                        f'terms.{term_id}: relation "{rel["type"]}" points to unknown term "{rel["target"]}"'
                    )

        not_list = entry.get("not")
        if isinstance(not_list, list):
            for anti in not_list:
                if (
                    not isinstance(anti, dict)
                    or not isinstance(anti.get("prior"), str)
                    or not anti["prior"].strip()
                    or not isinstance(anti.get("use"), str)
                    or not anti["use"].strip()
                ):
                    problems.append(f'terms.{term_id}: each anti-definition must have non-empty "prior" and "use"')
                elif anti["use"] not in terms_by_id:
                    problems.append(
                        f'terms.{term_id}: anti-definition redirect "{anti["use"]}" is not a canonical term id'
                    )

    # Validate banned rules and verify no canonical term/alias triggers a banned rule
    banned_ids: set[str] = set()
    compiled_banned: list[tuple[dict[str, Any], re.Pattern[str]]] = []
    for rule in ontology["banned"]:
        if not isinstance(rule, dict):
            problems.append("banned: every entry must be an object")
            continue
        rule_id = rule.get("id")
        if not isinstance(rule_id, str) or _ID_RE.match(rule_id) is None:
            problems.append(f'banned: invalid id "{rule_id}"')
        elif rule_id in banned_ids:
            problems.append(f'banned: duplicate id "{rule_id}"')
        else:
            banned_ids.add(rule_id)

        for field in ("term", "pattern", "use", "reason"):
            val = rule.get(field)
            if not isinstance(val, str) or not val.strip():
                problems.append(f'banned.{rule_id}: missing non-empty "{field}"')

        allow_paths = rule.get("allowPaths")
        if not isinstance(allow_paths, list) or any(not isinstance(p, str) or not p.strip() for p in allow_paths):
            problems.append(f'banned.{rule_id}: "allowPaths" must be an array of non-empty strings')

        allow_patterns = rule.get("allowPatterns")
        if not isinstance(allow_patterns, list) or any(not isinstance(p, str) or not p.strip() for p in allow_patterns):
            problems.append(f'banned.{rule_id}: "allowPatterns" must be an array of non-empty strings')

        compiled = (
            _compile_rule_regex(rule["pattern"], rule.get("flags"), f"banned.{rule_id}", problems)
            if isinstance(rule.get("pattern"), str)
            else None
        )
        if compiled is not None:
            compiled_banned.append((rule, compiled))

        if isinstance(allow_patterns, list):
            for ap in allow_patterns:
                if isinstance(ap, str):
                    _compile_rule_regex(ap, "i", f"banned.{rule_id}.allowPatterns", problems)

    for term_id, entry in terms_by_id.items():
        names: list[str] = []
        if isinstance(entry.get("term"), str):
            names.append(entry["term"])
        if isinstance(entry.get("aliases"), list):
            names.extend(a for a in entry["aliases"] if isinstance(a, str))
        for name in names:
            for rule, regex in compiled_banned:
                if regex.search(name) is not None:
                    problems.append(
                        f'terms.{term_id}: canonical name or alias "{name}" collides with banned rule "{rule["id"]}"'
                    )

    return problems


def _list_tracked_files(root: str | os.PathLike[str]) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return [entry for entry in result.stdout.decode("utf-8").split("\0") if entry]


def scan_repository(
    ontology: dict[str, Any],
    root: str | os.PathLike[str] = REPO_ROOT,
    files: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan tracked repository text files against ``ontology['banned']``, honoring exemptions."""
    root_path = Path(root)
    terms_by_id = {t["id"]: t for t in ontology["terms"]}
    exempt: list[str] = ontology.get("exemptPaths") or []

    compiled: list[dict[str, Any]] = []
    for rule in ontology["banned"]:
        replacement_term = terms_by_id.get(rule["use"])
        replacement = (
            f"{replacement_term['term']} (`{replacement_term['id']}`)" if replacement_term else rule["use"]
        )
        compiled.append(
            {
                "rule": rule,
                "regex": re.compile(rule["pattern"], _parse_regex_flags(rule.get("flags"))),
                "allow_regexes": [re.compile(p, re.IGNORECASE) for p in (rule.get("allowPatterns") or [])],
                "replacement": replacement,
            }
        )

    raw_files = list(files) if files is not None else _list_tracked_files(root_path)
    candidates: list[str] = []
    for rel in raw_files:
        if any(matches_path_pattern(rel, pattern) for pattern in exempt):
            continue
        ext = os.path.splitext(rel)[1].lower()
        if rel in SKIPPED_FILES or rel.endswith("composer.lock") or ext in BINARY_EXTENSIONS:
            continue
        full = root_path / rel
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        candidates.append(rel)

    findings: list[dict[str, Any]] = []
    for rel in candidates:
        lines = read_utf8(root_path / rel).split("\n")
        for item in compiled:
            rule = item["rule"]
            if any(matches_path_pattern(rel, pattern) for pattern in (rule.get("allowPaths") or [])):
                continue
            regex: re.Pattern[str] = item["regex"]
            allow_regexes: list[re.Pattern[str]] = item["allow_regexes"]
            for idx, line in enumerate(lines):
                match = regex.search(line)
                if match is None:
                    continue
                if any(allow.search(line) is not None for allow in allow_regexes):
                    continue
                findings.append(
                    {
                        "file": rel,
                        "line": idx + 1,
                        "ruleId": rule["id"],
                        "term": rule["term"],
                        "match": match.group(0).strip(),
                        "replacement": item["replacement"],
                        "reason": rule["reason"],
                    }
                )
    return findings


def _format_location_link(location: str) -> str:
    if _HTTPS_RE.match(location) is not None:
        return f"[{location}]({location})"
    rel = posixpath.relpath(location, "docs")
    return f"[`{location}`]({rel})"


def render_ontology_doc(ontology: dict[str, Any]) -> str:
    """Render ``docs/ONTOLOGY.md`` deterministically from ``config/project/ontology.json``."""
    terms_by_id = {t["id"]: t for t in ontology["terms"]}

    def _term_link(term_id: str) -> str:
        target = terms_by_id.get(term_id)
        return f"[{target['term']}](#{term_id})" if target else f"`{term_id}`"

    lines = [
        f"<!-- Generated from {ONTOLOGY_CONFIG_REL} by `python3 -I -S -B tools/ontology.py --write`. Do not edit by hand. -->",
        "# Project ontology",
        "",
        "Canonical vocabulary, standing boundaries, entity relationships, and retired terms for this repository.",
        "",
        f"- **Sole source:** [`{ONTOLOGY_CONFIG_REL}`](../{ONTOLOGY_CONFIG_REL})",
        f"- **Authority:** {ontology['authority']}",
        f"- **Stability:** {ontology['stabilityRule']}",
        f"- **Amendment:** {ontology['amendmentRule']}",
        "- **Companion trust handoff:** See [Optional companion packages](../INSTALL.md#optional-companion-packages) and [SECURITY.md](../SECURITY.md#companion-packages) for companion provenance and private security disclosure.",
        "- **Specimen rule:** Banned wording in *Retired and banned terms* appears only so contributors and automated checks recognize and reject it. Never reuse a banned term outside its listed exceptions.",
        "",
        "## Standing boundaries",
        "",
    ]

    for boundary in ontology["boundaries"]:
        lines.append(f"- **{boundary['title']}:** {boundary['rule']}")

    lines.extend(
        [
            "",
            "## Canonical terms and relationships",
            "",
            "| Term | ID | Kind | In kit archive | Location |",
            "| --- | --- | --- | --- | --- |",
        ]
    )

    for entry in ontology["terms"]:
        in_archive = "yes" if entry["inKitArchive"] else "no"
        lines.append(
            f"| [{entry['term']}](#{entry['id']}) | `{entry['id']}` | {entry['kind']} | {in_archive} | {_format_location_link(entry['location'])} |"
        )

    for entry in ontology["terms"]:
        relations = (
            "; ".join(f"{rel['type'].replace('_', ' ')} {_term_link(rel['target'])}" for rel in entry["relations"])
            if entry["relations"]
            else "none"
        )
        aliases = ", ".join(f"`{a}`" for a in entry["aliases"]) if entry["aliases"] else "none"
        anti = "; ".join(f"not {item['prior']} — use {_term_link(item['use'])}" for item in entry["not"])
        archive_label = "ships in kit archive" if entry["inKitArchive"] else "excluded from kit archive"

        lines.extend(
            [
                "",
                f"### {entry['id']}",
                "",
                f"**{entry['term']}** — {entry['definition']}",
                "",
                f"- **Location:** {_format_location_link(entry['location'])} ({entry['kind']}; {archive_label})",
                f"- **Aliases:** {aliases}",
                f"- **Relations:** {relations}",
                f"- **Not:** {anti}.",
            ]
        )

    lines.extend(
        [
            "",
            "## Retired and banned terms",
            "",
            "Checked deterministically across tracked repository files by `python3 -I -S -B tools/ontology.py --check`.",
            "",
            "| Banned term | Use instead | Why banned | Explicit exceptions |",
            "| --- | --- | --- | --- |",
        ]
    )

    for rule in ontology["banned"]:
        replacement = _term_link(rule["use"]) if rule["use"] in terms_by_id else rule["use"]
        exceptions = (
            ", ".join(f"`{p}`" for p in rule["allowPaths"])
            if rule["allowPaths"]
            else "none (beyond global exemptions)"
        )
        lines.append(f"| {rule['term']} | {replacement} | {rule['reason']} | {exceptions} |")

    exempt_formatted = ", ".join(f"`{p}`" for p in ontology["exemptPaths"])
    lines.extend(
        [
            "",
            f"Global checker exemptions (documents that record history, attribution, or banned specimens): {exempt_formatted}.",
            "",
        ]
    )
    return "\n".join(lines)


def render_llms_ontology_lines(ontology: dict[str, Any] | None, ontology_doc_url: str) -> list[str]:
    """Render the compact public boundary and terminology lines for ``llms.txt``."""
    if not ontology:
        return []
    public_boundaries = [b for b in (ontology.get("boundaries") or []) if b.get("public")]
    public_terms = [t for t in (ontology.get("terms") or []) if t.get("public")]
    if not public_boundaries and not public_terms:
        return []
    lines = [
        "## Terminology and boundaries",
        "",
        f"Canonical project boundaries and terms (full ontology in [docs/ONTOLOGY.md]({ontology_doc_url})):",
        "",
    ]
    for boundary in public_boundaries:
        lines.append(f"- **{boundary['title']}:** {boundary['rule']}")
    if public_terms:
        lines.append("")
        for entry in public_terms:
            scope = "ships in kit archive" if entry.get("inKitArchive") else "outside kit archive"
            lines.append(f"- **{entry['term']}** (`{entry['id']}`, {scope}): {entry['definition']}")
    lines.append("")
    return lines
