"""Compare Kit PHP diagnostics on one verified file set. Run from the kit root."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tomllib


FIXTURES = Path("tools/tests/fixtures/php-analysis")
# Known detection contracts. The Symfony extension can resolve service IDs that Mago cannot.
CONTROLS = {
    "return_type": ("return.type", "invalid-return-statement"),
    "nullable_receiver": ("method.nonObject", "possible-method-access-on-null"),
    "phpunit_narrowing": ("method.notFound", "non-existent-method"),
    "symfony_argument": ("argument.type", "invalid-argument"),
}


def run(*command: str, source: bytes | None = None, findings: bool = False) -> subprocess.CompletedProcess:
    result = subprocess.run(command, input=source, capture_output=True, timeout=300)
    if result.returncode != 0 and not (findings and result.returncode == 1):
        raise RuntimeError(f"{command[0]} exited with status {result.returncode}")
    return result


def check_scope(tool: str, expected: set[str], actual: set[str]) -> None:
    if not expected or expected != actual:
        raise ValueError(f"{tool} scope mismatch. Missing {sorted(expected-actual)!r}, extra {sorted(actual-expected)!r}")


def scope() -> set[str]:
    # Discover tracked sources independently so dropping a path from mago.toml fails the comparison.
    tracked = set(run("git", "ls-files", "-z").stdout.decode().split("\0"))
    roots = tuple(f"{p.parent}/src/" for p in map(Path, tracked) if p.name == "manifest.json" and len(p.parts) == 2)
    directories = (*roots, "tools/kit/", "test-host/config/", "test-host/src/", "test-host/tests/")
    paths = {p for p in tracked if p.startswith(directories) and p.endswith(".php")}
    paths.update(("test-host/bin/console", "test-host/importmap.php", "test-host/mate/config.php", "test-host/public/index.php"))
    for command in ("analyzer", "linter", "formatter"):
        listed = run("mago", "list-files", "--command", command, "-0").stdout.decode().split("\0")
        check_scope(command, paths, set(filter(None, listed)))
    return paths


def validate(result: subprocess.CompletedProcess, paths: set[str], rows: list[dict]) -> list[dict]:
    for row in rows:
        if row["file"] not in paths or row["level"] not in ("Error", "Warning", "Help", "Note"):
            raise ValueError("Unexpected diagnostic outside the requested files or levels")
        if not isinstance(row["rule"], str) or not row["rule"].strip() or type(row["line"]) is not int or row["line"] < 1:
            raise ValueError("Expected a diagnostic rule and a positive source line")
    if result.returncode != int(any(row["level"] == "Error" for row in rows)):
        raise ValueError("Tool exit status disagrees with the error count")
    return rows


def phpstan(binary: str, paths: set[str]) -> list[dict]:
    # Debug traces each file and bypasses the result cache. Disable PCRE JIT only for this trace.
    result = run("php", "-d", "pcre.jit=0", binary, "analyse", "--debug", "--no-progress", "--memory-limit=1G",
                 "--error-format=json", "--configuration=config/tools/phpstan.neon",
                 "--autoload-file=test-host/vendor/autoload.php", "--", *sorted(paths), findings=True)
    trace, _, payload = result.stdout.decode().rstrip().rpartition("\n")
    prefix = str(Path.cwd()) + "/"
    check_scope("PHPStan", paths, {line.removeprefix(prefix) for line in trace.splitlines() if line.startswith(prefix)})
    report = json.loads(payload)
    rows = []
    for path, detail in report["files"].items():
        path = path.removeprefix(prefix)
        messages = detail["messages"]
        if (path not in paths or not isinstance(messages, list)
                or type(detail["errors"]) is not int or detail["errors"] != len(messages)):
            raise ValueError(f"Inconsistent PHPStan file report for {path}")
        for item in messages:
            row = dict(file=path, line=item["line"], level="Error", rule=item["identifier"])
            if path == str(FIXTURES / "editor_data.php"):
                row["message"] = item["message"]
            rows.append(row)
    totals = report["totals"]
    if (report["errors"] != [] or type(totals["errors"]) is not int or totals["errors"] != 0
            or type(totals["file_errors"]) is not int or totals["file_errors"] != len(rows)):
        raise ValueError("PHPStan reported a global error or incomplete diagnostics")
    return validate(result, paths, rows)


def mago(command: str, paths: set[str]) -> list[dict]:
    result = run("mago", command, "--reporting-format=json", "--", *sorted(paths), findings=True)
    if not result.stdout.strip():
        target = next(iter(paths)) if len(paths) == 1 else f"{len(paths)} files"
        raise ValueError(f"Mago {command} returned no report for {target}")
    rows = []
    issues = json.loads(result.stdout)["issues"]
    if not isinstance(issues, list):
        raise ValueError("Expected a Mago issue list")
    for issue in issues:
        primary = [a["span"] for a in issue["annotations"] if a["kind"] == "Primary"]
        if len(primary) != 1:
            raise ValueError("Expected one primary location per Mago issue")
        span = primary[0]
        rows.append(dict(file=span["file_id"]["name"], line=span["start"]["line"], level=issue["level"], rule=issue["code"]))
    return validate(result, paths, rows)


def evaluated_lines(pairs: set[str]) -> dict[str, int]:
    script = """
    foreach (array_slice($argv, 1) as $path) {
        $lines = [];
        foreach (PhpToken::tokenize(file_get_contents($path), TOKEN_PARSE) as $token) {
            if ($token->is(T_COMMENT) && $token->text === '// evaluated') {
                $lines[] = $token->line;
            }
        }
        if (count($lines) !== 1) {
            throw new LogicException('Expected exactly one evaluated expression');
        }
        $result[$path] = $lines[0];
    }
    echo json_encode($result, JSON_THROW_ON_ERROR);
    """
    return json.loads(run("php", "-r", script, "--", *sorted(pairs)).stdout)


def score(tool: str, rows: list[dict], lines: dict[str, int]) -> dict[str, bool]:
    errors = {(r["file"], r["line"], r["rule"]) for r in rows if r["level"] == "Error"}
    if any(not path.endswith("/bad.php") for path, _, _ in errors):
        raise ValueError(f"{tool} rejected a valid control: {sorted(errors)!r}")
    detected = {}
    for case, rules in CONTROLS.items():
        file = str(FIXTURES / case / "bad.php")
        rule = rules[0 if tool == "PHPStan" else 1]
        detected[case] = (file, lines[file], rule) in errors
        if not detected[case] and (tool, case) != ("Mago", "symfony_argument"):
            raise ValueError(f"{tool} missed {case}, expected {rule} on line {lines[file]}")
    return detected


def check_editor_types(rows: list[dict]) -> list[dict]:
    # dumpType emits one diagnostic even for the correct type. Require both calls to have run.
    editor = str(FIXTURES / "editor_data.php")
    types = [r for r in rows if r["file"] == editor]
    if (len(types) != 2 or types[0]["line"] == types[1]["line"]
            or any(r["rule"] != "phpstan.dumpType" or r["message"] != "Dumped type: string|null" for r in types)):
        raise ValueError("Expected PHPStan to infer string|null for both editor fields")
    return [r for r in rows if r["file"] != editor]


def controls(binary: str) -> dict:
    verifier = str(FIXTURES / "verify.php")
    try:
        result = run("php", verifier)
    except RuntimeError as error:
        raise ValueError(f"Positive controls failed. Run php {verifier} for the failing example.") from error
    if result.stdout != b"OK\n":
        raise ValueError("The positive PHP controls did not complete")
    pairs = {str(FIXTURES / case / f"{side}.php") for case in CONTROLS for side in ("good", "bad")}
    lines = evaluated_lines(pairs)
    pairs.add(str(FIXTURES / "semver.php"))
    stan = check_editor_types(phpstan(binary, pairs | {str(FIXTURES / "editor_data.php")}))
    # Separate calls distinguish a valid empty issues list from an excluded file (no report).
    analysis = [row for path in sorted(pairs) for row in mago("analyze", {path})]
    return {"PHPStan": score("PHPStan", stan, lines), "Mago": score("Mago", analysis, lines)}


def format_changes(paths: set[str]) -> list[str]:
    changed = []
    for path in sorted(paths):
        source = Path(path).read_bytes()
        formatted = run("mago", "format", "--stdin-input", "--stdin-filepath", path, source=source).stdout
        if source and not formatted:
            raise ValueError(f"Empty formatter output for {path}")
        if source != formatted:
            changed.append(path)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phpstan", default="tools/ci/phpstan/vendor/bin/phpstan")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    versions = {"mago": run("mago", "--version").stdout.decode().strip(),
                "phpstan": run("php", args.phpstan, "--version").stdout.decode().strip()}
    if versions["mago"] != "mago " + tomllib.loads(Path("mago.toml").read_text())["version"]:
        raise ValueError("Mago version differs from mago.toml")
    paths = scope()
    probes = controls(args.phpstan)
    diagnostics = {"PHPStan": phpstan(args.phpstan, paths), "Mago analysis": mago("analyze", paths),
                   "Mago lint": mago("lint", paths)}
    formatting = format_changes(paths)
    report = dict(versions=versions, files=sorted(paths), controls=probes, diagnostics=diagnostics, format_changes=formatting)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"### PHP comparison across {len(paths)} tracked files\n")
    print("The comparison, controls and report are required. Findings here are advisory."
          " The separate PHPStan level 8 check remains required.\n")
    print("| Tool | Recipes | Tests | Other host | Kit tools | Total errors | Warnings |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for tool, rows in diagnostics.items():
        counts = Counter(row["level"] for row in rows)
        files = [row["file"] for row in rows if row["level"] == "Error"]
        tests = sum(path.startswith("test-host/tests/") for path in files)
        host = sum(path.startswith("test-host/") for path in files) - tests
        kit = sum(path.startswith("tools/kit/") for path in files)
        recipes = len(files) - tests - host - kit
        print(f"| {tool} | {recipes} | {tests} | {host} | {kit} | {counts['Error']} | {counts['Warning']} |")
    print(f"\nMago would reformat {len(formatting)} files.\n")
    for tool, cases in probes.items():
        missed = [case for case, errors in cases.items() if not errors]
        print(f"- {tool} detected {len(cases)-len(missed)}/{len(cases)} bad controls."
              + (f" Missed {', '.join(missed)}." if missed else ""))


if __name__ == "__main__":
    main()
