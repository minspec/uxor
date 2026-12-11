#!/usr/bin/env python3
"""The monthly job's PHP coverage report (docs/TESTING.md, *Monthly job*).

Reads the Clover XML that PHPUnit writes with the scope of tools/monthly/php-scope.php
(the recipes' src/) and reports, per recipe class, the lines (Clover's statements) and the
methods run by the test host's PHPUnit tests, and the methods no test runs. pcov measures
lines, not branches.

Usage: python3 tools/monthly/php_coverage.py --out <dir> <clover.xml>
Writes <dir>/php-coverage.json and <dir>/php-coverage.md (also appended to $GITHUB_STEP_SUMMARY).
Exit status: 0 a report, 2 no report (PHPUnit wrote none: no coverage driver, or the tests did
not run), 3 a report without a measured line (the driver collected nothing, or the scope is
empty): never a 0% that reads as a result. 64 bad usage.
"""

import math
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.strict_json import dumps_strict  # noqa: E402


def _pct(covered: int, total: int) -> int | float | None:
    if total == 0:
        return None
    scaled = math.floor((covered / total) * 1000 + 0.5)
    if scaled % 10 == 0:
        return scaled // 10
    return scaled / 10


def _show(value: int | float | None) -> str:
    return "—" if value is None else f"{value}%"


def parse_clover(xml: str, root: str | Path) -> dict:
    """Parse Clover XML into { driver, files, totals }."""
    root_str = str(root)
    prefix = root_str if root_str.endswith("/") else f"{root_str}/"
    tree = ET.fromstring(xml)
    files: dict[str, dict] = {}

    for file_elem in tree.iter("file"):
        name = file_elem.attrib.get("name", "")
        rel_path = name[len(prefix) :] if name.startswith(prefix) else name
        classes = [cls.attrib["name"] for cls in file_elem.iter("class") if "name" in cls.attrib]
        metrics = [m.attrib for m in file_elem.iter("metrics")]
        file_metrics = next((m for m in metrics if "loc" in m), metrics[-1] if metrics else {})
        methods = [line.attrib for line in file_elem.iter("line") if line.attrib.get("type") == "method"]
        covered = int(file_metrics.get("coveredstatements", 0))
        total = int(file_metrics.get("statements", 0))
        files[rel_path] = {
            "classes": classes,
            "lines": {"covered": covered, "total": total, "pct": _pct(covered, total)},
            "methods": {
                "run": sum(1 for m in methods if int(m.get("count", 0)) > 0),
                "total": len(methods),
            },
            "neverRun": [m.get("name", "") for m in methods if int(m.get("count", 0)) == 0],
        }

    values = list(files.values())
    lines_covered = sum(v["lines"]["covered"] for v in values)
    lines_total = sum(v["lines"]["total"] for v in values)
    methods_run = sum(v["methods"]["run"] for v in values)
    methods_total = sum(v["methods"]["total"] for v in values)
    totals = {
        "files": len(values),
        "lines": {
            "covered": lines_covered,
            "total": lines_total,
            "pct": _pct(lines_covered, lines_total),
        },
        "methods": {
            "run": methods_run,
            "total": methods_total,
            "pct": _pct(methods_run, methods_total),
        },
    }

    return {"driver": None, "files": files, "totals": totals}


def markdown(result: dict) -> str:
    """Format the PHP coverage report as Markdown."""
    totals = result["totals"]
    driver_note = f", measured with {result['driver']}" if result.get("driver") else ""
    out = [
        "## PHP coverage of the recipes' src/ (PHPUnit, test-host/tests)",
        "",
        f"{totals['files']} files{driver_note}. Lines: **{_show(totals['lines']['pct'])}** ({totals['lines']['covered']}/{totals['lines']['total']}). "
        f"Methods run: **{totals['methods']['run']}/{totals['methods']['total']}**. Branches are not measured (pcov measures lines).",
        "",
        "| File | Class | Lines | Methods | Methods no test runs |",
        "|---|---|---:|---:|---|",
    ]
    for path in sorted(result["files"]):
        value = result["files"][path]
        classes = ", ".join(f"`{name.split(chr(92))[-1]}`" for name in value["classes"]) or "—"
        never = ", ".join(f"`{name}`" for name in value["neverRun"]) if value["neverRun"] else "—"
        out.append(
            f"| `{path}` | {classes} | {_show(value['lines']['pct'])} ({value['lines']['covered']}/{value['lines']['total']}) | "
            f"{value['methods']['run']}/{value['methods']['total']} | {never} |"
        )

    return "\n".join(out) + "\n"


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def _fail(code: int, message: str) -> int:
    print(f"php-coverage: {message}", file=sys.stderr)
    _append_summary(f"## PHP coverage\n\n**No coverage collected:** {message}\n")
    return code


def main(argv: list[str]) -> int:
    out_index = argv.index("--out") if "--out" in argv else -1
    out_dir = argv[out_index + 1] if out_index != -1 and out_index + 1 < len(argv) else None
    rest = [arg for index, arg in enumerate(argv) if index not in (out_index, out_index + 1)]
    clover = rest[0] if rest else None
    if out_index == -1 or not out_dir or not clover:
        print("Usage: python3 tools/monthly/php_coverage.py --out <dir> <clover.xml>", file=sys.stderr)
        return 64
    if not os.path.exists(clover):
        return _fail(2, f"PHPUnit wrote no report at {clover}: no coverage driver (pcov) loaded, or the tests did not run.")
    root = str(Path(__file__).resolve().parents[2])
    try:
        with open(clover, "r", encoding="utf-8") as fh:
            xml = fh.read()
        result = parse_clover(xml, root)
    except (OSError, ET.ParseError) as error:
        return _fail(3, f"{clover} is not valid XML ({error}).")

    result["driver"] = os.environ.get("COVERAGE_DRIVER") or None
    if result["totals"]["lines"]["total"] == 0:
        return _fail(
            3,
            f"{clover} measured no line ({result['totals']['files']} files): the coverage driver collected nothing, or the scope is empty.",
        )

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "php-coverage.json"), "w", encoding="utf-8") as fh:
        fh.write(dumps_strict(result) + "\n")
    text = markdown(result)
    with open(os.path.join(out_dir, "php-coverage.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
