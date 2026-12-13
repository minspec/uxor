"""The cases of tools/ci/wait_for_job.py: a job of the same run waited for through GitHub's API.

The API is a local HTTP server here.
Run: python3 -m unittest tools/tests/test_wait_for_job.py
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.tests.workflow_step import workflow_jobs  # noqa: E402

SCRIPT = REPO_ROOT / "tools/ci/wait_for_job.py"
NAME = "Importmap packages"


def _job(name: str, status: str, conclusion: str | None = None, run_attempt: int = 1) -> dict:
    return {"name": name, "status": status, "conclusion": conclusion, "run_attempt": run_attempt}


class WaitForJobTest(unittest.TestCase):
    def api(self, pages: list) -> dict:
        requests: list[dict] = []
        lock = threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                with lock:
                    requests.append(
                        {
                            "url": self.path,
                            "auth": self.headers.get("Authorization"),
                            "at": time.monotonic() * 1000.0,
                        }
                    )
                    index = min(len(requests) - 1, len(pages) - 1)
                page = pages[index]
                if isinstance(page, int) or (isinstance(page, dict) and page.get("status")):
                    status = page if isinstance(page, int) else page["status"]
                    raw_headers = {} if isinstance(page, int) else page.get("headers", {})
                    headers = raw_headers() if callable(raw_headers) else raw_headers
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    for key, value in headers.items():
                        self.send_header(key, str(value))
                    self.end_headers()
                    self.wfile.write(b'{"message":"nope"}')
                    return
                jobs = page["page2"] if page.get("page2") and re.search(r"[?&]page=2\b", self.path) else page["jobs"]
                body = json.dumps({"total_count": page.get("total", len(jobs)), "jobs": jobs}).encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()

        def close() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.addCleanup(close)
        port = server.server_address[1]
        return {"url": f"http://127.0.0.1:{port}", "requests": requests, "close": close}

    def wait(self, url: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        # the run's attempt is set here, never inherited: in CI the tests themselves run in some attempt of a run
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "GITHUB_API_URL": url,
                "GITHUB_REPOSITORY": "owner/repo",
                "GITHUB_RUN_ID": "42",
                "GITHUB_RUN_ATTEMPT": "1",
                "GH_TOKEN": "secret-token",
                **(env or {}),
            },
            check=False,
        )

    def test_waits_while_queued_or_running_and_succeeds(self) -> None:
        server = self.api(
            [
                {"jobs": [_job("Changes", "completed", "success"), _job(NAME, "queued")]},
                {"jobs": [_job(NAME, "in_progress")]},
                {"jobs": [_job(NAME, "completed", "success")]},
            ]
        )
        result = self.wait(server["url"], "--name", NAME, "--timeout", "30", "--interval", "0.01")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(server["requests"]), 3)
        self.assertRegex(
            server["requests"][0]["url"],
            r"^/repos/owner/repo/actions/runs/42/jobs\?.*filter=latest",
            "the latest attempt of each job, so a re-run of failed jobs sees the earlier success",
        )
        self.assertEqual(server["requests"][0]["auth"], "Bearer secret-token")
        self.assertNotRegex(result.stdout + result.stderr, r"secret-token")

    def test_non_success_conclusions_fail_naming_job_and_conclusion(self) -> None:
        for conclusion in ("failure", "cancelled", "skipped", "timed_out"):
            with self.subTest(conclusion=conclusion):
                server = self.api([{"jobs": [_job(NAME, "completed", conclusion)]}])
                result = self.wait(server["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05")
                self.assertEqual(result.returncode, 1, conclusion)
                self.assertRegex(result.stdout, rf"::error::{re.escape(NAME)} ended {conclusion}", conclusion)

    def test_finds_job_by_exact_name_across_pages(self) -> None:
        many = [_job(f"Test host + Playwright (chromium {i + 1}/100)", "completed", "failure") for i in range(100)]
        server = self.api(
            [{"total": 101, "jobs": many, "page2": [_job(f"{NAME} (old)", "completed", "failure"), _job(NAME, "completed", "success")]}]
        )
        result = self.wait(server["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any(re.search(r"[?&]page=2\b", r["url"]) for r in server["requests"]), "the second page was read")

    def test_unlisted_or_unfinished_job_fails_at_timeout_bound(self) -> None:
        for pages in (
            [{"jobs": [_job("Changes", "completed", "success")]}],
            [{"jobs": [_job(NAME, "in_progress")]}],
        ):
            server = self.api(pages)
            begin = time.monotonic()
            result = self.wait(server["url"], "--name", NAME, "--timeout", "0.15", "--interval", "0.02")
            self.assertEqual(result.returncode, 1)
            self.assertLess(time.monotonic() - begin, 5.0, "bounded")
            self.assertRegex(result.stdout, rf"::error::{re.escape(NAME)} did not succeed within 0\.15 s")

    def test_api_error_is_retried_never_read_as_success(self) -> None:
        flaky = self.api([502, 503, {"jobs": [_job(NAME, "completed", "success")]}])
        recovered = self.wait(flaky["url"], "--name", NAME, "--timeout", "30", "--interval", "0.01")
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertRegex(recovered.stdout, r"::warning::.*502")

        down = self.api([500])
        failed = self.wait(down["url"], "--name", NAME, "--timeout", "0.15", "--interval", "0.02")
        self.assertEqual(failed.returncode, 1)
        self.assertRegex(failed.stdout, r"::error::")

    def test_usage_error_exits_64(self) -> None:
        self.assertEqual(self.wait("http://127.0.0.1:1", "--timeout", "1").returncode, 64, "no name")
        self.assertEqual(self.wait("http://127.0.0.1:1", "--name", NAME, "--timeout", "soon").returncode, 64)
        self.assertEqual(self.wait("http://127.0.0.1:1", "--name", NAME).returncode, 64, "no timeout")

    def test_ci_yml_jobs_downloading_importmap_without_needs_wait_first(self) -> None:
        jobs = workflow_jobs(
            (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"),
            file=".github/workflows/ci.yml",
        )
        importmap = jobs.get("importmap")
        self.assertIsNotNone(importmap, "the importmap job")
        assert importmap is not None
        importmap_name = str(importmap.get("name") or "")

        def _needs_list(job_cfg: dict) -> list[str]:
            raw = job_cfg.get("needs")
            if isinstance(raw, list):
                return [str(item) for item in raw]
            return [str(raw)] if raw else []

        def _downloads_importmap(step: dict) -> bool:
            with_cfg = step.get("with")
            return isinstance(with_cfg, dict) and with_cfg.get("name") == "importmap-packages"

        waiting = [
            (job_id, job_cfg)
            for job_id, job_cfg in jobs.items()
            if job_id != "importmap"
            and "importmap" not in _needs_list(job_cfg)
            and any(_downloads_importmap(s) for s in (job_cfg.get("steps") or []) if isinstance(s, dict))
        ]
        self.assertTrue(any(job_id == "test-host" for job_id, _ in waiting), "the browser job no longer needs the importmap job")
        for job_id, job_cfg in waiting:
            steps = [s for s in (job_cfg.get("steps") or []) if isinstance(s, dict)]
            wait_idx = next(
                (
                    i
                    for i, s in enumerate(steps)
                    if re.search(r"python3 -I -S -B tools/ci/wait_for_job\.py", str(s.get("run") or ""))
                ),
                -1,
            )
            download_idx = next((i for i, s in enumerate(steps) if _downloads_importmap(s)), -1)
            self.assertTrue(wait_idx >= 0 and wait_idx < download_idx, f"{job_id}: waits before it downloads")
            wait_step = steps[wait_idx]
            self.assertIn(
                f"--name '{importmap_name}'",
                str(wait_step.get("run") or ""),
                f'{job_id}: waits for "{importmap_name}" by that name',
            )
            wait_env = wait_step.get("env") or {}
            self.assertEqual(
                wait_env.get("GH_TOKEN"),
                "${{ github.token }}",
                f"{job_id}: reads the run's jobs with the job's own token",
            )
            perms = job_cfg.get("permissions") or {}
            self.assertEqual(
                perms.get("actions"),
                "read",
                f"{job_id}: its token may read the run's jobs",
            )

    def test_backs_off_and_stops_at_max_requests(self) -> None:
        server = self.api([{"jobs": [_job(NAME, "in_progress")]}])
        result = self.wait(
            server["url"],
            "--name",
            NAME,
            "--timeout",
            "60",
            "--interval",
            "0.025",
            "--max-interval",
            "0.25",
            "--max-requests",
            "6",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(server["requests"]), 6, "no request beyond the cap")
        self.assertRegex(result.stdout, r"::error::.*6 requests")
        reqs = server["requests"]
        gaps = [reqs[i + 1]["at"] - reqs[i]["at"] for i in range(len(reqs) - 1)]
        self.assertGreater(gaps[-1], gaps[0] * 2, f"the interval grows ({', '.join(f'{g:.1f}' for g in gaps)} ms)")

    def test_rate_limit_waits_for_reset_then_retries(self) -> None:
        reset = lambda: {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(time.time() + 0.15)}
        server = self.api([{"status": 403, "headers": reset}, {"jobs": [_job(NAME, "completed", "success")]}])
        result = self.wait(server["url"], "--name", NAME, "--timeout", "30", "--interval", "0.01")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(server["requests"]), 2, "no polling while limited")
        self.assertGreaterEqual(server["requests"][1]["at"] - server["requests"][0]["at"], 500, "it waited for the reset")
        self.assertRegex(result.stdout, r"(?i)rate limit")

        later = self.api([{"status": 429, "headers": {"retry-after": "0.15"}}, {"jobs": [_job(NAME, "completed", "success")]}])
        retried = self.wait(later["url"], "--name", NAME, "--timeout", "30", "--interval", "0.01")
        self.assertEqual(retried.returncode, 0, retried.stdout)
        self.assertEqual(len(later["requests"]), 2)

    def test_sustained_403_ends_immediately_on_far_reset_or_refusal(self) -> None:
        far = self.api([{"status": 403, "headers": {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(math.ceil(time.time()) + 3600)}}])
        begin = time.monotonic()
        limited = self.wait(far["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05")
        self.assertEqual(limited.returncode, 1)
        self.assertLess(time.monotonic() - begin, 5.0, "it does not sit out the hour")
        self.assertEqual(len(far["requests"]), 1)
        self.assertRegex(limited.stdout, r"(?i)::error::.*rate limit")

        denied = self.api([403])
        refused = self.wait(denied["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05")
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(len(denied["requests"]), 1, "a refusal is not retried")
        self.assertRegex(refused.stdout, r"::error::.*403")

    def test_result_counts_only_from_current_attempt_or_unrerun_earlier_success(self) -> None:
        # Re-run all jobs: Changes ran again in attempt 2, so the target will too
        all_srv = self.api(
            [
                {"jobs": [_job("Changes", "completed", "success", 2), _job(NAME, "completed", "success", 1)]},
                {"jobs": [_job("Changes", "completed", "success", 2), _job(NAME, "in_progress", None, 2)]},
                {"jobs": [_job("Changes", "completed", "success", 2), _job(NAME, "completed", "success", 2)]},
            ]
        )
        rerun_all = self.wait(all_srv["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05", env={"GITHUB_RUN_ATTEMPT": "2"})
        self.assertEqual(rerun_all.returncode, 0, rerun_all.stdout)
        self.assertEqual(len(all_srv["requests"]), 3, "waited for attempt 2")

        # Re-run failed jobs: Changes and the target kept attempt 1's success
        failed_srv = self.api([{"jobs": [_job("Changes", "completed", "success", 1), _job(NAME, "completed", "success", 1)]}])
        rerun_failed = self.wait(failed_srv["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05", env={"GITHUB_RUN_ATTEMPT": "2"})
        self.assertEqual(rerun_failed.returncode, 0, rerun_failed.stdout)
        self.assertEqual(len(failed_srv["requests"]), 1)

        # Earlier attempt's failure is re-run by this attempt: wait for new result
        again_srv = self.api(
            [
                {"jobs": [_job("Changes", "completed", "success", 1), _job(NAME, "completed", "failure", 1)]},
                {"jobs": [_job("Changes", "completed", "success", 1), _job(NAME, "completed", "success", 2)]},
            ]
        )
        retried = self.wait(again_srv["url"], "--name", NAME, "--timeout", "30", "--interval", "0.05", env={"GITHUB_RUN_ATTEMPT": "2"})
        self.assertEqual(retried.returncode, 0, retried.stdout)
        self.assertEqual(len(again_srv["requests"]), 2)


if __name__ == "__main__":
    unittest.main()
