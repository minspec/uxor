#!/usr/bin/env python3
"""Validate config/project/ontology.json, enforce retired-term bans across tracked files, and generate/check docs/ONTOLOGY.md.

Usage:
  python3 -I -S -B tools/ontology.py --check   # validate ontology, scan tracked files, verify docs/ONTOLOGY.md is up to date
  python3 -I -S -B tools/ontology.py --write   # validate ontology and regenerate docs/ONTOLOGY.md
"""

from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.lib.kit import REPO_ROOT, read_utf8, write_utf8  # noqa: E402
from tools.lib.ontology import (  # noqa: E402
    load_ontology,
    render_ontology_doc,
    scan_repository,
    validate_ontology,
)


def main(argv: list[str] | None = None) -> int:
    args = set(sys.argv[1:] if argv is None else argv)
    check_only = "--check" in args
    write_mode = "--write" in args

    if check_only == write_mode or not args.issubset({"--check", "--write"}):
        print("Usage: python3 -I -S -B tools/ontology.py <--check | --write>", file=sys.stderr)
        return 2

    root = Path(REPO_ROOT)
    ontology = load_ontology(root)
    schema_problems = validate_ontology(ontology, root)
    if schema_problems:
        print("Ontology validation failed:", file=sys.stderr)
        for problem in schema_problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    doc_path = root / "docs/ONTOLOGY.md"
    rendered = render_ontology_doc(ontology)

    if write_mode:
        write_utf8(doc_path, rendered)
        print(
            f"Wrote docs/ONTOLOGY.md ({len(ontology['boundaries'])} boundaries, "
            f"{len(ontology['terms'])} terms, {len(ontology['banned'])} banned rules)."
        )
        return 0

    errors: list[str] = []
    if not doc_path.exists() or read_utf8(doc_path) != rendered:
        errors.append("docs/ONTOLOGY.md is out of date; run `python3 -I -S -B tools/ontology.py --write`.")

    findings = scan_repository(ontology, root)
    for finding in findings:
        errors.append(
            f"{finding['file']}:{finding['line']}: banned term \"{finding['match']}\" ({finding['ruleId']}) "
            f"— use {finding['replacement']}. {finding['reason']}"
        )

    if errors:
        print(f"Ontology check failed ({len(errors)} issue(s)):", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(
        f"Ontology verified ({len(ontology['boundaries'])} boundaries, "
        f"{len(ontology['terms'])} terms, {len(ontology['banned'])} banned rules; 0 violations)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
