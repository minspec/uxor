#!/usr/bin/env python3
"""Apply one cataloged fault in a private checkout, confirm what the test host serves, then run its Playwright tests."""

import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener

CATALOG = Path(__file__).resolve().parent.parent / "config" / "tests" / "planted-faults.json"
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text):
    return ANSI_ESCAPE.sub("", text or "")


def collect_playwright_tests(report):
    executed = []
    failed = []

    def walk(suite, parents):
        title = suite.get("title") or ""
        next_parents = [*parents, title] if title else parents
        for spec in suite.get("specs") or []:
            spec_title = spec.get("title") or ""
            full_title = " ".join([*next_parents, spec_title]).strip()
            for entry in spec.get("tests") or []:
                results = entry.get("results") or []
                ran_results = [r for r in results if r.get("status") != "skipped"]
                if not ran_results:
                    continue
                messages = []
                is_failed = entry.get("status") == "unexpected"
                for result in ran_results:
                    if result.get("status") in ("failed", "timedOut", "interrupted"):
                        is_failed = True
                    err = result.get("error") or {}
                    if err.get("message"):
                        messages.append(strip_ansi(err["message"]))
                    if err.get("stack"):
                        messages.append(strip_ansi(err["stack"]))
                    for extra in result.get("errors") or []:
                        if isinstance(extra, dict):
                            if extra.get("message"):
                                messages.append(strip_ansi(extra["message"]))
                            if extra.get("stack"):
                                messages.append(strip_ansi(extra["stack"]))
                record = {
                    "title": spec_title,
                    "fullTitle": full_title,
                    "project": entry.get("projectName") or "",
                    "status": entry.get("status") or "",
                    "errorText": "\n".join(messages),
                }
                executed.append(record)
                if is_failed:
                    failed.append(record)
        for child in suite.get("suites") or []:
            walk(child, next_parents)

    for suite in report.get("suites") or []:
        walk(suite, [])
    return executed, failed


def judge_report(fault_name, rev, fault, report, *, baseline, exit_code):
    global_errors = [
        strip_ansi(err.get("message") or err.get("stack") or str(err))
        for err in (report.get("errors") or [])
        if isinstance(err, dict)
    ]
    executed, failed = collect_playwright_tests(report)
    expected = fault.get("expect")
    matched_test = None

    if not executed and not global_errors:
        verdict = "empty_selection"
        status = 1
    elif baseline:
        if exit_code == 0 and not failed and not global_errors:
            verdict = "baseline_passed"
            status = 0
        else:
            verdict = "baseline_failed"
            status = 1
    else:
        if exit_code == 0 and not failed and not global_errors:
            verdict = "survived"
            status = 1
        else:
            expected_test = expected["test"]
            expected_assertion = expected["assertion"]
            for item in failed:
                if expected_test in item["fullTitle"] and expected_assertion in item["errorText"]:
                    matched_test = item["fullTitle"]
                    break
            if matched_test is not None:
                verdict = "detected"
                status = 0
            else:
                verdict = "unrelated_failure"
                status = 1

    summary = {
        "fault": fault_name,
        "ref": rev,
        "baseline": baseline,
        "verdict": verdict,
        "exitCode": exit_code,
        "executedTests": len(executed),
        "failedTests": len(failed),
        "matchedTest": matched_test,
    }
    if not baseline and expected:
        summary["expected"] = expected
    if failed:
        summary["failures"] = [
            {
                "title": item["fullTitle"],
                "project": item["project"],
                "message": item["errorText"].splitlines()[0] if item["errorText"] else "",
            }
            for item in failed
        ]
    if global_errors:
        summary["globalErrors"] = [msg.splitlines()[0] for msg in global_errors if msg]
    return status, summary


def apply_fault(root, fault):
    for edit in fault["edits"]:
        path = root / edit["path"]
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError(f"Fault target outside the checkout: {edit['path']}")
        source = path.read_bytes()
        search = edit["search"].encode()
        if source.count(search) != 1:
            raise ValueError(f"Expected exactly one match in {edit['path']}")
        path.write_bytes(source.replace(search, edit["replace"].encode()))


def served_text(base_url, path):
    # The catalog and the test host import map both name local resources.
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"Expected a local test host path: {path}")
    with build_opener(ProxyHandler({})).open(base_url + path, timeout=30) as response:
        return response.read().decode()


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))


class ImportMapParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self._in_importmap = False
        self._chunks = []
        self.importmap_text = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script" and self.importmap_text is None:
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            if attr_map.get("type", "").strip().lower() == "importmap":
                self._in_importmap = True
                self._chunks = []

    def handle_data(self, data):
        if self._in_importmap:
            self._chunks.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self._in_importmap:
            self._in_importmap = False
            self.importmap_text = "".join(self._chunks)


def extract_importmap(html):
    parser = ImportMapParser()
    parser.feed(html)
    parser.close()
    if parser.importmap_text is None:
        raise ValueError("The test host did not serve an import map")
    return json.loads(parser.importmap_text)


def confirm(base_url, fault, baseline):
    marker = fault["confirm"]
    if "asset" in marker:
        page = served_text(base_url, "/lab")
        path = extract_importmap(page)["imports"][marker["asset"]]
    else:
        path = marker["page"]
    content = served_text(base_url, path)
    if "link" in marker:
        parser = PageLinks()
        parser.feed(content)
        target = marker["link"]
        present = any(link.get("aria-label") == target["label"] and
                      parse_qs(urlsplit(link.get("href") or "").query).get("page") == [target["page"]]
                      for link in parser.links)
    else:
        present = marker["contains"] in content
    if present and baseline:
        raise ValueError(f"Fault marker already served in the clean baseline at {path}")
    if not present and not baseline:
        raise ValueError(f"Planted fault is not served at {path}")


def run_fault(root, fault_name, rev, fault, specs, *, baseline, confirm_only, judge):
    if not baseline:
        apply_fault(root, fault)
    subprocess.run(["composer", "install", "--no-progress", "--no-interaction"], cwd=root / "test-host", check=True)
    subprocess.run(["php", "bin/console", "tailwind:build"], cwd=root / "test-host", check=True)
    if not confirm_only:
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=root, check=True)
    # Let PHP bind an unused port. An existing test host may serve another checkout.
    command = ["php", "-d", "upload_max_filesize=2M", "-d", "post_max_size=8M", "-S", "127.0.0.1:0", "-t", "test-host/public",
               Path(__file__).with_name("test-host-router.php").resolve()]
    server_log = root.parent / "server.log"
    with server_log.open("wb") as output, subprocess.Popen(command, cwd=root, stderr=output) as server:
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and server.poll() is None:
                match = re.search(r"\(http://127\.0\.0\.1:(\d+)\) started", server_log.read_text())
                if match:
                    break
                time.sleep(0.05)
            else:
                raise ValueError(f"Private PHP server did not start: {server_log.read_text()}")
            base_url = f"http://127.0.0.1:{match[1]}"
            confirm(base_url, fault, baseline)
            state = "clean baseline" if baseline else "planted fault"
            print(f"Confirmed the {state} at {base_url}", flush=True)
            if confirm_only:
                return 0
            env = {**os.environ, "TEST_HOST_URL": base_url, "PHP_BINARY": "php"}
            if not judge:
                return subprocess.run([root / "node_modules/.bin/playwright", "test", *specs], cwd=root, env=env).returncode
            report_path = root.parent / "playwright-report.json"
            env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str(report_path)
            proc = subprocess.run(
                [root / "node_modules/.bin/playwright", "test", *specs, "--reporter=json"],
                cwd=root,
                env=env,
            )
            if report_path.is_file():
                report = json.loads(report_path.read_text())
            else:
                report = {
                    "suites": [],
                    "errors": [{"message": f"Playwright exited {proc.returncode} without writing a JSON report"}],
                }
            status, summary = judge_report(fault_name, rev, fault, report, baseline=baseline, exit_code=proc.returncode)
            print(json.dumps(summary, indent=2), flush=True)
            return status
        finally:
            server.terminate()


def main(argv):
    faults = json.loads(CATALOG.read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fault", choices=faults, nargs="?")
    parser.add_argument("--list", action="store_true", help="list the available faults")
    parser.add_argument("--ref", default="HEAD", help="committed revision to test (default: HEAD)")
    parser.add_argument("--baseline", action="store_true", help="test the revision with the fault absent")
    parser.add_argument("--confirm-only", action="store_true", help="verify the served marker without running tests")
    parser.add_argument("--judge", action="store_true",
                        help="run Playwright with JSON reporting and judge the verdict against the catalog's expectation")
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    specs = argv[split + 1:]
    if args.list:
        for name, fault in faults.items():
            print(f"{name}: {fault['description']}")
        return 0
    if args.judge and args.confirm_only:
        parser.error("--judge cannot be combined with --confirm-only")
    if not args.fault or bool(specs) == args.confirm_only:
        parser.error("specify a fault and either --confirm-only or -- followed by Playwright test arguments")
    fault = faults[args.fault]
    if args.judge and not args.baseline:
        expect = fault.get("expect")
        if not isinstance(expect, dict) or not expect.get("test") or not expect.get("assertion"):
            raise ValueError(f"Fault {args.fault} has no 'expect' clause (test and assertion) for --judge")

    repo = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()
    rev = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}"],
                                  cwd=repo, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="uxor-plant-") as directory:
        root = Path(directory).resolve() / "checkout"
        subprocess.run(["git", "clone", "--quiet", "--shared", "--no-checkout", "--", repo, root], check=True)
        subprocess.run(["git", "checkout", "--quiet", "--detach", rev], cwd=root, check=True)
        print(f"Testing {args.fault} at {rev} in {root}", flush=True)
        return run_fault(
            root,
            args.fault,
            rev,
            fault,
            specs,
            baseline=args.baseline,
            confirm_only=args.confirm_only,
            judge=args.judge,
        )


if __name__ == "__main__":
    def interrupt(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, KeyError, URLError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
