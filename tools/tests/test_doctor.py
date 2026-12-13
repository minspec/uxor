"""Unit and CLI tests for ./tools/doctor and tools/lib/doctor.py.

Run: python3 -B -m unittest tools/tests/test_doctor.py
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import io
import os
from pathlib import Path
import stat
import subprocess
import unittest

from tools.lib.doctor import (
    TRACKS,
    CommandResult,
    HttpProbeResult,
    ProbeContext,
    _default_probe_http,
    format_human_report,
    main,
    run_doctor,
)
from tools.lib.kit import REPO_ROOT, loads_strict_json, read_utf8

DOCTOR_SCRIPT = REPO_ROOT / "tools" / "doctor"


def _make_context(
    *,
    present_bins: set[str] | None = None,
    cmd_results: Mapping[tuple[str, ...], CommandResult] | None = None,
    existing_files: set[str] | None = None,
    http_results: Mapping[str, HttpProbeResult] | None = None,
    env: Mapping[str, str] | None = None,
    python_version: tuple[int, int, int] = (3, 12, 3),
    file_texts: Mapping[str, str] | None = None,
) -> ProbeContext:
    root = Path("/virtual-repo")
    bins = set(present_bins) if present_bins is not None else {
        "php",
        "composer",
        "docker",
        "node",
        "jq",
        "shellcheck",
        "actionlint",
        "mago",
        "serena",
        "uvx",
    }
    defaults: dict[tuple[str, ...], CommandResult] = {
        ("php", "-r", "echo PHP_VERSION;"): CommandResult(0, "8.4.27"),
        ("php", "-m"): CommandResult(0, "[PHP Modules]\nctype\ndom\niconv\nintl\nmbstring\n"),
        ("composer", "--version", "--no-ansi"): CommandResult(0, "Composer version 2.10.3 2026-01-01"),
        ("docker", "info", "--format", "{{.ServerVersion}}"): CommandResult(0, "29.7.2\n"),
        ("docker", "compose", "version", "--short"): CommandResult(0, "5.4.0\n"),
        ("node", "--version"): CommandResult(0, "v26.1.0\n"),
        ("jq", "--version"): CommandResult(0, "jq-1.7\n"),
        ("shellcheck", "--version"): CommandResult(0, "ShellCheck - shell script analysis tool\nversion: 0.9.0\n"),
        ("actionlint", "--version"): CommandResult(0, "1.7.7\n"),
        ("mago", "--version"): CommandResult(0, "mago 1.61.0\n"),
    }
    if cmd_results:
        defaults.update(cmd_results)

    files = set(existing_files) if existing_files is not None else {
        "website/vendor/autoload.php",
        "test-host/vendor/autoload.php",
        "test-host/var/tailwind/toolkit-fixtures.built.css",
        "tools/ci/phpstan/vendor/bin/phpstan",
        "node_modules/@playwright/test/package.json",
    }
    texts = dict(file_texts) if file_texts is not None else {"mago.toml": 'version = "1.61.0"\n'}
    http_map = dict(http_results) if http_results is not None else {
        "https://localhost/lab/autocomplete": HttpProbeResult(ok=True, status=200),
    }

    def _which(name: str) -> str | None:
        return f"/usr/bin/{name}" if name in bins else None

    def _run_cmd(argv: Sequence[str], _timeout: float = 5.0) -> CommandResult:
        key = tuple(argv)
        if key in defaults:
            return defaults[key]
        return CommandResult(127, stderr=f"unexpected command: {argv}")

    def _is_file(path: Path) -> bool:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            return False
        return rel in files

    def _glob_files(directory: Path, pattern: str) -> list[Path]:
        if pattern == "*.built.css":
            return [
                root / rel
                for rel in sorted(files)
                if rel.startswith("test-host/var/tailwind/") and rel.endswith(".built.css")
            ]
        return []

    def _read_text(path: Path) -> str | None:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            return None
        return texts.get(rel)

    def _probe_http(url: str, _timeout: float = 2.0) -> HttpProbeResult:
        return http_map.get(url, HttpProbeResult(ok=False, error="connection refused"))

    return ProbeContext(
        repo_root=root,
        env=dict(env or {}),
        python_version=python_version,
        which=_which,
        run_cmd=_run_cmd,
        probe_http=_probe_http,
        is_file=_is_file,
        glob_files=_glob_files,
        read_text=_read_text,
    )


class DoctorTest(unittest.TestCase):
    def test_entrypoint_is_executable_with_isolated_python_shebang(self) -> None:
        first_line = read_utf8(DOCTOR_SCRIPT).split("\n", 1)[0]
        self.assertEqual(first_line, "#!/usr/bin/env -S python3 -I -S -B")
        mode = DOCTOR_SCRIPT.stat().st_mode
        self.assertTrue(bool(mode & stat.S_IXUSR), "tools/doctor must be executable")

    def test_help_and_invalid_cli_arguments(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["--help"], stdout=out, stderr=err), 0)
        self.assertIn("Usage: tools/doctor", out.getvalue())
        self.assertEqual(err.getvalue(), "")

        for bad_args, expected_err in (
            (["--unknown"], "Unknown option: --unknown"),
            (["--for"], "Missing value for --for"),
            (["--for=invalid"], "Invalid --for track 'invalid'"),
        ):
            out, err = io.StringIO(), io.StringIO()
            code = main(bad_args, stdout=out, stderr=err)
            self.assertEqual(code, 64, f"{bad_args} should exit 64")
            self.assertEqual(out.getvalue(), "")
            self.assertIn(expected_err, err.getvalue())

    def test_json_contract_and_all_tracks_pass_when_healthy(self) -> None:
        ctx = _make_context()
        required_keys = {"id", "label", "status", "required", "detail", "fix"}
        for track in TRACKS:
            out, err = io.StringIO(), io.StringIO()
            code = main([f"--for={track}", "--json"], ctx=ctx, stdout=out, stderr=err)
            self.assertEqual(code, 0, f"track={track} should exit 0")
            self.assertEqual(err.getvalue(), "")
            data = loads_strict_json(out.getvalue())
            self.assertEqual(set(data.keys()), {"ok", "track", "checks"})
            self.assertTrue(data["ok"])
            self.assertEqual(data["track"], track)
            self.assertIsInstance(data["checks"], list)
            for item in data["checks"]:
                self.assertEqual(set(item.keys()), required_keys)
                self.assertIn(item["status"], ("ok", "missing", "warn"))
                self.assertIsInstance(item["required"], bool)
                self.assertIsInstance(item["detail"], str)
                if item["status"] == "ok":
                    self.assertIsNone(item["fix"])

    def test_docs_track_checks_and_missing_website_vendor_fails(self) -> None:
        ctx = _make_context(existing_files=set())
        report = run_doctor("docs", ctx=ctx)
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertIn("python", by_id)
        self.assertIn("php", by_id)
        self.assertIn("php-extensions", by_id)
        self.assertIn("composer", by_id)
        self.assertIn("website-vendor", by_id)
        self.assertNotIn("test-host-vendor", by_id)
        self.assertNotIn("docker", by_id)
        self.assertNotIn("node", by_id)
        self.assertFalse(report["ok"])
        self.assertEqual(by_id["website-vendor"]["status"], "missing")
        self.assertEqual(by_id["website-vendor"]["fix"], "./tools/dev bootstrap --for=docs")

    def test_recipe_track_treats_tailwind_and_phpstan_as_optional_warnings(self) -> None:
        ctx = _make_context(
            existing_files={"website/vendor/autoload.php", "test-host/vendor/autoload.php"},
        )
        out, err = io.StringIO(), io.StringIO()
        code = main(["--for=recipe", "--json"], ctx=ctx, stdout=out, stderr=err)
        self.assertEqual(code, 0, "optional recipe warnings must not fail exit code")
        data = loads_strict_json(out.getvalue())
        self.assertTrue(data["ok"])
        by_id = {item["id"]: item for item in data["checks"]}
        self.assertEqual(by_id["tailwind-build"]["status"], "warn")
        self.assertFalse(by_id["tailwind-build"]["required"])
        self.assertIn("tailwind:build", by_id["tailwind-build"]["fix"])
        self.assertEqual(by_id["phpstan-vendor"]["status"], "warn")
        self.assertFalse(by_id["phpstan-vendor"]["required"])

    def test_php_track_requires_phpstan_vendor_and_php_84_with_extensions(self) -> None:
        # Missing phpstan fails php track.
        no_phpstan = _make_context(
            existing_files={"website/vendor/autoload.php", "test-host/vendor/autoload.php"},
        )
        report = run_doctor("php", ctx=no_phpstan)
        self.assertFalse(report["ok"])
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertEqual(by_id["phpstan-vendor"]["status"], "missing")
        self.assertTrue(by_id["phpstan-vendor"]["required"])

        # PHP 8.3 fails version check; missing intl fails php-extensions.
        old_php = _make_context(
            cmd_results={
                ("php", "-r", "echo PHP_VERSION;"): CommandResult(0, "8.3.14"),
                ("php", "-m"): CommandResult(0, "ctype\ndom\niconv\nmbstring\n"),
            }
        )
        report_old = run_doctor("php", ctx=old_php)
        self.assertFalse(report_old["ok"])
        old_by_id = {item["id"]: item for item in report_old["checks"]}
        self.assertEqual(old_by_id["php"]["status"], "missing")
        self.assertIn("8.3.14", old_by_id["php"]["detail"])
        self.assertEqual(old_by_id["php-extensions"]["status"], "missing")
        self.assertIn("intl", old_by_id["php-extensions"]["detail"])

    def test_e2e_track_validates_docker_node26_node_modules_and_test_host_reachability(self) -> None:
        # Node 24 fails e2e track; unreachable default test host is warn (not failing).
        ctx_old_node = _make_context(
            cmd_results={("node", "--version"): CommandResult(0, "v24.21.0\n")},
            http_results={},
        )
        report = run_doctor("e2e", ctx=ctx_old_node)
        self.assertFalse(report["ok"])
        by_id = {item["id"]: item for item in report["checks"]}
        self.assertEqual(by_id["node"]["status"], "missing")
        self.assertIn("requires Node 26+", by_id["node"]["detail"])
        self.assertEqual(by_id["test-host-reachable"]["status"], "warn")
        self.assertFalse(by_id["test-host-reachable"]["required"])

        # Explicit TEST_HOST_URL unreachable fails e2e track.
        ctx_explicit_dead = _make_context(
            env={"TEST_HOST_URL": "http://127.0.0.1:8080"},
            http_results={},
        )
        report_dead = run_doctor("e2e", ctx=ctx_explicit_dead)
        self.assertFalse(report_dead["ok"])
        dead_by_id = {item["id"]: item for item in report_dead["checks"]}
        self.assertEqual(dead_by_id["test-host-reachable"]["status"], "missing")
        self.assertTrue(dead_by_id["test-host-reachable"]["required"])

        # Explicit TEST_HOST_URL reachable passes.
        ctx_explicit_ok = _make_context(
            env={"TEST_HOST_URL": "http://127.0.0.1:8080"},
            http_results={"http://127.0.0.1:8080/lab/autocomplete": HttpProbeResult(ok=True, status=200)},
        )
        report_ok = run_doctor("e2e", ctx=ctx_explicit_ok)
        self.assertTrue(report_ok["ok"])
        ok_by_id = {item["id"]: item for item in report_ok["checks"]}
        self.assertEqual(ok_by_id["test-host-reachable"]["status"], "ok")

        # Docker daemon unreachable fails e2e track.
        ctx_docker_down = _make_context(
            cmd_results={
                ("docker", "info", "--format", "{{.ServerVersion}}"): CommandResult(1, stderr="Cannot connect to daemon"),
            },
        )
        report_down = run_doctor("e2e", ctx=ctx_docker_down)
        self.assertFalse(report_down["ok"])
        down_by_id = {item["id"]: item for item in report_down["checks"]}
        self.assertEqual(down_by_id["docker"]["status"], "missing")

    def test_test_host_url_rejects_userinfo_and_redacts_query_and_fragment_on_ok_and_error_paths(self) -> None:
        # 1. URLs containing userinfo (user:pass@host or user@host) are rejected without probing or echoing secrets.
        for bad_url, secrets in (
            ("http://alice:hunter2@127.0.0.1:8080", ("alice", "hunter2")),
            ("https://bob@localhost:8443/app?token=topsecret#fragsecret", ("bob", "topsecret", "fragsecret")),
            ("ftp://carol:s3cr3t@127.0.0.1:8080?key=k1#f1", ("carol", "s3cr3t", "k1", "f1")),
        ):
            probed: list[str] = []
            ctx = _make_context(env={"TEST_HOST_URL": bad_url})
            ctx.probe_http = lambda url, _t=2.0: (probed.append(url), HttpProbeResult(ok=True, status=200))[1]
            out, err = io.StringIO(), io.StringIO()
            code = main(["--for=e2e", "--json"], ctx=ctx, stdout=out, stderr=err)
            self.assertEqual(code, 1, f"{bad_url} must fail doctor")
            self.assertEqual(probed, [], f"doctor must not probe invalid/userinfo URL {bad_url}")
            json_text = out.getvalue()
            report = loads_strict_json(json_text)
            human_text = format_human_report(report)
            self.assertFalse(report["ok"])
            item = next(c for c in report["checks"] if c["id"] == "test-host-reachable")
            self.assertEqual(item["status"], "missing")
            self.assertTrue(item["required"])
            for secret in secrets:
                self.assertNotIn(secret, json_text, f"secret {secret!r} leaked in JSON output for {bad_url}")
                self.assertNotIn(secret, human_text, f"secret {secret!r} leaked in human output for {bad_url}")

            # _default_probe_http also rejects userinfo / invalid schemes without echoing secrets.
            direct = _default_probe_http(bad_url)
            self.assertFalse(direct.ok)
            for secret in secrets:
                self.assertNotIn(secret, direct.error)

        # 2. Query strings and fragments are stripped before probing and reporting on BOTH ok and unreachable paths.
        probed_ok: list[str] = []
        ctx_query_ok = _make_context(
            env={"TEST_HOST_URL": "http://127.0.0.1:8080/preview?token=secret-token-123#secret-frag-456"},
        )
        ctx_query_ok.probe_http = lambda url, _t=2.0: (probed_ok.append(url), HttpProbeResult(ok=True, status=200))[1]
        ok_out = io.StringIO()
        self.assertEqual(main(["--for=e2e", "--json"], ctx=ctx_query_ok, stdout=ok_out, stderr=io.StringIO()), 0)
        self.assertEqual(probed_ok, ["http://127.0.0.1:8080/preview/lab/autocomplete"])
        ok_json = ok_out.getvalue()
        ok_report = loads_strict_json(ok_json)
        ok_item = next(c for c in ok_report["checks"] if c["id"] == "test-host-reachable")
        self.assertEqual(ok_item["status"], "ok")
        self.assertIn("http://127.0.0.1:8080/preview", ok_item["detail"])
        self.assertNotIn("secret-token-123", ok_json)
        self.assertNotIn("secret-frag-456", ok_json)
        self.assertNotIn("?", ok_item["detail"])
        self.assertNotIn("#", ok_item["detail"])

        probed_err: list[str] = []
        ctx_query_err = _make_context(
            env={"TEST_HOST_URL": "http://127.0.0.1:8080?token=secret-token-789#secret-frag-999"},
        )
        ctx_query_err.probe_http = lambda url, _t=2.0: (
            probed_err.append(url),
            HttpProbeResult(ok=False, error="connection refused"),
        )[1]
        err_out = io.StringIO()
        self.assertEqual(main(["--for=e2e", "--json"], ctx=ctx_query_err, stdout=err_out, stderr=io.StringIO()), 1)
        self.assertEqual(probed_err, ["http://127.0.0.1:8080/lab/autocomplete"])
        err_json = err_out.getvalue()
        err_report = loads_strict_json(err_json)
        err_item = next(c for c in err_report["checks"] if c["id"] == "test-host-reachable")
        self.assertEqual(err_item["status"], "missing")
        self.assertIn("http://127.0.0.1:8080", err_item["detail"])
        self.assertNotIn("secret-token-789", err_json)
        self.assertNotIn("secret-frag-999", err_json)
        self.assertNotIn("?", err_item["detail"])
        self.assertNotIn("#", err_item["detail"])

    def test_optional_contributor_tools_never_fail_exit_code(self) -> None:
        ctx = _make_context(
            present_bins={"php", "composer", "docker", "node"},
            existing_files={
                "website/vendor/autoload.php",
                "test-host/vendor/autoload.php",
                "test-host/var/tailwind/toolkit-fixtures.built.css",
                "tools/ci/phpstan/vendor/bin/phpstan",
                "node_modules/@playwright/test/package.json",
                ".serena/project.yml",
                ".codex/config.toml",
                ".cursor/mcp.json",
                ".agents/plugins/uxor-local/mcp_config.json",
            },
        )
        out, err = io.StringIO(), io.StringIO()
        code = main(["--for=all", "--json"], ctx=ctx, stdout=out, stderr=err)
        self.assertEqual(code, 0)
        data = loads_strict_json(out.getvalue())
        self.assertTrue(data["ok"])
        by_id = {item["id"]: item for item in data["checks"]}
        for opt_id in ("jq", "shellcheck", "actionlint", "mago", "serena"):
            self.assertFalse(by_id[opt_id]["required"], f"{opt_id} must be optional")
            self.assertEqual(by_id[opt_id]["status"], "warn")
            self.assertIsNotNone(by_id[opt_id]["fix"])
        self.assertIn("1.61.0", by_id["mago"]["detail"])
        for expected_cfg in (
            ".serena/project.yml",
            ".codex/config.toml",
            ".cursor/mcp.json",
            ".agents/plugins/uxor-local/mcp_config.json",
        ):
            self.assertIn(expected_cfg, by_id["serena"]["detail"])

    def test_human_output_lists_fixes_only_for_missing_and_warn_items(self) -> None:
        # Healthy env -> zero Suggested fixes section.
        healthy_text = format_human_report(run_doctor("docs", ctx=_make_context()))
        self.assertIn("Required checks", healthy_text)
        self.assertIn("Optional checks", healthy_text)
        self.assertNotIn("Suggested fixes", healthy_text)
        self.assertIn('Result: all required checks passed for track "docs".', healthy_text)

        # Missing website/vendor and actionlint -> Suggested fixes lists only those two.
        partial_ctx = _make_context(
            present_bins={"php", "composer", "jq", "shellcheck", "mago", "serena", "uvx"},
            existing_files=set(),
        )
        partial_text = format_human_report(run_doctor("docs", ctx=partial_ctx))
        self.assertIn("Suggested fixes", partial_text)
        self.assertIn("[MISSING] website/vendor:", partial_text)
        self.assertIn("./tools/dev bootstrap --for=docs", partial_text)
        self.assertIn("[WARN] actionlint:", partial_text)
        self.assertNotIn("[OK]", partial_text)
        self.assertNotIn("Python 3:", partial_text)

        # Missing multiple php-track deps collapses overlapping bootstrap hints to one track command and omits website/vendor.
        php_report = run_doctor("php", ctx=partial_ctx)
        php_ids = {item["id"] for item in php_report["checks"]}
        self.assertNotIn("website-vendor", php_ids)
        php_text = format_human_report(php_report)
        self.assertIn("[MISSING] test-host/vendor, tools/ci/phpstan/vendor:", php_text)
        self.assertEqual(php_text.count("./tools/dev bootstrap --for="), 1)
        self.assertIn("./tools/dev bootstrap --for=php", php_text)

    def test_subprocess_entrypoint_emits_valid_json_in_isolated_mode(self) -> None:
        env = {**os.environ, "PYTHONPATH": "/nonexistent-poison-dir"}
        proc = subprocess.run(
            [str(DOCTOR_SCRIPT), "--for=docs", "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        self.assertEqual(proc.stderr, "")
        parsed = loads_strict_json(proc.stdout)
        self.assertEqual(parsed["track"], "docs")
        self.assertIsInstance(parsed["ok"], bool)
        self.assertIsInstance(parsed["checks"], list)


if __name__ == "__main__":
    unittest.main()
