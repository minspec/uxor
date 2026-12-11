#!/usr/bin/env python3
"""Waits for another job of the same workflow run, found by its exact name through GitHub's API,
and lets the calling job go on only when that job succeeded.

The browser jobs start without `needs: importmap` and wait here for *Importmap packages* just before
they download its artifact: the job usually ends while they set up, so they no longer queue behind it.

Usage: python3 tools/ci/wait_for_job.py --name <job name> --timeout <seconds> [--interval <seconds>]
       [--max-interval <seconds>] [--max-requests <n>] [--upstream <job name>]
Environment: GH_TOKEN (a token that can read the run's jobs: `actions: read`), GITHUB_API_URL,
GITHUB_REPOSITORY, GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT.

Exit status 0 when the job succeeded; 1 with an error annotation when it ended any other way (failed,
cancelled, skipped, timed out), was not listed, did not end within the timeout or the request cap,
or the API refused. Exit status 64 on a usage error.
Test: python3 -m unittest tools/tests/test_wait_for_job.py
"""

from collections.abc import Mapping
import json
import math
import os
import re
import sys
import time
from typing import Any
import urllib.error
import urllib.request

_DIGITS_RE = re.compile(r"^\d+$", re.ASCII)
_NUMBER_RE = re.compile(r"^\d+(\.\d+)?$", re.ASCII)
_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$", re.ASCII)
_OPTIONS = frozenset({"name", "timeout", "interval", "max-interval", "max-requests", "upstream"})


class _Stop(Exception):
    pass


def _usage(message: str) -> int:
    print(f"wait_for_job.py: {message}", file=sys.stderr)
    print(
        "usage: wait_for_job.py --name <job name> --timeout <seconds> [--interval <seconds>]",
        file=sys.stderr,
    )
    return 64


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _parse_args(argv: list[str]) -> tuple[dict[str, str] | None, str | None]:
    values: dict[str, str] = {
        "interval": "3",
        "max-interval": "15",
        "max-requests": "60",
        "upstream": "Changes",
    }
    i = 0
    while i < len(argv):
        arg = argv[i]
        if not arg.startswith("--"):
            return None, f"unexpected argument '{arg}'"
        body = arg[2:]
        if "=" in body:
            key, val = body.split("=", 1)
            if key not in _OPTIONS:
                return None, f"unknown option '--{key}'"
            values[key] = val
        else:
            if body not in _OPTIONS:
                return None, f"unknown option '--{body}'"
            if i + 1 >= len(argv):
                return None, f"option '--{body}' requires an argument"
            i += 1
            values[body] = argv[i]
        i += 1
    return values, None


def _rate_limit_wait(headers: Any) -> float | None:
    """A rate-limit answer: how long to wait for its reset, in seconds, or None when it is not one."""
    retry_after = headers.get("retry-after")
    if retry_after is not None:
        try:
            seconds = float(retry_after)
            if math.isfinite(seconds):
                return seconds
        except ValueError:
            pass
    if headers.get("x-ratelimit-remaining") == "0":
        reset_raw = headers.get("x-ratelimit-reset")
        if reset_raw is not None:
            try:
                reset = float(reset_raw)
                if math.isfinite(reset):
                    return max(0.0, reset - time.time()) + 0.5
            except ValueError:
                pass
    return None


def main(argv: list[str], env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    values, err = _parse_args(argv)
    if err is not None or values is None:
        return _usage(err or "invalid arguments")

    name = values.get("name", "")
    timeout_str = values.get("timeout", "")
    if not name:
        return _usage("--name is required")
    if not _DIGITS_RE.fullmatch(timeout_str):
        return _usage("--timeout <seconds> is required")
    if not _NUMBER_RE.fullmatch(values["interval"]):
        return _usage("--interval is a number of seconds")
    if not _NUMBER_RE.fullmatch(values["max-interval"]):
        return _usage("--max-interval is a number of seconds")
    if not _POSITIVE_INT_RE.fullmatch(values["max-requests"]):
        return _usage("--max-requests is a whole number")

    token = env.get("GH_TOKEN")
    repository = env.get("GITHUB_REPOSITORY")
    run_id = env.get("GITHUB_RUN_ID")
    attempt = int(env.get("GITHUB_RUN_ATTEMPT") or "1")
    api_url = env.get("GITHUB_API_URL") or "https://api.github.com"
    if not repository or not run_id:
        return _usage("GITHUB_REPOSITORY and GITHUB_RUN_ID are required")

    timeout = float(timeout_str)
    interval = float(values["interval"])
    max_interval = max(interval, float(values["max-interval"]))
    max_requests = int(values["max-requests"])
    upstream_name = values["upstream"]
    requests = 0
    begin = time.monotonic()

    def elapsed() -> int:
        return _js_round(time.monotonic() - begin)

    def fetch_jobs() -> list[dict[str, Any]]:
        nonlocal requests
        all_jobs: list[dict[str, Any]] = []
        page = 1
        while True:
            if requests >= max_requests:
                raise _Stop(f"gave up after {max_requests} requests")
            requests += 1
            url = f"{api_url}/repos/{repository}/actions/runs/{run_id}/jobs?filter=latest&per_page=100&page={page}"
            headers = {"Accept": "application/vnd.github+json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20) as response:
                    body = json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as http_err:
                status = http_err.code
                resp_headers = http_err.headers
                http_err.close()
                pause = _rate_limit_wait(resp_headers) if status in (403, 429) else None
                if pause is not None:
                    if (time.monotonic() - begin) + pause >= timeout:
                        raise _Stop(
                            f"the API's rate limit resets after the timeout (in {_js_round(pause)} s)"
                        ) from http_err
                    print(f"the API's rate limit is spent: waiting {_js_round(pause)} s for its reset", flush=True)
                    time.sleep(pause)
                    continue
                if status in (401, 403, 404):
                    raise _Stop(f"the API refused: {status}") from http_err
                raise RuntimeError(f"the API answered {status}") from http_err
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as net_err:
                raise RuntimeError(str(net_err)) from net_err

            page_jobs = body.get("jobs") or []
            all_jobs.extend(page_jobs)
            total_count = body.get("total_count") or 0
            if not page_jobs or len(all_jobs) >= total_count:
                return all_jobs
            page += 1

    def current(job_list: list[dict[str, Any]]) -> dict[str, Any] | None:
        job = next((j for j in job_list if j.get("name") == name), None)
        if job is None:
            return None
        job_attempt = job.get("run_attempt") if job.get("run_attempt") is not None else attempt
        if job_attempt >= attempt:
            return job
        upstream = next((j for j in job_list if j.get("name") == upstream_name), None)
        upstream_again = False
        if upstream is not None:
            up_attempt = upstream.get("run_attempt") if upstream.get("run_attempt") is not None else attempt
            upstream_again = up_attempt >= attempt
        if job.get("status") == "completed" and job.get("conclusion") == "success" and not upstream_again:
            return job
        return None

    last = "not listed"
    while (time.monotonic() - begin) < timeout:
        try:
            job = current(fetch_jobs())
            if job is not None and job.get("status") == "completed":
                if job.get("conclusion") == "success":
                    print(f"{name} succeeded (waited {elapsed()} s)")
                    return 0
                print(f"::error::{name} ended {job.get('conclusion')}: this job cannot go on without its result")
                return 1
            last = job["status"] if job is not None else f"not listed for attempt {attempt}"
        except _Stop as stop_err:
            print(f"::error::{name}: {stop_err} (last seen: {last})")
            return 1
        except Exception as err:  # noqa: BLE001
            last = str(err)
            print(f"::warning::reading the run's jobs failed ({err}); retrying", flush=True)
        if requests >= max_requests:
            print(f"::error::{name} did not succeed within {max_requests} requests (last seen: {last})")
            return 1
        time.sleep(interval)
        interval = min(max_interval, interval * 1.5)

    print(f"::error::{name} did not succeed within {timeout_str} s (last seen: {last})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
