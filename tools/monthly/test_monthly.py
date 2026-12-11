"""The cases of the monthly job's report tools (tools/monthly/*.py, tools/monthly/php-scope.php) and workflow invariants.

The monthly workflow runs them before its reports; locally:
    python3 -m unittest tools/monthly/test_monthly.py
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.monthly.infection import markdown as infection_markdown, summarize  # noqa: E402
from tools.monthly.js_coverage import (  # noqa: E402
    check_shards,
    code_lines,
    controller_name,
    declared_methods,
    ran_characters,
    recipe_controllers,
    report,
    script_asset_path,
    utf16_len,
)
from tools.monthly.php_coverage import parse_clover  # noqa: E402
from tools.monthly.screenshots import merge as merge_screenshots, screenshot_results  # noqa: E402
from tools.monthly.timings import (  # noqa: E402
    gather as gather_timings,
    markdown as timings_markdown,
    validate_completeness,
)
from tools.monthly.trends import collect, markdown as trends_markdown, screenshot_changes  # noqa: E402
from tools.tests.workflow_step import step_in  # noqa: E402

HERE = Path(__file__).resolve().parent


def _run_py(script: str, args: list[str], *, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GITHUB_STEP_SUMMARY": ""}
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(HERE / script), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _clover(statements: int, covered: int) -> str:
    return (
        '<?xml version="1.0"?>\n'
        '<coverage><project><package name="App">\n'
        '<file name="/repo/data-table/src/UXor/DataTable/Filter.php">\n'
        f'<class name="App\\UXor\\DataTable\\Filter" namespace="App"><metrics methods="2" coveredmethods="1" statements="{statements}" coveredstatements="{covered}"/></class>\n'
        '<line num="10" type="method" name="choices" visibility="public" count="3"/>\n'
        '<line num="11" type="stmt" count="3"/>\n'
        '<line num="15" type="method" name="label" visibility="public" count="0"/>\n'
        '<line num="16" type="stmt" count="0"/>\n'
        f'<metrics loc="20" ncloc="18" classes="1" methods="2" coveredmethods="1" statements="{statements}" coveredstatements="{covered}"/>\n'
        "</file></package></project></coverage>"
    )


INFECTION_LOG = {
    "stats": {
        "totalMutantsCount": 3,
        "killedCount": 1,
        "notCoveredCount": 1,
        "escapedCount": 1,
        "errorCount": 0,
        "syntaxErrorCount": 0,
        "skippedCount": 0,
        "ignoredCount": 0,
        "timeOutCount": 0,
        "msi": 33.3,
        "mutationCodeCoverage": 66.6,
        "coveredCodeMsi": 50,
    },
    "escaped": [
        {
            "mutator": {
                "mutatorName": "CastString",
                "originalFilePath": "/repo/data-table/src/A.php",
                "originalStartLine": 12,
            },
            "diff": "-(string) $id\n+$id",
        }
    ],
    "uncovered": [
        {
            "mutator": {
                "mutatorName": "Coalesce",
                "originalFilePath": "/repo/editor/src/B.php",
                "originalStartLine": 3,
            },
            "diff": "-a ?? b\n+b ?? a",
        }
    ],
}

PHP_SAMPLE = {
    "totals": {"lines": {"covered": 3, "total": 4, "pct": 75}, "methods": {"run": 1, "total": 2}},
    "files": {"a.php": {"lines": {"pct": 75}, "neverRun": ["label"]}},
}


def _js_sample(pct: int | float, never_run: list[str]) -> dict:
    return {
        "totals": {"lines": {"covered": 1, "total": 2, "pct": pct}, "methods": {"run": 1, "total": 2}},
        "controllers": {"x/assets/controllers/x_controller.js": {"lines": {"pct": pct}, "neverRun": never_run}},
    }


def _pw_report(tests: list[tuple], errors: list | None = None) -> dict:
    specs = []
    for entry in tests:
        project, file_path, line, title, results = entry[:5]
        annotations = entry[5] if len(entry) > 5 else []
        specs.append(
            {
                "title": title,
                "file": file_path,
                "line": line,
                "ok": True,
                "tests": [
                    {
                        "projectName": project,
                        "status": "expected",
                        "annotations": annotations,
                        "results": results,
                    }
                ],
            }
        )
    return {
        "config": {"version": "1.58.2", "projects": []},
        "errors": errors or [],
        "suites": [{"title": "f", "file": "f", "specs": specs}],
    }


def _timing(step: str, duration_ms: int | float, inp_ms: int | float | None) -> dict:
    return {"type": "timing", "description": json.dumps({"step": step, "durationMs": duration_ms, "inpMs": inp_ms})}


class MonthlyToolsTest(unittest.TestCase):
    def scratch(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="monthly-"))
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def test_controller_name_and_script_asset_path_strip_digests(self) -> None:
        self.assertEqual(
            controller_name("https://localhost/assets/controllers/uxor_tooltip_controller-a_bKK47.js"),
            "uxor_tooltip_controller",
        )
        self.assertEqual(
            controller_name("https://localhost/assets/controllers/uxor_calendar_controller--WTY0qc.js"),
            "uxor_calendar_controller",
        )
        self.assertIsNone(
            controller_name("https://localhost/assets/vendor/@hotwired/stimulus/stimulus.index-abcdefg.js")
        )

        self.assertEqual(
            script_asset_path("https://localhost/assets/controllers/uxor_tooltip_controller-a_bKK47.js"),
            "controllers/uxor_tooltip_controller",
        )
        self.assertEqual(
            script_asset_path("https://localhost/assets/lib/uxor-dialog-a_bKK47.js"),
            "lib/uxor-dialog",
        )
        self.assertEqual(
            script_asset_path("https://localhost/assets/lib/uxor-dialog--WTY0qc.js"),
            "lib/uxor-dialog",
        )
        self.assertEqual(
            script_asset_path("https://localhost/assets/lib/uxor-pending-a_bKK47.js"),
            "lib/uxor-pending",
        )
        # Undigested filename whose suffix after '-' is 7 chars must still match when known_keys holds it.
        self.assertEqual(
            script_asset_path("https://localhost/assets/lib/uxor-pending.js", {"lib/uxor-pending"}),
            "lib/uxor-pending",
        )
        self.assertIsNone(
            script_asset_path("https://localhost/assets/vendor/@hotwired/stimulus/stimulus.index-abcdefg.js")
        )

    def test_ran_characters_inner_zero_overrides_outer_range(self) -> None:
        ran = ran_characters(
            10,
            [
                {"functionName": "", "ranges": [{"startOffset": 0, "endOffset": 10, "count": 1}]},
                {
                    "functionName": "m",
                    "ranges": [
                        {"startOffset": 2, "endOffset": 8, "count": 3},
                        {"startOffset": 4, "endOffset": 6, "count": 0},
                    ],
                },
            ],
        )
        self.assertEqual(list(ran), [1, 1, 1, 1, 0, 0, 1, 1, 1, 1])

    def test_code_lines_leaves_out_blank_and_comment_lines(self) -> None:
        source = "\n".join(
            [
                "/**",
                " * Doc.",
                " */",
                "",
                "a(); // note",
                "    // only a comment",
                "    /* one line */ b();",
                "c('image/*');",
                "d();",
            ]
        )
        lines = code_lines(source)
        self.assertEqual(list(lines.keys()), [4, 6, 7, 8])
        self.assertEqual(source[lines[6] : lines[6] + 4], "b();")

    def test_report_preserves_utf16_offsets_around_non_bmp_characters(self) -> None:
        root = self.scratch()
        (root / "emoji" / "assets" / "controllers").mkdir(parents=True)
        (root / "emoji" / "manifest.json").write_text("{}", encoding="utf-8")
        source = (
            "/* 🎉🚀 */ export default class {\n"
            "    run() {\n"
            "        return '🎉🚀✨';\n"
            "    }\n"
            "    missed() {\n"
            "        return 1;\n"
            "    }\n"
            "    other() {\n"
            "        return { run: () => 2 };\n"
            "    }\n"
            "}\n"
        )
        (root / "emoji" / "assets" / "controllers" / "emoji_controller.js").write_text(source, encoding="utf-8")
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
        u16_of = lambda needle: utf16_len(source[: source.index(needle)])
        total_u16 = utf16_len(source)
        run_start = u16_of("run() {")
        missed_start = u16_of("missed() {")
        other_start = u16_of("other() {")
        arrow_start = u16_of("() => 2")
        recording = {
            "test": "emoji",
            "status": "passed",
            "scripts": [
                {
                    "url": "https://localhost/assets/controllers/emoji_controller-abcdefg.js",
                    "sha256": digest,
                    "functions": [
                        {"functionName": "", "ranges": [{"startOffset": 0, "endOffset": total_u16, "count": 1}]},
                        {"functionName": "run", "ranges": [{"startOffset": run_start, "endOffset": missed_start - 5, "count": 1}]},
                        {"functionName": "missed", "ranges": [{"startOffset": missed_start, "endOffset": other_start - 5, "count": 0}]},
                        {"functionName": "other", "ranges": [{"startOffset": other_start, "endOffset": total_u16 - 2, "count": 1}]},
                        {"functionName": "run", "ranges": [{"startOffset": arrow_start, "endOffset": arrow_start + 7, "count": 0}]},
                    ],
                }
            ],
        }
        result = report(root, [recording])
        mod = result["controllers"]["emoji/assets/controllers/emoji_controller.js"]
        self.assertTrue(mod["loaded"])
        # Lines 5, 6, 7 (missed) are uncovered; arrow on line 9 starts after `return { run: `, so line 9's first char ran (8/11 covered).
        self.assertEqual(mod["lines"], {"covered": 8, "total": 11, "pct": 72.7})
        self.assertEqual(mod["methods"], {"run": 2, "total": 4})
        self.assertEqual(mod["neverRun"], ["missed", "run (line 9)"])

    def test_recipe_controllers_rejects_symlinks_and_duplicate_keys(self) -> None:
        # 1. In-repository symlink recipe alias is rejected instead of double-counting or overwriting keys
        root = self.scratch()
        (root / "one" / "assets" / "controllers").mkdir(parents=True)
        (root / "one" / "manifest.json").write_text("{}", encoding="utf-8")
        (root / "one" / "assets" / "controllers" / "uxor_one_controller.js").write_text("export default class {}\n", encoding="utf-8")
        os.symlink(root / "one", root / "alias")
        with self.assertRaisesRegex(ValueError, r"symlinked recipe directory"):
            recipe_controllers(root)

        # 2. Out-of-tree symlink target is rejected
        outside = self.scratch()
        (outside / "assets" / "controllers").mkdir(parents=True)
        (outside / "manifest.json").write_text("{}", encoding="utf-8")
        (outside / "assets" / "controllers" / "uxor_ext_controller.js").write_text("export default class {}\n", encoding="utf-8")
        root2 = self.scratch()
        os.symlink(outside, root2 / "escaped")
        with self.assertRaisesRegex(ValueError, r"symlinked recipe directory"):
            recipe_controllers(root2)

        # 3. Duplicate asset key across two real recipes is rejected instead of silently overwriting
        root3 = self.scratch()
        for recipe in ("a", "b"):
            (root3 / recipe / "assets" / "controllers").mkdir(parents=True)
            (root3 / recipe / "manifest.json").write_text("{}", encoding="utf-8")
            (root3 / recipe / "assets" / "controllers" / "uxor_dup_controller.js").write_text("export default class {}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"duplicate recipe asset key 'controllers/uxor_dup_controller'"):
            recipe_controllers(root3)

    def test_declared_methods_reads_class_and_library_functions_not_control_flow(self) -> None:
        source = "\n".join(
            [
                "export function helper(x) {",
                "    return x;",
                "}",
                "function internal() {}",
                "export default class extends Controller {",
                "    connect() {",
                "        if (x) {",
                "        }",
                "    }",
                "    get #canvas() {",
                "    }",
                "    async #load(a, b) {",
                "    }",
                "    static isFoo() {",
                "    }",
                "}",
                "",
            ]
        )
        self.assertEqual(declared_methods(source), ["helper", "internal", "connect", "get #canvas", "#load", "isFoo"])

    def test_report_merges_controllers_and_lib_excludes_failed_and_checks_sha256(self) -> None:
        root = self.scratch()
        source = "export default class {\n    a() {\n        x();\n    }\n    b() {\n        y();\n    }\n}\n"
        lib_source = "export function util() {\n    return 1;\n}\n"
        for recipe in ("one", "two"):
            (root / recipe / "assets/controllers").mkdir(parents=True)
            (root / recipe / "manifest.json").write_text("{}", encoding="utf-8")
            (root / recipe / f"assets/controllers/{recipe}_controller.js").write_text(source, encoding="utf-8")
        (root / "shared/assets/lib").mkdir(parents=True)
        (root / "shared/manifest.json").write_text("{}", encoding="utf-8")
        (root / "shared/assets/lib/uxor-pending.js").write_text(lib_source, encoding="utf-8")

        (root / "test-host/assets/controllers").mkdir(parents=True)
        (root / "test-host/assets/controllers/own_controller.js").write_text(source, encoding="utf-8")

        a = source.index("a()")
        b = source.index("b()")

        def script(a_count: int, b_count: int, sha256: str) -> dict:
            return {
                "url": "https://localhost/assets/controllers/one_controller-abcdefg.js",
                "sha256": sha256,
                "functions": [
                    {"functionName": "", "ranges": [{"startOffset": 0, "endOffset": len(source), "count": 1}]},
                    {"functionName": "a", "ranges": [{"startOffset": a, "endOffset": b - 5, "count": a_count}]},
                    {"functionName": "b", "ranges": [{"startOffset": b, "endOffset": len(source) - 2, "count": b_count}]},
                    {
                        "functionName": "this.element.addEventListener.once",
                        "ranges": [{"startOffset": b + 4, "endOffset": b + 8, "count": 0}],
                    },
                ],
            }

        sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
        lib_sha = hashlib.sha256(lib_source.encode("utf-8")).hexdigest()
        lib_script = {
            "url": "https://localhost/assets/lib/uxor-pending-abcdefg.js",
            "sha256": lib_sha,
            "functions": [
                {"functionName": "", "ranges": [{"startOffset": 0, "endOffset": len(lib_source), "count": 1}]},
                {"functionName": "util", "ranges": [{"startOffset": 0, "endOffset": len(lib_source) - 1, "count": 1}]},
            ],
        }
        recordings = [
            {"test": "t1", "status": "passed", "scripts": [script(1, 0, sha256), lib_script]},
            {"test": "t1-failed", "status": "failed", "scripts": [script(1, 1, sha256)]},
            {
                "test": "t2",
                "status": "passed",
                "scripts": [
                    script(0, 0, sha256),
                    {
                        "url": "https://localhost/assets/controllers/own_controller-abcdefg.js",
                        "sha256": sha256,
                        "functions": [],
                    },
                ],
            },
        ]
        result = report(root, recordings)
        self.assertEqual(
            list(result["controllers"].keys()),
            [
                "one/assets/controllers/one_controller.js",
                "shared/assets/lib/uxor-pending.js",
                "two/assets/controllers/two_controller.js",
            ],
        )
        self.assertEqual(result["recordings"], 2)
        self.assertEqual(result["excluded"], 1)
        one = result["controllers"]["one/assets/controllers/one_controller.js"]
        self.assertIs(one["loaded"], True)
        self.assertEqual(one["methods"], {"run": 1, "total": 2})
        self.assertEqual(one["neverRun"], ["b"])
        self.assertGreater(one["lines"]["covered"], 0)
        self.assertLess(one["lines"]["covered"], one["lines"]["total"])
        shared = result["controllers"]["shared/assets/lib/uxor-pending.js"]
        self.assertIs(shared["loaded"], True)
        self.assertEqual(shared["neverRun"], [])
        two = result["controllers"]["two/assets/controllers/two_controller.js"]
        self.assertIs(two["loaded"], False)
        self.assertEqual(two["neverRun"], ["a", "b"])
        self.assertEqual(result["totals"]["neverRun"], 3)

        with self.assertRaisesRegex(
            ValueError,
            r"served script SHA-256 mismatch[\s\S]*one_controller\.js[\s\S]*served another copy",
        ):
            report(root, [{"test": "t", "status": "passed", "scripts": [script(1, 1, "other")]}])

    def test_js_coverage_cli_fails_on_missing_recordings_shards_and_sha256_mismatch(self) -> None:
        empty = self.scratch()
        result = _run_py("js_coverage.py", ["--out", str(empty / "out"), str(empty)])
        self.assertEqual(result.returncode, 2)
        self.assertRegex(result.stderr, r"no JS coverage to report: no recorded test")

        # --shards 3 rejects missing shard 2/3 and empty shard 3/3
        sharded = self.scratch()
        (sharded / "raw/js-coverage-raw-1").mkdir(parents=True)
        (sharded / "raw/js-coverage-raw-3").mkdir(parents=True)
        (sharded / "raw/js-coverage-raw-1/t1-0.json").write_text(
            json.dumps({"test": "t1", "status": "passed", "scripts": []}),
            encoding="utf-8",
        )
        missing_shard = _run_py(
            "js_coverage.py",
            ["--shards", "3", "--out", str(sharded / "out"), str(sharded / "raw")],
        )
        self.assertEqual(missing_shard.returncode, 2)
        self.assertRegex(missing_shard.stderr, r"shard 2/3 missing")
        self.assertRegex(missing_shard.stderr, r"shard 3/3 recorded no tests")
        self.assertFalse((sharded / "out/js-coverage.json").exists())

        # check_shards accepts complete shards 1..3
        (sharded / "raw/js-coverage-raw-2").mkdir(parents=True)
        (sharded / "raw/js-coverage-raw-2/t2-0.json").write_text(
            json.dumps({"test": "t2", "status": "passed", "scripts": []}),
            encoding="utf-8",
        )
        (sharded / "raw/js-coverage-raw-3/t3-0.json").write_text(
            json.dumps({"test": "t3", "status": "passed", "scripts": []}),
            encoding="utf-8",
        )
        self.assertEqual(len(check_shards([sharded / "raw"], 3)), 3)

        # Malformed recordings fail closed in check_shards and CLI without writing output
        for label, payload, expected in (
            ("empty object", {}, r"missing status"),
            ("missing status", {"test": "t", "scripts": []}, r"missing status"),
            ("missing scripts", {"test": "t", "status": "passed"}, r"missing scripts"),
        ):
            with self.subTest(label=label):
                bad = self.scratch()
                (bad / "raw/js-coverage-raw-1").mkdir(parents=True)
                (bad / "raw/js-coverage-raw-1/t-0.json").write_text(json.dumps(payload), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, expected):
                    check_shards([bad / "raw"], 1)
                bad_cli = _run_py("js_coverage.py", ["--shards", "1", "--out", str(bad / "out"), str(bad / "raw")])
                self.assertEqual(bad_cli.returncode, 2)
                self.assertRegex(bad_cli.stderr, expected)
                self.assertFalse((bad / "out/js-coverage.json").exists())

        # SHA-256 mismatch on a real kit controller exits 3 and writes no js-coverage.json
        stale_dir = self.scratch()
        (stale_dir / "t-0.json").write_text(
            json.dumps(
                {
                    "test": "t",
                    "status": "passed",
                    "scripts": [
                        {
                            "url": "https://localhost/assets/controllers/uxor_modal_controller-abcdefg.js",
                            "sha256": "deadbeef",
                            "functions": [],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        mismatch = _run_py("js_coverage.py", ["--out", str(stale_dir / "out"), str(stale_dir)])
        self.assertEqual(mismatch.returncode, 3)
        self.assertRegex(mismatch.stderr, r"SHA-256 mismatch")
        self.assertFalse((stale_dir / "out/js-coverage.json").exists())

    def test_parse_clover_reports_files_relative_to_repo_with_never_run_methods(self) -> None:
        result = parse_clover(_clover(4, 3), "/repo")
        self.assertEqual(
            result["files"]["data-table/src/UXor/DataTable/Filter.php"],
            {
                "classes": ["App\\UXor\\DataTable\\Filter"],
                "lines": {"covered": 3, "total": 4, "pct": 75},
                "methods": {"run": 1, "total": 2},
                "neverRun": ["label"],
            },
        )
        self.assertEqual(result["totals"]["lines"], {"covered": 3, "total": 4, "pct": 75})
        # Half-up rounding parity (25/200 = 12.5%, 1/2000 = 0.05% -> 0.1%, 2/3 = 66.7%)
        self.assertEqual(parse_clover(_clover(2000, 1), "/repo")["totals"]["lines"]["pct"], 0.1)

    def test_php_coverage_cli_fails_without_report_and_on_empty_or_malformed_report(self) -> None:
        directory = self.scratch()
        missing = _run_py("php_coverage.py", ["--out", str(directory), str(directory / "clover.xml")])
        self.assertEqual(missing.returncode, 2)
        self.assertRegex(missing.stderr, r"no coverage driver \(pcov\) loaded")
        (directory / "empty.xml").write_text(_clover(0, 0), encoding="utf-8")
        empty = _run_py("php_coverage.py", ["--out", str(directory), str(directory / "empty.xml")])
        self.assertEqual(empty.returncode, 3)
        self.assertRegex(empty.stderr, r"measured no line")
        (directory / "bad.xml").write_text("<coverage><unclosed>", encoding="utf-8")
        bad = _run_py("php_coverage.py", ["--out", str(directory), str(directory / "bad.xml")])
        self.assertEqual(bad.returncode, 3)
        self.assertRegex(bad.stderr, r"not valid XML")

    def test_php_scope_verifies_psr4_alignment_and_fails_closed(self) -> None:
        if shutil.which("php") is None:
            self.skipTest("PHP CLI is unavailable")
        out = self.scratch()
        real = subprocess.run(
            ["php", str(HERE / "php-scope.php"), "--timeout=45", str(out)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(real.returncode, 0, real.stdout + real.stderr)
        phpunit_xml = (out / "phpunit.xml").read_text(encoding="utf-8")
        infection_json = json.loads((out / "infection.json5").read_text(encoding="utf-8"))
        self.assertEqual(infection_json["timeout"], 45)
        self.assertTrue(any(d.endswith("/markdown-editor/src") for d in infection_json["source"]["directories"]))
        self.assertRegex(phpunit_xml, r"markdown-editor/src")

        fake = self.scratch()
        (fake / "alpha/src/UXor/Alpha").mkdir(parents=True)
        (fake / "beta/src/UXor/Beta").mkdir(parents=True)
        (fake / "test-host/src").mkdir(parents=True)
        (fake / "alpha/manifest.json").write_text("{}", encoding="utf-8")
        (fake / "alpha/src/UXor/Alpha/A.php").write_text("<?php\n", encoding="utf-8")
        (fake / "beta/manifest.json").write_text("{}", encoding="utf-8")
        (fake / "beta/src/UXor/Beta/B.php").write_text("<?php\n", encoding="utf-8")
        (fake / "test-host/phpunit.dist.xml").write_text(
            (REPO_ROOT / "test-host/phpunit.dist.xml").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (fake / "test-host/composer.json").write_text(
            json.dumps({"autoload": {"psr-4": {"App\\": "src/", "App\\UXor\\Alpha\\": "../alpha/src/UXor/Alpha/"}}}),
            encoding="utf-8",
        )
        unmapped = subprocess.run(
            ["php", str(HERE / "php-scope.php"), f"--root={fake}", str(fake / "out")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(unmapped.returncode, 1, unmapped.stdout + unmapped.stderr)
        self.assertRegex(unmapped.stderr, r"autoload\.psr-4 does not cover: beta/src")

        (fake / "test-host/composer.json").write_text(
            json.dumps(
                {
                    "autoload": {
                        "psr-4": {
                            "App\\": "src/",
                            "App\\UXor\\Alpha\\": "../alpha/src/UXor/Alpha/",
                            "App\\UXor\\Beta\\": "../beta/src/UXor/Beta/",
                            "App\\UXor\\Ghost\\": "../ghost/src/UXor/Ghost/",
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        broken = subprocess.run(
            ["php", str(HERE / "php-scope.php"), f"--root={fake}", str(fake / "out2")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(broken.returncode, 1, broken.stdout + broken.stderr)
        self.assertRegex(broken.stderr, r'points to missing directory "\.\./ghost/src/UXor/Ghost/"')

    def test_infection_summarize_and_markdown(self) -> None:
        result = summarize(INFECTION_LOG, "/repo")
        self.assertEqual(result["stats"]["msi"], 33.3)
        self.assertEqual(
            [f"{m['file']}:{m['line']} {m['mutator']} {m['status']}" for m in result["survivors"]],
            ["data-table/src/A.php:12 CastString escaped", "editor/src/B.php:3 Coalesce not covered"],
        )
        self.assertRegex(infection_markdown(result, 1), r"the first 1 of 2; all in survivors\.md")

    def test_infection_cli_errors_and_success(self) -> None:
        directory = self.scratch()
        self.assertEqual(_run_py("infection.py", ["--out", str(directory), str(directory / "infection.json")]).returncode, 2)
        (directory / "bad.json").write_text("{", encoding="utf-8")
        self.assertEqual(_run_py("infection.py", ["--out", str(directory), str(directory / "bad.json")]).returncode, 3)
        (directory / "none.json").write_text(
            json.dumps({"stats": {**INFECTION_LOG["stats"], "totalMutantsCount": 0}}),
            encoding="utf-8",
        )
        none_res = _run_py("infection.py", ["--out", str(directory), str(directory / "none.json")])
        self.assertEqual(none_res.returncode, 3)
        self.assertRegex(none_res.stderr, r"holds no mutant")
        (directory / "ok.json").write_text(json.dumps(INFECTION_LOG), encoding="utf-8")
        self.assertEqual(_run_py("infection.py", ["--out", str(directory), str(directory / "ok.json")]).returncode, 0)

        # Malformed survivor container (dict instead of list), non-finite NaN, boolean counts, and count mismatch fail closed without writing output
        malformed_cases = [
            ("dict-escaped", json.dumps({**INFECTION_LOG, "escaped": {"hidden": 1}}), r"must be a JSON array"),
            ("nan-msi", json.dumps(INFECTION_LOG).replace("33.3", "NaN"), r"non-finite JSON constant"),
            ("bool-total", json.dumps({**INFECTION_LOG, "stats": {**INFECTION_LOG["stats"], "totalMutantsCount": True}}), r"holds no mutant"),
            ("count-mismatch", json.dumps({**INFECTION_LOG, "escaped": []}), r"does not match stats\.escapedCount"),
        ]
        for label, payload, expected in malformed_cases:
            case_dir = self.scratch()
            (case_dir / "log.json").write_text(payload, encoding="utf-8")
            out_dir = case_dir / "out"
            res = _run_py("infection.py", ["--out", str(out_dir), str(case_dir / "log.json")])
            self.assertEqual(res.returncode, 3, f"{label}: {res.stderr}")
            self.assertRegex(res.stderr, expected, label)
            self.assertFalse((out_dir / "infection-summary.json").exists(), label)

    def test_trends_first_run_and_missing_report(self) -> None:
        current = collect(
            {"php": PHP_SAMPLE, "infection": None, "js": _js_sample(50, ["b"])},
            {"ref": "dev", "commit": "abcdef1234", "date": "2026-11-03T04:37:00Z"},
        )
        text = trends_markdown(current, None, "no earlier successful run of this workflow")
        self.assertRegex(text, r"\*\*No previous run\*\* to compare with: no earlier successful run of this workflow")
        self.assertRegex(text, r"\| Infection MSI \| not reported \| — \|")
        self.assertRegex(text, r"\| PHP lines \| 75% \| — \|")

    def test_trends_change_since_previous_and_newly_never_run(self) -> None:
        previous = collect(
            {
                "php": PHP_SAMPLE,
                "infection": {
                    "stats": {"msi": 70, "coveredMsi": 70, "escaped": 5, "notCovered": 0, "total": 20},
                    "byFile": {"a.php": 5},
                },
                "js": _js_sample(60, []),
            },
            {"ref": "dev", "commit": "1111111", "date": "2026-10-03T04:37:00Z"},
        )
        current = collect(
            {
                "php": PHP_SAMPLE,
                "infection": {
                    "stats": {"msi": 75.5, "coveredMsi": 75.5, "escaped": 4, "notCovered": 0, "total": 20},
                    "byFile": {"a.php": 4},
                },
                "js": _js_sample(50, ["b"]),
            },
            {"ref": "dev", "commit": "2222222", "date": "2026-11-03T04:37:00Z"},
        )
        text = trends_markdown(current, previous)
        self.assertRegex(text, r"\| Infection MSI \| 75\.5% \| 70% \| \+5\.5 \|")
        self.assertRegex(text, r"\| JS controller lines \| 50% \| 60% \| -10 \|")
        self.assertRegex(text, r"- `x/assets/controllers/x_controller\.js` `b`")
        self.assertRegex(text, r"- `a\.php` 5 → 4")

    def test_trends_cli_writes_monthly_json(self) -> None:
        directory = self.scratch()
        (directory / "php.json").write_text(json.dumps(PHP_SAMPLE), encoding="utf-8")
        result = _run_py(
            "trends.py",
            [
                "--out",
                str(directory),
                "--php",
                str(directory / "php.json"),
                "--ref",
                "dev",
                "--commit",
                "abc",
                "--previous-note",
                "none yet",
            ],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((directory / "monthly.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["version"], 1)
        self.assertEqual(saved["php"]["lines"]["pct"], 75)
        self.assertIsNone(saved["js"])

    def test_timings_gather_and_markdown(self) -> None:
        runs = [
            (
                "smoke",
                "tests/e2e/counts.spec.ts",
                35,
                "dropdown",
                [
                    {
                        "status": "passed",
                        "annotations": [
                            _timing("dropdown open", ms, 40 + i if i < 4 else None),
                            _timing("dropdown close", 5, None),
                        ],
                    }
                ],
            )
            for i, ms in enumerate([12, 10, 30, 11, 13])
        ]
        runs.append(
            (
                "smoke",
                "tests/e2e/counts.spec.ts",
                35,
                "dropdown",
                [{"status": "failed", "annotations": [_timing("dropdown open", 999, 999)]}],
            )
        )
        steps = gather_timings([_pw_report(runs)])["steps"]
        self.assertEqual(
            steps["dropdown open"],
            {
                "runs": 5,
                "medianMs": 12,
                "p25Ms": 11,
                "p75Ms": 13,
                "spreadMs": 2,
                "minMs": 10,
                "maxMs": 30,
                "inpMedianMs": 41.5,
                "inpSpreadMs": 1.5,
                "inpRuns": 4,
            },
        )
        self.assertIsNone(steps["dropdown close"]["inpMedianMs"])
        text = timings_markdown({"steps": steps})
        self.assertRegex(text, r"\| dropdown open \| 5 \| 12 ms \| 11–13 ms \(2\) \| 10–30 ms \| 41\.5 ms \|")
        self.assertRegex(text, r"\| dropdown close \| 5 \| 5 ms \| 5–5 ms \(0\) \| 5–5 ms \| — \|")

    def test_timings_cli_enforces_repeat_and_step_completeness(self) -> None:
        directory = self.scratch()
        (directory / "results.json").write_text(
            json.dumps(_pw_report([("smoke", "c.spec.ts", 1, "t", [{"status": "passed", "annotations": []}])])),
            encoding="utf-8",
        )
        result = _run_py("timings.py", ["--out", str(directory), str(directory / "results.json")])
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"no timing")

        ok = self.scratch()
        five_clean = [
            (
                "smoke",
                "tests/e2e/counts.spec.ts",
                1,
                "modal",
                [{"status": "passed", "annotations": [_timing("modal open", ms, None)]}],
            )
            for ms in (10, 11, 12, 13, 14)
        ]
        (ok / "results.json").write_text(json.dumps(_pw_report(five_clean)), encoding="utf-8")
        written = _run_py(
            "timings.py",
            ["--repeats", "5", "--expect-steps", "modal open", "--out", str(ok), str(ok / "results.json")],
        )
        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertEqual(json.loads((ok / "timings.json").read_text(encoding="utf-8"))["steps"]["modal open"]["runs"], 5)

        # 4 repeats instead of 5 fails without writing timings.json
        short_dir = self.scratch()
        (short_dir / "results.json").write_text(json.dumps(_pw_report(five_clean[:4])), encoding="utf-8")
        short_run = _run_py(
            "timings.py",
            ["--repeats", "5", "--out", str(short_dir / "out"), str(short_dir / "results.json")],
        )
        self.assertEqual(short_run.returncode, 1)
        self.assertRegex(short_run.stderr, r"expected exactly 5")
        self.assertFalse((short_dir / "out/timings.json").exists())

        # Retried attempt is rejected under --repeats 5
        retried = [
            *five_clean[:4],
            (
                "smoke",
                "tests/e2e/counts.spec.ts",
                1,
                "modal",
                [
                    {"status": "failed", "annotations": []},
                    {"status": "passed", "annotations": [_timing("modal open", 15, None)]},
                ],
            ),
        ]
        retried_problems = validate_completeness([_pw_report(retried)], gather_timings([_pw_report(retried)]), repeats=5)
        self.assertTrue(any(re.search(r"1 retried", p) for p in retried_problems), "\n".join(retried_problems))

        # Missing expected step fails closed
        missing_step = validate_completeness(
            [_pw_report(five_clean)],
            gather_timings([_pw_report(five_clean)]),
            repeats=5,
            expected_steps=["modal open", "modal close"],
        )
        self.assertTrue(
            any(re.search(r'missing expected step "modal close"', p) for p in missing_step),
            "\n".join(missing_step),
        )

        # Non-finite NaN/Infinity or boolean durations fail closed before writing timings.json
        bad_annotations = [
            ("nan-duration", '{"step":"modal open","durationMs":NaN,"inpMs":null}', r"non-finite JSON constant"),
            ("inf-inp", '{"step":"modal open","durationMs":12,"inpMs":Infinity}', r"non-finite JSON constant"),
            ("bool-duration", '{"step":"modal open","durationMs":true,"inpMs":null}', r"invalid durationMs"),
            ("negative-duration", '{"step":"modal open","durationMs":-5,"inpMs":null}', r"invalid durationMs"),
        ]
        for label, desc, expected in bad_annotations:
            bad_dir = self.scratch()
            bad_runs = [
                ("smoke", "tests/e2e/counts.spec.ts", 1, "modal", [{"status": "passed", "annotations": [{"type": "timing", "description": desc}]}]),
                *five_clean[1:],
            ]
            (bad_dir / "results.json").write_text(json.dumps(_pw_report(bad_runs)), encoding="utf-8")
            res = _run_py("timings.py", ["--repeats", "5", "--out", str(bad_dir / "out"), str(bad_dir / "results.json")])
            self.assertEqual(res.returncode, 64, f"{label}: {res.stderr}")
            self.assertRegex(res.stderr, expected, label)
            self.assertFalse((bad_dir / "out/timings.json").exists(), label)

        # Invalid --repeats fails with 64
        self.assertEqual(
            _run_py("timings.py", ["--repeats", "0", "--out", str(ok), str(ok / "results.json")]).returncode,
            64,
        )

    def test_screenshots_classification_parity_and_unexecuted_guard(self) -> None:
        differs = {
            "status": "failed",
            "errors": [
                {
                    "message": "Error: expect(page).toHaveScreenshot(expected) failed\n\n  1203 pixels (ratio 0.01 of all image pixels) are different."
                }
            ],
        }
        size = {
            "status": "failed",
            "errors": [
                {
                    "message": "Error: expect(page).toHaveScreenshot(expected) failed\n\n  Expected an image 800px by 600px, received 800px by 610px."
                }
            ],
        }
        masked_csp = {
            "status": "failed",
            "errors": [
                {
                    "message": "Error: expect(page).toHaveScreenshot(expected) failed\n\n  500 pixels (ratio 0.02 of all image pixels) are different."
                },
                {
                    "message": 'Error: console errors, page errors, CSP violations or failed requests\n\nExpected: []\nReceived: ["csp: style-src blocked inline"]'
                },
            ],
        }
        parity_diff = {
            "status": "failed",
            "errors": [
                {
                    "message": "Error: photo pair\n\n\x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBeLessThanOrEqual\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m)\x1b[22m\n\nExpected: <= 24\nReceived:    48"
                }
            ],
        }
        parity_with_guard = {
            "status": "failed",
            "errors": [
                parity_diff["errors"][0],
                {"message": "Error: console errors, page errors, CSP violations or failed requests"},
            ],
        }
        other = {"status": "timedOut", "errors": [{"message": "Test timeout of 30000ms exceeded."}]}

        result = screenshot_results(
            _pw_report(
                [
                    ("examples-firefox", "alert/tests/alert.spec.ts", 8, "default", [{"status": "passed", "errors": []}]),
                    ("examples-firefox", "badge/tests/badge.spec.ts", 5, "pill", [differs]),
                    ("examples-firefox", "card/tests/card.spec.ts", 3, "image", [size]),
                    ("examples-webkit", "modal/tests/modal.spec.ts", 10, "open", [masked_csp]),
                    ("smoke-firefox", "tests/e2e/forms.spec.ts", 43, "parity light", [parity_diff]),
                    ("smoke-webkit", "tests/e2e/forms.spec.ts", 43, "parity dark", [parity_with_guard]),
                    ("smoke-firefox", "tests/e2e/forms.spec.ts", 40, "timeout", [{"status": "failed", "errors": []}, other]),
                ]
            ),
            "firefox",
            "2/3",
        )
        self.assertEqual(
            result,
            {
                "browser": "firefox",
                "shard": "2/3",
                "tests": {
                    "examples alert/tests/alert.spec.ts › default": {"status": "matches", "ratio": None},
                    "examples badge/tests/badge.spec.ts › pill": {"status": "differs", "ratio": 0.01},
                    "examples card/tests/card.spec.ts › image": {"status": "differs", "ratio": None},
                    "examples modal/tests/modal.spec.ts › open": {"status": "error", "ratio": None},
                    "smoke tests/e2e/forms.spec.ts › parity light": {"status": "differs", "ratio": None},
                    "smoke tests/e2e/forms.spec.ts › parity dark": {"status": "error", "ratio": None},
                    "smoke tests/e2e/forms.spec.ts › timeout": {"status": "error", "ratio": None},
                },
            },
        )

        # Unexecuted test fails closed
        with self.assertRaisesRegex(ValueError, r"1 unexecuted test"):
            screenshot_results(_pw_report([("examples-firefox", "alert/tests/alert.spec.ts", 8, "unrun", [])]), "firefox", "1/3")

        crash_dir = self.scratch()
        (crash_dir / "results.json").write_text(
            json.dumps(_pw_report([("examples-firefox", "alert/tests/alert.spec.ts", 8, "unrun", [])])),
            encoding="utf-8",
        )
        cli = _run_py(
            "screenshots.py",
            ["--browser", "firefox", "--shard", "1/3", "--out", str(crash_dir), str(crash_dir / "results.json")],
        )
        self.assertEqual(cli.returncode, 1)
        self.assertRegex(cli.stderr, r"unexecuted test")
        self.assertFalse((crash_dir / "screenshots-firefox-1.json").exists())

        # Top-level Playwright report.errors fails closed without writing a shard file
        with self.assertRaisesRegex(ValueError, r"1 top-level error: Global setup crashed"):
            screenshot_results(
                _pw_report(
                    [("examples-firefox", "alert/tests/alert.spec.ts", 8, "ok", [{"status": "passed", "errors": []}])],
                    [{"message": "Global setup crashed"}],
                ),
                "firefox",
                "1/3",
            )
        top_err_dir = self.scratch()
        (top_err_dir / "results.json").write_text(
            json.dumps(
                _pw_report(
                    [("examples-firefox", "alert/tests/alert.spec.ts", 8, "ok", [{"status": "passed", "errors": []}])],
                    [{"message": "Browser server disconnected"}],
                )
            ),
            encoding="utf-8",
        )
        top_err_cli = _run_py(
            "screenshots.py",
            ["--browser", "firefox", "--shard", "1/3", "--out", str(top_err_dir), str(top_err_dir / "results.json")],
        )
        self.assertEqual(top_err_cli.returncode, 1)
        self.assertRegex(top_err_cli.stderr, r"top-level error: Browser server disconnected")
        self.assertFalse((top_err_dir / "screenshots-firefox-1.json").exists())

        # Pixel diff alone stays report-only (exit 0); non-comparison error writes diagnostics and exits 2
        diff_only_dir = self.scratch()
        (diff_only_dir / "results.json").write_text(
            json.dumps(_pw_report([("examples-firefox", "badge/tests/badge.spec.ts", 5, "pill", [differs])])),
            encoding="utf-8",
        )
        diff_only_cli = _run_py(
            "screenshots.py",
            ["--browser", "firefox", "--shard", "1/3", "--out", str(diff_only_dir), str(diff_only_dir / "results.json")],
        )
        self.assertEqual(diff_only_cli.returncode, 0, diff_only_cli.stderr)
        self.assertTrue((diff_only_dir / "screenshots-firefox-1.json").exists())

        csp_dir = self.scratch()
        (csp_dir / "results.json").write_text(
            json.dumps(_pw_report([("examples-webkit", "modal/tests/modal.spec.ts", 10, "open", [masked_csp])])),
            encoding="utf-8",
        )
        csp_cli = _run_py(
            "screenshots.py",
            ["--browser", "webkit", "--shard", "1/3", "--out", str(csp_dir), str(csp_dir / "results.json")],
        )
        self.assertEqual(csp_cli.returncode, 2)
        self.assertRegex(csp_cli.stderr, r"1 non-comparison failure.*examples modal/tests/modal\.spec\.ts")
        self.assertTrue((csp_dir / "screenshots-webkit-1.json").exists())

    def test_screenshots_merge_strictly_validates_shards(self) -> None:
        def shard(browser: str, n: int, tests: dict, total: int = 2) -> dict:
            return {"browser": browser, "shard": f"{n}/{total}", "tests": tests}

        a = shard("webkit", 1, {"examples a › x": {"status": "matches", "ratio": None}})
        b = shard("webkit", 2, {"examples b › y": {"status": "differs", "ratio": 0.2}})
        c = shard("firefox", 1, {"examples a › x": {"status": "differs", "ratio": 0.05}})
        d = shard("firefox", 2, {})
        self.assertEqual(
            merge_screenshots([a, b, c, d], ["firefox", "webkit"], 2),
            {
                "firefox": {"examples a › x": {"status": "differs", "ratio": 0.05}},
                "webkit": {
                    "examples a › x": {"status": "matches", "ratio": None},
                    "examples b › y": {"status": "differs", "ratio": 0.2},
                },
            },
        )
        with self.assertRaisesRegex(ValueError, r"firefox: shard 2/2 missing"):
            merge_screenshots([a, b, c], ["firefox", "webkit"], 2)
        with self.assertRaisesRegex(ValueError, r"firefox: no shard"):
            merge_screenshots([a, b], ["firefox", "webkit"], 2)
        with self.assertRaisesRegex(ValueError, r"declares total 1, expected 3"):
            merge_screenshots([shard("webkit", 1, {"examples a › x": {"status": "matches", "ratio": None}}, 1)], ["webkit"], 3)
        with self.assertRaisesRegex(ValueError, r"declares total 3, expected 2"):
            merge_screenshots([a, shard("webkit", 2, {"examples b › y": {"status": "matches", "ratio": None}}, 3)], ["webkit"], 2)
        with self.assertRaisesRegex(ValueError, r"malformed shard declaration"):
            merge_screenshots([{"browser": "webkit", "shard": None, "tests": {}}], ["webkit"], 2)
        with self.assertRaisesRegex(ValueError, r"webkit: duplicate shard 1/2"):
            merge_screenshots([a, a, b], ["webkit"], 2)
        with self.assertRaisesRegex(ValueError, r'webkit: duplicate test key "examples a › x"'):
            merge_screenshots([a, shard("webkit", 2, {"examples a › x": {"status": "differs", "ratio": 0.1}})], ["webkit"], 2)

    def test_screenshots_merge_cli_requires_shards_and_exits_2_on_errors(self) -> None:
        directory = self.scratch()
        (directory / "a.json").write_text(json.dumps({"browser": "webkit", "shard": "1/2", "tests": {}}), encoding="utf-8")
        self.assertEqual(
            _run_py("screenshots.py", ["--merge", "--browsers", "webkit", "--out", str(directory), str(directory / "a.json")]).returncode,
            64,
        )

        result = _run_py(
            "screenshots.py",
            ["--merge", "--browsers", "webkit", "--shards", "2", "--out", str(directory), str(directory / "a.json")],
        )
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, r"webkit: shard 2/2 missing")
        self.assertFalse((directory / "screenshots.json").exists())

        err_dir = self.scratch()
        (err_dir / "w1.json").write_text(
            json.dumps({"browser": "webkit", "shard": "1/2", "tests": {"examples a › x": {"status": "matches", "ratio": None}}}),
            encoding="utf-8",
        )
        (err_dir / "w2.json").write_text(
            json.dumps({"browser": "webkit", "shard": "2/2", "tests": {"examples b › y": {"status": "error", "ratio": None}}}),
            encoding="utf-8",
        )
        err_merge = _run_py(
            "screenshots.py",
            [
                "--merge",
                "--browsers",
                "webkit",
                "--shards",
                "2",
                "--out",
                str(err_dir / "out"),
                str(err_dir / "w1.json"),
                str(err_dir / "w2.json"),
            ],
        )
        self.assertEqual(err_merge.returncode, 2)
        self.assertRegex(err_merge.stderr, r"1 non-comparison failure across merged shards: webkit examples b › y")
        self.assertTrue((err_dir / "out/screenshots.json").exists())
        self.assertTrue((err_dir / "out/screenshots.md").exists())

    def test_trends_timings_screenshots_and_error_transitions(self) -> None:
        def steps(open_ms: int, inp_ms: int) -> dict:
            return {
                "modal open": {
                    "runs": 5,
                    "medianMs": open_ms,
                    "p25Ms": open_ms,
                    "p75Ms": open_ms,
                    "spreadMs": 0,
                    "minMs": open_ms,
                    "maxMs": open_ms,
                    "inpMedianMs": inp_ms,
                    "inpRuns": 5,
                }
            }

        def shots(pill: dict, card: dict) -> dict:
            return {
                "firefox": {
                    "examples badge:5 › pill": pill,
                    "examples card:3 › image": card,
                    "examples alert:8 › default": {"status": "matches", "ratio": None},
                }
            }

        previous = collect(
            {
                "timings": {"steps": steps(10, 40)},
                "screenshots": shots({"status": "matches", "ratio": None}, {"status": "differs", "ratio": 0.02}),
            },
            {"ref": "dev", "commit": "1111111"},
        )
        current = collect(
            {
                "timings": {"steps": steps(14, 38)},
                "screenshots": shots({"status": "differs", "ratio": 0.01}, {"status": "differs", "ratio": 0.05}),
            },
            {"ref": "dev", "commit": "2222222"},
        )
        text = trends_markdown(current, previous)
        self.assertRegex(text, r"\| Firefox screenshots differing from the Chromium baselines \| 2/3 \| 1/3 \| \+1 \|")
        self.assertRegex(text, r"\| Firefox screenshot errors \(failed other than by a difference\) \| 0/3 \| 0/3 \| = \|")
        self.assertRegex(text, r"\| WebKit screenshots differing from the Chromium baselines \| not reported \| not reported \| +\|")
        self.assertRegex(text, r"\| WebKit screenshot errors \(failed other than by a difference\) \| not reported \| not reported \| +\|")
        self.assertRegex(text, r"\| modal open \| 14 ms \| 10 ms \| \+4 \| 38 ms \| 40 ms \|")
        self.assertRegex(text, r"\*\*Screenshots that differ now and matched last time:\*\* \n- firefox `examples badge:5 › pill` \(ratio 0\.01\)")
        self.assertRegex(text, r"\*\*Screenshots whose difference changed:\*\* \n- firefox `examples card:3 › image` 0\.02 → 0\.05")

        changes = screenshot_changes(
            {
                "webkit": {
                    "a": {"status": "error", "ratio": None},
                    "b": {"status": "error", "ratio": None},
                    "c": {"status": "matches", "ratio": None},
                    "d": {"status": "differs", "ratio": 0.04},
                    "e": {"status": "error", "ratio": None},
                }
            },
            {
                "webkit": {
                    "a": {"status": "differs", "ratio": 0.02},
                    "b": {"status": "matches", "ratio": None},
                    "c": {"status": "error", "ratio": None},
                    "d": {"status": "error", "ratio": None},
                }
            },
        )
        self.assertEqual(
            changes["newlyErrored"],
            ["webkit `a` (differs → error)", "webkit `b` (matches → error)", "webkit `e` (new → error)"],
        )
        self.assertEqual(
            changes["recovered"],
            ["webkit `c` (error → matches)", "webkit `d` (error → differs, ratio 0.04)"],
        )
        err_prev = collect(
            {"screenshots": {"webkit": {"a": {"status": "differs", "ratio": 0.02}, "c": {"status": "error", "ratio": None}}}},
            {"ref": "dev", "commit": "1111111"},
        )
        err_now = collect(
            {"screenshots": {"webkit": {"a": {"status": "error", "ratio": None}, "c": {"status": "error", "ratio": None}}}},
            {"ref": "dev", "commit": "2222222"},
        )
        err_md = trends_markdown(err_now, err_prev)
        self.assertRegex(err_md, r"\| WebKit screenshots differing from the Chromium baselines \| 0/2 \| 1/2 \| -1 \|")
        self.assertRegex(err_md, r"\| WebKit screenshot errors \(failed other than by a difference\) \| 2/2 \| 1/2 \| \+1 \|")
        self.assertRegex(err_md, r"\*\*Screenshots that error now \(failed other than by a difference\):\*\* \n- webkit `a` \(differs → error\)")

        partial = collect({"php": PHP_SAMPLE}, {"ref": "dev", "commit": "0000000"})
        self.assertRegex(trends_markdown(current, partial), r"\| modal open \| 14 ms \| — \| +\|")

    def test_monthly_workflow_invariants_and_previous_baseline_query(self) -> None:
        monthly = (REPO_ROOT / ".github/workflows/monthly.yml").read_text(encoding="utf-8")
        self.assertRegex(monthly, r"--with-uncovered")
        self.assertRegex(monthly, r"merge-multiple:\s*false[\s\S]*js_coverage\.py --shards 6")
        self.assertRegex(monthly, r"format\('\{0\}/6',\s*matrix\.shard\)")
        self.assertRegex(monthly, r"timings\.py --repeats 5")
        self.assertRegex(monthly, r"counts\.spec\.ts --project=smoke --repeat-each=5 --workers=1 --retries=0")
        self.assertRegex(monthly, r"PW_DIRECT_NETWORK:\s*'1'")
        self.assertRegex(monthly, r"tools/ci/shard_plan\.py")

        php_start = monthly.index("\n    php:\n")
        browsers_start = monthly.index("\n    browsers:\n")
        report_start = monthly.index("\n    report:\n")
        php_job = monthly[php_start:browsers_start]
        report_job = monthly[report_start:]
        self.assertNotRegex(php_job, r"actions/setup-node", "php job needs no Node.js setup")
        self.assertNotRegex(report_job, r"actions/setup-node", "report job needs no Node.js setup")
        self.assertNotRegex(report_job, r"continue-on-error:\s*true")
        self.assertNotRegex(report_job, r"no screenshot report[\s\S]{0,120}exit 0")
        self.assertRegex(report_job, r"screenshots\.py --merge --browsers firefox,webkit --shards 6")
        self.assertTrue(
            0 < report_job.index("id: previous") < report_job.index("uses: actions/checkout@"),
            "report fetches previous baseline with GH_TOKEN before actions/checkout or running candidate code",
        )
        self.assertRegex(
            report_job,
            r"if:\s*\$\{\{\s*success\(\) && needs\.php\.result == 'success' && needs\.browsers\.result == 'success'\s*\}\}[\s\S]{0,140}name:\s*monthly-trends",
        )

        # Execute the actual "The previous run's numbers" shell block with a stub gh CLI
        prev_step = step_in(monthly, "report", "previous")
        self.assertIsNotNone(prev_step)
        self.assertTrue(prev_step["run"])
        fx = self.scratch()
        bin_dir = fx / "bin"
        temp_dir = fx / "temp"
        bin_dir.mkdir()
        temp_dir.mkdir()
        gh_log = fx / "gh.log"
        out_file = temp_dir / "github-output"
        out_file.write_text("", encoding="utf-8")
        gh_stub = bin_dir / "gh"
        gh_stub.write_text(
            f"""#!/usr/bin/env bash
printf '%s\\n' "$*" >> "{gh_log}"
if [ "$1" = api ]; then
    printf '%s\\n' 102 101
    exit 0
fi
if [ "$1" = run ] && [ "$2" = download ]; then
    id=$3
    dir=""
    while [ $# -gt 0 ]; do
        if [ "$1" = --dir ]; then dir=$2; shift; fi
        shift
    done
    if [ "$id" = 102 ]; then
        exit 1
    fi
    mkdir -p "$dir"
    printf '{{"ref":"dev","version":1}}\\n' > "$dir/monthly.json"
    exit 0
fi
exit 1
""",
            encoding="utf-8",
        )
        gh_stub.chmod(0o755)
        res = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", prev_step["run"]],
            cwd=fx,
            capture_output=True,
            text=True,
            env={
                "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
                "RUNNER_TEMP": str(temp_dir),
                "GITHUB_OUTPUT": str(out_file),
                "REPO": "example/project",
                "RUN_ID": "200",
                "REF": "dev",
            },
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        calls = gh_log.read_text(encoding="utf-8")
        self.assertRegex(
            calls,
            r"api --paginate -X GET repos/example/project/actions/workflows/monthly\.yml/runs -f branch=dev -f event=workflow_dispatch -f status=success -f per_page=100",
        )
        self.assertRegex(calls, r'select\(\.id != 200 and \.event != "schedule"\)')
        outputs = out_file.read_text(encoding="utf-8")
        self.assertRegex(outputs, r"file=.*/previous/101/monthly\.json")


if __name__ == "__main__":
    unittest.main()
