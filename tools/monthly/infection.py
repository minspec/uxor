#!/usr/bin/env python3
"""The monthly job's mutation testing report (docs/TESTING.md, *Monthly job*).

Reads Infection's JSON log (the scope of tools/monthly/php-scope.php, the recipes' src/) and
reports the MSI, the counts and every surviving mutant (escaped: the tests passed with the code
changed; not covered: no test runs that line), each with its place and diff. Report-only: a low
score does not fail it.

Usage: python3 tools/monthly/infection.py --out <dir> <infection.json>
Writes <dir>/infection-summary.json, <dir>/survivors.md (every survivor) and <dir>/infection.md
(the summary, at most 50 survivors, also appended to $GITHUB_STEP_SUMMARY). Exit status: 0 a
report, 2 no log (Infection did not run to the end), 3 an invalid log or no mutant generated
(nothing was tested). 64 bad usage.
"""

from collections import Counter
import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.strict_json import (  # noqa: E402
    dumps_strict,
    is_finite_number,
    is_non_negative_int,
    load_strict,
)

SUMMARY_LIMIT = 50
_REQUIRED_INT_STATS = (
    "totalMutantsCount",
    "killedCount",
    "escapedCount",
    "notCoveredCount",
    "timeOutCount",
    "errorCount",
)
_OPTIONAL_INT_STATS = (
    "killedByStaticAnalysisCount",
    "syntaxErrorCount",
    "skippedCount",
    "ignoredCount",
)
_REQUIRED_RATE_STATS = ("msi", "coveredCodeMsi", "mutationCodeCoverage")


def _validate_mutant_list(log: dict, key: str) -> list[dict]:
    raw = log.get(key)
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"Infection log field '{key}' must be a JSON array")
    validated: list[dict] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"Infection log {key}[{index}] must be a JSON object")
        mutator = entry.get("mutator")
        if not isinstance(mutator, dict):
            raise ValueError(f"Infection log {key}[{index}].mutator must be a JSON object")
        file_path = mutator.get("originalFilePath")
        start_line = mutator.get("originalStartLine")
        mutator_name = mutator.get("mutatorName")
        if not isinstance(file_path, str) or not file_path.strip():
            raise ValueError(f"Infection log {key}[{index}].mutator.originalFilePath must be a non-empty string")
        if not is_non_negative_int(start_line):
            raise ValueError(f"Infection log {key}[{index}].mutator.originalStartLine must be a non-negative integer")
        if not isinstance(mutator_name, str) or not mutator_name.strip():
            raise ValueError(f"Infection log {key}[{index}].mutator.mutatorName must be a non-empty string")
        diff = entry.get("diff")
        if diff is not None and not isinstance(diff, str):
            raise ValueError(f"Infection log {key}[{index}].diff must be a string or null")
        validated.append(entry)
    return validated


def validate_log(log: object) -> tuple[dict, list[dict], list[dict]]:
    """Validate Infection JSON log structure, finite stats, and survivor list counts."""
    if not isinstance(log, dict):
        raise ValueError("Infection log must be a JSON object")
    stats = log.get("stats")
    if not isinstance(stats, dict):
        raise ValueError("Infection log is missing a 'stats' object")
    for field in _REQUIRED_INT_STATS:
        if not is_non_negative_int(stats.get(field)):
            raise ValueError(f"Infection log stats.{field} must be a non-negative integer")
    for field in _OPTIONAL_INT_STATS:
        value = stats.get(field)
        if value is not None and not is_non_negative_int(value):
            raise ValueError(f"Infection log stats.{field} must be a non-negative integer")
    for field in _REQUIRED_RATE_STATS:
        if not is_finite_number(stats.get(field)):
            raise ValueError(f"Infection log stats.{field} must be a finite number")
    escaped = _validate_mutant_list(log, "escaped")
    uncovered = _validate_mutant_list(log, "uncovered")
    if len(escaped) != stats["escapedCount"]:
        raise ValueError(
            f"Infection log escaped list length ({len(escaped)}) does not match stats.escapedCount ({stats['escapedCount']})"
        )
    if len(uncovered) != stats["notCoveredCount"]:
        raise ValueError(
            f"Infection log uncovered list length ({len(uncovered)}) does not match stats.notCoveredCount ({stats['notCoveredCount']})"
        )
    return stats, escaped, uncovered


def summarize(log: dict, root: str | Path) -> dict:
    """Summarize Infection's log into { stats, survivors, byFile }."""
    s, escaped_list, uncovered_list = validate_log(log)
    root_str = str(root)
    prefix = root_str if root_str.endswith("/") else f"{root_str}/"

    def relative(path: str) -> str:
        if path.startswith(prefix):
            return path[len(prefix) :]
        return path

    def make_survivor(status: str, mutant: dict) -> dict:
        mutator = mutant["mutator"]
        diff = mutant.get("diff")
        return {
            "status": status,
            "file": relative(mutator["originalFilePath"]),
            "line": mutator["originalStartLine"],
            "mutator": mutator["mutatorName"],
            "diff": ("" if diff is None else diff).strip(),
        }

    survivors = [
        *(make_survivor("escaped", m) for m in escaped_list),
        *(make_survivor("not covered", m) for m in uncovered_list),
    ]
    survivors.sort(key=lambda m: (m["file"], m["line"], m["mutator"]))
    counts = Counter(m["file"] for m in survivors)

    return {
        "stats": {
            "total": s["totalMutantsCount"],
            "killed": s["killedCount"] + (s.get("killedByStaticAnalysisCount") or 0),
            "escaped": s["escapedCount"],
            "notCovered": s["notCoveredCount"],
            "timedOut": s["timeOutCount"],
            "errors": s["errorCount"] + (s.get("syntaxErrorCount") or 0),
            "skipped": (s.get("skippedCount") or 0) + (s.get("ignoredCount") or 0),
            "msi": s["msi"],
            "coveredMsi": s["coveredCodeMsi"],
            "mutationCodeCoverage": s["mutationCodeCoverage"],
        },
        "survivors": survivors,
        "byFile": {file: counts[file] for file in sorted(counts)},
    }


def _block(mutant: dict) -> str:
    return "\n".join(
        [
            f"#### `{mutant['file']}:{mutant['line']}` {mutant['mutator']} ({mutant['status']})",
            "",
            "```diff",
            mutant["diff"],
            "```",
            "",
        ]
    )


def markdown(result: dict, limit: int | float | None = SUMMARY_LIMIT) -> str:
    """Format the Infection summary as Markdown."""
    stats = result["stats"]
    survivors = result["survivors"]
    out = [
        "## Mutation testing of the recipes' src/ (Infection)",
        "",
        f"MSI **{stats['msi']}%**, covered code MSI **{stats['coveredMsi']}%**, mutation code coverage {stats['mutationCodeCoverage']}%. "
        f"{stats['total']} mutants: {stats['killed']} killed, **{stats['escaped']} escaped**, {stats['notCovered']} not covered, "
        f"{stats['timedOut']} timed out, {stats['errors']} errors, {stats['skipped']} skipped. Report-only: no threshold.",
        "",
    ]
    if len(survivors) == 0:
        out.append("No surviving mutant.")
    else:
        out.extend(
            [
                "| File | Survivors |",
                "|---|---:|",
                *(f"| `{file}` | {count} |" for file, count in result["byFile"].items()),
                "",
            ]
        )
        truncated = limit is not None and len(survivors) > limit
        suffix = f" (the first {limit} of {len(survivors)}; all in survivors.md)" if truncated else ""
        out.extend([f"### Surviving mutants{suffix}", ""])
        shown = survivors if limit is None or not truncated else survivors[: int(limit)]
        out.extend(_block(mutant) for mutant in shown)

    return "\n".join(out) + "\n"


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def _fail(code: int, message: str) -> int:
    print(f"infection: {message}", file=sys.stderr)
    _append_summary(f"## Mutation testing\n\n**No result:** {message}\n")
    return code


def main(argv: list[str]) -> int:
    out_index = argv.index("--out") if "--out" in argv else -1
    out_dir = argv[out_index + 1] if out_index != -1 and out_index + 1 < len(argv) else None
    rest = [arg for index, arg in enumerate(argv) if index not in (out_index, out_index + 1)]
    log_file = rest[0] if rest else None
    if out_index == -1 or not out_dir or not log_file:
        print("Usage: python3 tools/monthly/infection.py --out <dir> <infection.json>", file=sys.stderr)
        return 64
    if not os.path.exists(log_file):
        return _fail(2, f"no Infection log at {log_file}: Infection did not run to the end (see its step's log).")
    try:
        log = load_strict(log_file)
    except (OSError, ValueError) as error:
        return _fail(3, f"{log_file} is not valid JSON ({error}).")
    if (
        not isinstance(log, dict)
        or not isinstance(log.get("stats"), dict)
        or not is_non_negative_int(log["stats"].get("totalMutantsCount"))
        or log["stats"]["totalMutantsCount"] <= 0
    ):
        return _fail(3, f"{log_file} holds no mutant: nothing was mutation-tested.")

    root = str(Path(__file__).resolve().parents[2])
    try:
        result = summarize(log, root)
        summary_json = dumps_strict(result) + "\n"
    except ValueError as error:
        return _fail(3, f"{log_file} is malformed ({error}).")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "infection-summary.json"), "w", encoding="utf-8") as fh:
        fh.write(summary_json)
    with open(os.path.join(out_dir, "survivors.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown(result, None))
    text = markdown(result)
    with open(os.path.join(out_dir, "infection.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print("\n".join(text.split("\n")[: 4 + len(result["byFile"]) + 4]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
