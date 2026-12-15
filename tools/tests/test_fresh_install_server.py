"""Exercise the native launch and readiness path with real PHP and HTTP, without resolving Composer dependencies.

Run: python3 -B -m unittest tools/tests/test_fresh_install_server.py
"""

from concurrent.futures import ThreadPoolExecutor
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
from typing import Callable
import unittest
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]


class FreshInstallServerTest(unittest.TestCase):
    def _scratch(self) -> Path:
        return Path(self.enterContext(tempfile.TemporaryDirectory(prefix="uxor-fresh-server-test-")))

    def _start_server(self, handler_cls: type[BaseHTTPRequestHandler]) -> tuple[ThreadingHTTPServer, int]:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)
        port = server.server_address[1]
        return server, int(port)

    def _fixture(self) -> tuple[Path, Callable[..., tuple[int, str]]]:
        directory = self._scratch()
        scripts = directory / "tools/tests"
        scripts.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / "tools/tests/fresh-install.sh", scripts / "fresh-install.sh")
        (scripts / "install-scenario.sh").write_text(
            """
require_kit_packages() { :; }
install_kit_recipes() { :; }
verify_installed_attributes() { :; }
add_fresh_app() {
    mkdir -p public
    printf '%s\\n' '<?php http_response_code((int) getenv("UXOR_FIXTURE_STATUS")); echo getenv("UXOR_FIXTURE_ID");' > public/index.php
}
""",
            encoding="utf-8",
        )
        check_script = scripts / "check-fresh-app.sh"
        check_script.write_text(
            """#!/usr/bin/env bash
set -euo pipefail
base="$1"
printf '%s\\n' "$base" > "$UXOR_FIXTURE_DIR/$UXOR_FIXTURE_ID.check"
if [ "$UXOR_FIXTURE_PEER" ]; then
    for i in {1..100}; do
        if [ -f "$UXOR_FIXTURE_DIR/$UXOR_FIXTURE_PEER.check" ]; then break; fi
        sleep 0.05
    done
    [ "$(curl -fsS --noproxy '*' --max-time 3 "$base/")" = "$UXOR_FIXTURE_ID" ]
fi
""",
            encoding="utf-8",
        )
        os.chmod(check_script, 0o755)

        composer = directory / "composer"
        composer.write_text(
            '#!/usr/bin/env bash\nif [ "$1" = create-project ]; then mkdir -p "${@: -1}"; fi\n',
            encoding="utf-8",
        )
        os.chmod(composer, 0o755)

        subprocess.run(["git", "init", "-q", str(directory)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(directory),
                "-c",
                "user.name=Fresh install fixture",
                "-c",
                "user.email=fresh-install@example.test",
                "-c",
                "commit.gpgSign=false",
                "commit",
                "--quiet",
                "--allow-empty",
                "-m",
                "Fixture",
            ],
            check=True,
        )

        def start(
            fixture_id: str,
            *,
            port: int | None = None,
            peer: str | None = None,
            status: int = 200,
        ) -> tuple[int, str]:
            env = {
                **os.environ,
                "COMPOSER_BIN": str(composer),
                "UXOR_FIXTURE_DIR": str(directory),
                "UXOR_FIXTURE_ID": fixture_id,
                "UXOR_FIXTURE_PEER": peer or "",
                "UXOR_FIXTURE_STATUS": str(status),
            }
            if port is None:
                env.pop("PORT", None)
            else:
                env["PORT"] = str(port)

            proc = subprocess.Popen(
                ["bash", str(scripts / "fresh-install.sh")],
                cwd=directory,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            try:
                output, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                output, _ = proc.communicate()
                self.fail(f"fresh-install.sh timed out:\n{output}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            self.assertGreaterEqual(proc.returncode, 0, output)
            return proc.returncode, output

        return directory, start

    def test_foreign_listener_answering_503_never_starts_install_assertions(self) -> None:
        directory, start = self._fixture()

        class ForeignHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = b"unrelated process"
                self.send_response(503)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        _, port = self._start_server(ForeignHandler)

        status, output = start("occupied", port=port)
        self.assertNotEqual(status, 0, output)
        self.assertFalse((directory / "occupied.check").exists(), "the checker never runs against the foreign listener")
        self.assertRegex(output, re.compile(r"listen|bind|address already in use", re.IGNORECASE))

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            self.assertEqual(response.status, 503, "the unrelated process remains alive")
            response.read()
        finally:
            conn.close()

    def test_owned_listener_returning_503_is_not_ready_for_install_assertions(self) -> None:
        directory, start = self._fixture()
        status, output = start("unready", status=503)
        self.assertNotEqual(status, 0, output)
        self.assertFalse((directory / "unready.check").exists(), "the checker waits for successful HTTP readiness")
        self.assertRegex(output, re.compile(r"503|not ready|readiness", re.IGNORECASE))

    def test_concurrent_default_installs_check_distinct_loopback_origins(self) -> None:
        directory, start = self._fixture()
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(start, "one", peer="two")
            f2 = pool.submit(start, "two", peer="one")
            runs = [f1.result(), f2.result()]

        for status, output in runs:
            self.assertEqual(status, 0, output)
        endpoints = [urlsplit((directory / f"{fid}.check").read_text(encoding="utf-8").strip()) for fid in ("one", "two")]
        self.assertTrue(
            all(
                ep.scheme == "http"
                and ep.hostname == "127.0.0.1"
                and ep.port is not None
                and ep.port > 0
                for ep in endpoints
            )
        )
        self.assertNotEqual(endpoints[0].port, endpoints[1].port)

    def test_http_checks_bound_connection_and_response_time_while_forwarding_caller_options(self) -> None:
        directory = self._scratch()
        log = directory / "curl-arguments"
        curl_stub = directory / "curl"
        curl_stub.write_text(
            '#!/usr/bin/env bash\nprintf "%s\\n" "$@" >> "$UXOR_FIXTURE_CURL_LOG"\nprintf 503\n',
            encoding="utf-8",
        )
        os.chmod(curl_stub, 0o755)

        result = subprocess.run(
            ["bash", str(REPO_ROOT / "tools/tests/check-fresh-app.sh"), "http://127.0.0.1:1", "--insecure"],
            env={
                **os.environ,
                "PATH": f"{directory}:{os.environ.get('PATH', '')}",
                "UXOR_FIXTURE_CURL_LOG": str(log),
            },
            text=True,
            capture_output=True,
            timeout=3,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        options = log.read_text(encoding="utf-8").strip().split("\n")
        for option in ("--connect-timeout", "--max-time"):
            self.assertIn(option, options, f"a positive {option} is passed to curl")
            index = options.index(option)
            self.assertGreater(float(options[index + 1]), 0, f"a positive {option} is passed to curl")
        self.assertIn("--insecure", options)

    def test_docker_smoke_assertions_exercise_installed_pages_controller_asset_and_live_request(self) -> None:
        lock = threading.Lock()
        requests: list[str] = []
        state = {"action_status": 200}
        pages = {
            "GET /": (
                '<h1>Dashboard</h1>Recent orders<aside id="sidebar" data-turbo-permanent><div id="toasts"></div>'
                '<script type="importmap">{"imports":{"fixture":"/assets/controllers/fixture.js"}}</script>'
            ),
            "GET /register": (
                '<input id="form_email" class="rounded-base"><label for="form_email" class="text-heading">Email</label>'
                '<p id="form_plainPassword_help">At least 12 characters</p>'
            ),
            "GET /live-orders": '<div data-live-name-value="LiveOrders" data-live-props-value="{}"></div>',
        }

        class SmokeHandler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 0:
                    self.rfile.read(length)
                endpoint = f"{self.command} {self.path}"
                with lock:
                    requests.append(endpoint)
                    action_status = state["action_status"]
                if endpoint in pages:
                    body = pages[endpoint].encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif endpoint == "GET /assets/controllers/fixture.js":
                    body = b"export {};"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/javascript")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif endpoint == "POST /_components/LiveOrders/goTo":
                    body = "Showing <span>11–20</span> of <span>25</span>".encode("utf-8")
                    self.send_response(action_status)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def do_GET(self) -> None:
                self._handle()

            def do_POST(self) -> None:
                self._handle()

            def log_message(self, format: str, *args: object) -> None:
                return

        _, port = self._start_server(SmokeHandler)
        checker = REPO_ROOT / "tools/tests/check-fresh-app.sh"
        base = f"http://127.0.0.1:{port}"

        def check(*options: str) -> tuple[int, str]:
            proc = subprocess.Popen(
                ["bash", str(checker), *options, base, "--noproxy", "*"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            try:
                output, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                output, _ = proc.communicate()
                self.fail(f"check-fresh-app.sh timed out:\n{output}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            self.assertGreaterEqual(proc.returncode, 0, output)
            return proc.returncode, output

        smoke_status, smoke_output = check("--smoke")
        self.assertEqual(smoke_status, 0, smoke_output)
        self.assertEqual(
            requests,
            [
                "GET /",
                "GET /assets/controllers/fixture.js",
                "GET /register",
                "GET /live-orders",
                "POST /_components/LiveOrders/goTo",
            ],
        )

        full_status, full_output = check()
        self.assertNotEqual(full_status, 0, full_output)
        self.assertRegex(full_output, r"/orders\?.* answered 404")

        with lock:
            state["action_status"] = 500
        broken_status, broken_output = check("--smoke")
        self.assertNotEqual(broken_status, 0, broken_output)
        self.assertRegex(broken_output, r"goTo action answered 500")


if __name__ == "__main__":
    unittest.main()
