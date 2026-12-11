#!/usr/bin/env python3
"""The monthly job's JS coverage report (docs/TESTING.md, *Monthly job*).

Merges the V8 coverage the browser tests record with JS_COVERAGE (tests/e2e/coverage.ts), one
file per test and retry, possibly from several shards, and maps it to the kit's controllers
(<recipe>/assets/controllers/*.js) and shared libraries (<recipe>/assets/lib/*.js). Scripts that
are not a recipe's controller or library (the test host's own controllers) are left out; vendor
and importmap packages were never recorded. Non-passing test attempts are excluded, served-file
SHA-256 mismatches fail closed, and --shards <n> requires every shard 1..n to be present and
non-empty.

Per module: lines run (a line counts when its first non-blank character, outside comments, ran),
functions run, and its named methods/functions that never ran in any test, the "every controller
method runs once" line. A module no test loaded is reported with every method or function it
declares as never run.

Usage: python3 tools/monthly/js_coverage.py --out <dir> [--shards <n>] <raw dir>...
Writes <dir>/js-coverage.json and <dir>/js-coverage.md (also appended to $GITHUB_STEP_SUMMARY).
Exit status: 0 a report, 2 nothing to read or missing/empty shard (no recorded file, missing shard,
or no recipe module loaded: JS_COVERAGE was not set, a shard was lost, or the browser recorded
nothing), 3 served-file SHA-256 mismatch, 64 bad usage.
"""

from bisect import bisect_right
from collections import Counter
from collections.abc import Collection
import hashlib
import math
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.strict_json import dumps_strict, load_strict  # noqa: E402

INTERNAL = frozenset({"", "<static_initializer>", "<instance_members_initializer>"})
ASSET_KINDS = ("controllers", "lib")
_CTRL_DIGEST_RE = re.compile(r"/assets/controllers/([^/]+)-[A-Za-z0-9_-]{7}\.js$")
_CTRL_EXACT_RE = re.compile(r"/assets/controllers/([^/]+)\.js$")
_ASSET_EXACT_RE = re.compile(r"/assets/(controllers|lib)/([^/]+)\.js$")
_ASSET_DIGEST_RE = re.compile(r"/assets/(controllers|lib)/([^/]+)-[A-Za-z0-9_-]{7}\.js$")
_METHOD_RE = re.compile(
    r"^ {4}(?:static\s+)?(?:async\s+)?(?:(get|set)\s+)?(#?[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{",
    re.MULTILINE | re.ASCII,
)
_FUNC_RE = re.compile(
    r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(",
    re.MULTILINE | re.ASCII,
)
_CONTROL_FLOW = frozenset({"if", "for", "while", "switch", "catch", "function"})
_SHARD_DIR_RE = re.compile(r"(?:^|-)(\d+)$", re.ASCII)
_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$", re.ASCII)


def _pct(covered: int, total: int) -> int | float | None:
    if total == 0:
        return None
    scaled = math.floor((covered / total) * 1000 + 0.5)
    if scaled % 10 == 0:
        return scaled // 10
    return scaled / 10


def _show(value: int | float | None) -> str:
    return "—" if value is None else f"{value}%"


def _ensure_contained_regular(path: Path, root_real: Path, *, kind: str) -> None:
    if path.is_symlink():
        raise ValueError(f"symlinked {kind} is not allowed: {path}")
    resolved = path.resolve()
    if not resolved.is_relative_to(root_real):
        raise ValueError(f"{kind} escapes repository root: {path} -> {resolved}")


def recipe_controllers(root: str | Path) -> list[dict]:
    """Every recipe controller and shared library of the kit at `root` (fail-closed on symlinks & duplicates)."""
    root_path = Path(root)
    root_real = root_path.resolve()
    scripts: list[dict] = []
    seen_keys: dict[str, str] = {}
    for entry in sorted(os.scandir(root_path), key=lambda item: item.name):
        entry_path = Path(entry.path)
        if entry.is_symlink():
            if os.path.exists(os.path.join(entry.path, "manifest.json")):
                raise ValueError(f"symlinked recipe directory is not allowed: {entry.name}")
            continue
        if not entry.is_dir(follow_symlinks=False):
            continue
        manifest_path = entry_path / "manifest.json"
        if manifest_path.is_symlink():
            raise ValueError(f"symlinked recipe manifest is not allowed: {entry.name}/manifest.json")
        if not manifest_path.is_file():
            continue
        _ensure_contained_regular(entry_path, root_real, kind="recipe directory")
        _ensure_contained_regular(manifest_path, root_real, kind="recipe manifest")
        assets_dir = entry_path / "assets"
        if assets_dir.is_symlink():
            raise ValueError(f"symlinked assets directory is not allowed: {entry.name}/assets")
        if not assets_dir.is_dir():
            continue
        for kind in ASSET_KINDS:
            kind_dir = assets_dir / kind
            if kind_dir.is_symlink():
                raise ValueError(f"symlinked asset directory is not allowed: {entry.name}/assets/{kind}")
            if not kind_dir.is_dir():
                continue
            _ensure_contained_regular(kind_dir, root_real, kind="asset directory")
            for asset_entry in sorted(os.scandir(kind_dir), key=lambda item: item.name):
                if not asset_entry.name.endswith(".js"):
                    continue
                asset_path = Path(asset_entry.path)
                if asset_entry.is_symlink():
                    raise ValueError(f"symlinked script file is not allowed: {entry.name}/assets/{kind}/{asset_entry.name}")
                if not asset_entry.is_file(follow_symlinks=False):
                    continue
                _ensure_contained_regular(asset_path, root_real, kind="script file")
                name = asset_entry.name[:-3]
                key = f"{kind}/{name}"
                rel_file = f"{entry.name}/assets/{kind}/{asset_entry.name}"
                if key in seen_keys:
                    raise ValueError(f"duplicate recipe asset key '{key}': {seen_keys[key]} and {rel_file}")
                seen_keys[key] = rel_file
                scripts.append(
                    {
                        "key": key,
                        "name": name,
                        "kind": kind,
                        "file": rel_file,
                    }
                )

    scripts.sort(key=lambda item: item["file"])
    return scripts


def controller_name(url: str) -> str | None:
    """Strip AssetMapper's 7-character digest from a controller URL."""
    pathname = urlsplit(url).path
    match = _CTRL_DIGEST_RE.search(pathname) or _CTRL_EXACT_RE.search(pathname)
    return match.group(1) if match else None


def script_asset_path(url: str, known_keys: Collection[str] | None = None) -> str | None:
    """Map an AssetMapper controller or lib URL to '<kind>/<name>'."""
    pathname = urlsplit(url).path
    exact = _ASSET_EXACT_RE.search(pathname)
    if not exact:
        return None
    raw_key = f"{exact.group(1)}/{exact.group(2)}"
    if known_keys is not None and raw_key in known_keys:
        return raw_key
    digested = _ASSET_DIGEST_RE.search(pathname)
    if digested:
        stripped_key = f"{digested.group(1)}/{digested.group(2)}"
        if known_keys is None or stripped_key in known_keys:
            return stripped_key

    return None if known_keys is not None else raw_key


def ran_characters(length: int, functions: list[dict]) -> bytearray:
    """Which characters of a script ran, applying V8's nested ranges outermost first."""
    ranges = [rng for fn in functions for rng in fn["ranges"]]
    ranges.sort(key=lambda rng: (rng["startOffset"], -rng["endOffset"]))
    counts = bytearray(length)
    for rng in ranges:
        start = max(0, rng["startOffset"])
        end = min(length, rng["endOffset"])
        if end > start:
            val = 1 if rng["count"] > 0 else 0
            counts[start:end] = bytes((val,)) * (end - start)
    return counts


def utf16_len(text: str) -> int:
    """Length of text in UTF-16 code units (matching JavaScript String.length and V8 coverage offsets)."""
    return len(text.encode("utf-16-le")) // 2


def code_lines(source: str) -> dict[int, int]:
    """Map 0-based code line index to the UTF-16 code-unit offset of its first non-blank character outside comments."""
    lines: dict[int, int] = {}
    in_block = False
    offset = 0
    for index, line in enumerate(source.split("\n")):
        rest = line
        skipped = 0
        while True:
            if in_block:
                end = rest.find("*/")
                if end == -1:
                    rest = ""
                    break
                in_block = False
                skipped += utf16_len(rest[: end + 2])
                rest = rest[end + 2 :]
                continue
            lead = len(rest) - len(rest.lstrip())
            if rest.startswith("/*", lead):
                in_block = True
                skipped += utf16_len(rest[: lead + 2])
                rest = rest[lead + 2 :]
                continue
            break
        trimmed = rest.lstrip()
        if trimmed != "" and not trimmed.startswith("//"):
            lines[index] = offset + skipped + utf16_len(rest[: len(rest) - len(trimmed)])
        offset += utf16_len(line) + 1

    return lines


def declared_methods(source: str) -> list[str]:
    """Class methods (4-space indented) and top-level module functions, for an unloaded file."""
    found: list[tuple[int, str]] = []
    for match in _METHOD_RE.finditer(source):
        if match.group(2) not in _CONTROL_FLOW:
            name = f"{match.group(1)} {match.group(2)}" if match.group(1) else match.group(2)
            found.append((match.start(), name))
    for match in _FUNC_RE.finditer(source):
        found.append((match.start(), match.group(1)))
    found.sort(key=lambda item: item[0])
    return list(dict.fromkeys(name for _, name in found))


def _json_files_in(directory: str | Path) -> list[str]:
    if not os.path.exists(directory):
        return []
    files: list[str] = []
    for dirpath, _, filenames in os.walk(directory):
        for name in filenames:
            if name.endswith(".json"):
                files.append(os.path.join(dirpath, name))
    return files


def validate_recording(recording: object, label: str = "recording") -> dict:
    """Validate a single JS coverage recording's schema; raise ValueError naming its source."""
    if not isinstance(recording, dict):
        raise ValueError(f"invalid JS coverage recording ({label}): expected JSON object")
    status = recording.get("status")
    if not isinstance(status, str) or status.strip() == "":
        raise ValueError(f"invalid JS coverage recording ({label}): missing status")
    scripts = recording.get("scripts")
    if not isinstance(scripts, list):
        raise ValueError(f"invalid JS coverage recording ({label}): missing scripts array")
    for index, script in enumerate(scripts):
        if (
            not isinstance(script, dict)
            or not isinstance(script.get("url"), str)
            or not isinstance(script.get("sha256"), str)
            or not isinstance(script.get("functions"), list)
        ):
            raise ValueError(f"invalid JS coverage recording ({label}): malformed scripts[{index}]")
    return recording


def _parse_recording_file(file_path: str) -> dict:
    try:
        parsed = load_strict(file_path)
    except (OSError, ValueError) as error:
        raise ValueError(f"unreadable JS coverage recording ({file_path}): {error}") from error
    return validate_recording(parsed, file_path)


def check_shards(dirs: list[str | Path], expected_shards: int) -> list[str]:
    """Verify every expected shard 1..expected_shards exists and has at least one valid recording."""
    shards: dict[int, str] = {}
    problems: list[str] = []

    def register(directory: str) -> bool:
        match = _SHARD_DIR_RE.search(os.path.basename(os.path.normpath(directory)))
        if not match:
            return False
        n = int(match.group(1))
        if n < 1 or n > expected_shards:
            problems.append(f"unexpected shard {n}/{expected_shards} ({directory})")
        elif n in shards:
            problems.append(f"duplicate shard {n}/{expected_shards} ({shards[n]} and {directory})")
        else:
            shards[n] = directory
        return True

    for raw_dir in dirs:
        dir_str = str(raw_dir)
        if not os.path.exists(dir_str):
            continue
        if register(dir_str):
            continue
        if os.path.isdir(dir_str):
            for entry in os.scandir(dir_str):
                if entry.is_dir():
                    register(entry.path)

    for n in range(1, expected_shards + 1):
        directory = shards.get(n)
        if not directory:
            problems.append(f"shard {n}/{expected_shards} missing")
            continue
        files = _json_files_in(directory)
        if not files:
            problems.append(f"shard {n}/{expected_shards} recorded no tests ({directory})")
            continue
        for file_path in files:
            try:
                _parse_recording_file(file_path)
            except ValueError as error:
                problems.append(f"shard {n}/{expected_shards}: {error}")

    if problems:
        raise ValueError(f"incomplete JS coverage shards: {'; '.join(problems)}")

    return [shards[n] for n in sorted(shards)]


def read_recordings(dirs: list[str | Path]) -> list[dict]:
    """Read and validate every recorded JSON file under the raw directories."""
    recordings: list[dict] = []
    for directory in dirs:
        for file_path in _json_files_in(directory):
            recordings.append(_parse_recording_file(file_path))
    return recordings


def report(root: str | Path, recordings: list[dict]) -> dict:
    """Compute per-controller/lib coverage over every passing recording."""
    modules = recipe_controllers(root)
    by_key = {mod["key"]: mod for mod in modules}
    validated = [validate_recording(rec, f"recordings[{index}]") for index, rec in enumerate(recordings)]
    passed = [rec for rec in validated if rec["status"] == "passed"]
    excluded = len(validated) - len(passed)

    scripts_by_file: dict[str, list[dict]] = {}
    for recording in passed:
        for script in recording["scripts"]:
            key = script_asset_path(script["url"], by_key)
            mod = by_key.get(key) if key is not None else None
            if mod:
                scripts_by_file.setdefault(mod["file"], []).append(script)

    result: dict = {
        "controllers": {},
        "totals": {},
        "recordings": len(passed),
        "excluded": excluded,
        "notes": [],
    }
    if excluded > 0:
        plural = "" if excluded == 1 else "s"
        result["notes"].append(f"excluded {excluded} non-passing test recording{plural} from coverage")

    mismatches: list[str] = []
    for mod in modules:
        file_rel = mod["file"]
        with open(os.path.join(root, file_rel), "r", encoding="utf-8", newline="") as fh:
            source = fh.read()
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        lines = code_lines(source)
        recorded = scripts_by_file.get(file_rel, [])
        if not recorded:
            methods = declared_methods(source)
            result["controllers"][file_rel] = {
                "loaded": False,
                "lines": {"covered": 0, "total": len(lines), "pct": _pct(0, len(lines))},
                "functions": None,
                "methods": {"run": 0, "total": len(methods)},
                "neverRun": methods,
            }
            continue

        # The copy the test host served must be the recipe's file, or offsets do not map to its lines: fail closed.
        matching = [script for script in recorded if script["sha256"] == digest]
        if len(matching) != len(recorded):
            mismatches.append(
                f"{file_rel}: {len(recorded) - len(matching)} of {len(recorded)} recordings served another copy (clear test-host cache / remove stale public/assets)"
            )
            continue

        source_utf16_len = utf16_len(source)
        line_starts_utf16 = [0]
        pos = 0
        for raw_line in source.split("\n")[:-1]:
            pos += utf16_len(raw_line) + 1
            line_starts_utf16.append(pos)

        ran = bytearray(source_utf16_len)
        functions: dict[str, dict] = {}
        for script in matching:
            script_ran = ran_characters(source_utf16_len, script["functions"])
            for index, value in enumerate(script_ran):
                if value:
                    ran[index] = 1
            for fn in script["functions"]:
                ranges = fn.get("ranges") or []
                if not ranges:
                    continue
                first_range = ranges[0]
                if first_range["startOffset"] == 0 and first_range["endOffset"] >= source_utf16_len:
                    continue  # empty or the module's top level
                key = f"{first_range['startOffset']}:{first_range['endOffset']}"
                known = functions.get(key)
                if known is None:
                    known = {
                        "name": fn["functionName"],
                        "ran": False,
                        "line": max(1, bisect_right(line_starts_utf16, first_range["startOffset"])),
                    }
                    functions[key] = known
                if first_range["count"] > 0:
                    known["ran"] = True

        covered = sum(1 for offset in lines.values() if ran[offset])
        all_fns = list(functions.values())
        # A callback's name V8 infers from where it is passed (`target.addEventListener.once`) is no method.
        methods = [fn for fn in all_fns if fn["name"] not in INTERNAL and "." not in fn["name"]]
        name_counts = Counter(fn["name"] for fn in methods)
        shared = {name for name, count in name_counts.items() if count > 1}
        never_run = [
            f"{fn['name']} (line {fn['line']})" if fn["name"] in shared else fn["name"]
            for fn in sorted((fn for fn in methods if not fn["ran"]), key=lambda fn: fn["line"])
        ]
        result["controllers"][file_rel] = {
            "loaded": True,
            "lines": {"covered": covered, "total": len(lines), "pct": _pct(covered, len(lines))},
            "functions": {"run": sum(1 for fn in all_fns if fn["ran"]), "total": len(all_fns)},
            "methods": {"run": len(methods) - len(never_run), "total": len(methods)},
            "neverRun": never_run,
        }

    if mismatches:
        bullets = "\n".join(f"- {line}" for line in mismatches)
        raise ValueError(f"served script SHA-256 mismatch (refusing to degrade to 0%):\n{bullets}")

    values = list(result["controllers"].values())
    lines_covered = sum(v["lines"]["covered"] for v in values)
    lines_total = sum(v["lines"]["total"] for v in values)
    fns_run = sum((v["functions"]["run"] if v["functions"] else 0) for v in values)
    fns_total = sum((v["functions"]["total"] if v["functions"] else 0) for v in values)
    methods_run = sum(v["methods"]["run"] for v in values)
    methods_total = sum(v["methods"]["total"] for v in values)
    result["totals"] = {
        "controllers": len(values),
        "loaded": sum(1 for v in values if v["loaded"]),
        "lines": {"covered": lines_covered, "total": lines_total, "pct": _pct(lines_covered, lines_total)},
        "functions": {"run": fns_run, "total": fns_total},
        "methods": {"run": methods_run, "total": methods_total, "pct": _pct(methods_run, methods_total)},
        "neverRun": sum(len(v["neverRun"]) for v in values),
    }

    return result


def markdown(result: dict) -> str:
    """Format the JS coverage report as Markdown."""
    totals = result["totals"]
    every_line = (
        "**Every controller method runs once:** yes, every named method or library function ran in at least one test."
        if totals["neverRun"] == 0
        else f"**Every controller method runs once:** no, {totals['neverRun']} never ran (listed below)."
    )
    out = [
        "## JS coverage of the kit's controllers and libraries (Chromium, V8)",
        "",
        f"{totals['controllers']} modules, {totals['loaded']} loaded by the tests, from {result['recordings']} passing recorded tests. "
        f"Lines: **{_show(totals['lines']['pct'])}** ({totals['lines']['covered']}/{totals['lines']['total']}). "
        f"Methods run at least once: **{totals['methods']['run']}/{totals['methods']['total']}**.",
        "",
        every_line,
        "",
        "| Module | Lines | Functions run | Methods never run |",
        "|---|---:|---:|---|",
    ]
    for file_rel, value in result["controllers"].items():
        functions = f"{value['functions']['run']}/{value['functions']['total']}" if value["functions"] else "not loaded"
        never = ", ".join(f"`{name}`" for name in value["neverRun"]) if value["neverRun"] else "—"
        out.append(
            f"| `{file_rel}` | {_show(value['lines']['pct'])} ({value['lines']['covered']}/{value['lines']['total']}) | "
            f"{functions} | {never} |"
        )
    for note in result["notes"]:
        out.extend(["", f"> {note}"])

    return "\n".join(out) + "\n"


def _parse_args(argv: list[str]) -> dict | None:
    options: dict = {"dirs": []}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--out", "--shards"):
            if i + 1 >= len(argv):
                return None
            i += 1
            options[arg[2:]] = argv[i]
        elif arg.startswith("--"):
            return None
        else:
            options["dirs"].append(arg)
        i += 1
    if not options.get("out"):
        return None
    if "shards" in options:
        if not _POSITIVE_INT_RE.fullmatch(options["shards"]):
            return None
        options["shards"] = int(options["shards"])
    return options


def _append_summary(text: str) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)


def _fail(code: int, message: str) -> int:
    print(f"js-coverage: {message}", file=sys.stderr)
    _append_summary(f"## JS coverage\n\n**No coverage collected:** {message}\n")
    return code


def main(argv: list[str]) -> int:
    options = _parse_args(argv)
    if options is None:
        print("Usage: python3 tools/monthly/js_coverage.py --out <dir> [--shards <n>] <raw dir>...", file=sys.stderr)
        return 64
    read_dirs: list[str | Path] = options["dirs"]
    if "shards" in options:
        try:
            read_dirs = check_shards(options["dirs"], options["shards"])
        except ValueError as error:
            return _fail(2, str(error))

    root = Path(__file__).resolve().parents[2]
    try:
        recordings = read_recordings(read_dirs)
    except ValueError as error:
        return _fail(2, str(error))
    try:
        result = report(root, recordings)
    except ValueError as error:
        return _fail(3, str(error))

    if result["recordings"] == 0 or result["totals"]["loaded"] == 0:
        if len(recordings) == 0:
            joined = ", ".join(str(d) for d in read_dirs) or "(no directory given)"
            why = f"no recorded test in {joined}"
        elif result["recordings"] == 0:
            why = f"0 passing of {len(recordings)} recorded tests"
        else:
            why = f"{result['recordings']} passing recorded tests, none loaded a recipe controller or library"
        return _fail(2, f"no JS coverage to report: {why}. Were the tests run with JS_COVERAGE=<dir>, in Chromium?")

    os.makedirs(options["out"], exist_ok=True)
    with open(os.path.join(options["out"], "js-coverage.json"), "w", encoding="utf-8") as fh:
        fh.write(dumps_strict(result) + "\n")
    text = markdown(result)
    with open(os.path.join(options["out"], "js-coverage.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    _append_summary(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
