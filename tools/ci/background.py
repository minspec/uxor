#!/usr/bin/env python3
"""A command started in the background of a CI job, so it runs beside the steps that come after it,
and waited for in the step that needs its result.

The browser jobs pull the Playwright image this way while the test host builds and starts.

  python3 tools/ci/background.py start <name> -- <command> [args…]
      starts the command, detached, and returns at once; its output goes to $RUNNER_TEMP/background/<name>/log
  python3 tools/ci/background.py wait <name> --timeout <seconds>
      waits for it, then prints its output; writes <name>-seconds (how long the command ran) and <name>-wait-seconds
      (how long this wait took) to $GITHUB_OUTPUT

A wait is never a pass it has not seen: it exits with the command's own status when the command failed (127 when it
could not run), 1 with an error annotation when the command did not finish within the timeout (and stops it), and 2
with a warning when no command of that name was started, so the step can run it in the foreground instead.
Exit status 64 on a usage error.
Test: python3 -m unittest tools/tests/test_background.py
"""

import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

TAIL = 40
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$", re.ASCII)
_DIGITS_RE = re.compile(r"^\d+$", re.ASCII)
_WRAPPER = (
    '"$@" > "$LOG" 2>&1; code=$?; '
    'printf "%s %s\\n" "$code" "$(date +%s)" > "$STATUS.tmp"; '
    'mv "$STATUS.tmp" "$STATUS"'
)


def _usage(message: str) -> int:
    print(f"background.py: {message}", file=sys.stderr)
    print(
        "usage: background.py start <name> -- <command> [args…] | wait <name> --timeout <seconds>",
        file=sys.stderr,
    )
    return 64


def _output(key: str, value: int) -> None:
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")


def _tail(log_file: Path) -> str:
    try:
        text = log_file.read_text(encoding="utf-8", errors="replace").rstrip()
        return "\n".join(text.split("\n")[-TAIL:])
    except OSError:
        return "(no output)"


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def main(argv: list[str]) -> int:
    action = argv[0] if len(argv) > 0 else ""
    name = argv[1] if len(argv) > 1 else ""
    rest = argv[2:]

    if action not in ("start", "wait"):
        return _usage(f'unknown action "{action}"')
    if not _NAME_RE.fullmatch(name):
        return _usage(f'"{name}" is not a name (lower-case letters, digits, dashes)')

    base_dir = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "background" / name
    log_file = base_dir / "log"
    started_file = base_dir / "started"
    status_file = base_dir / "status"
    pid_file = base_dir / "pid"

    if action == "start":
        if len(rest) < 2 or rest[0] != "--":
            return _usage("start needs -- and a command")
        base_dir.mkdir(parents=True, exist_ok=True)
        started_file.write_text(f"{int(time.time())}\n", encoding="utf-8")
        # sh records the command's exit status (127 when it cannot run) and the time it ended, written whole by a rename
        env = {**os.environ, "LOG": str(log_file), "STATUS": str(status_file)}
        child = subprocess.Popen(
            ["sh", "-c", _WRAPPER, "sh", *rest[1:]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
            env=env,
        )
        pid_file.write_text(f"{child.pid}\n", encoding="utf-8")
        print(f"started {name} in the background: {' '.join(rest[1:])}")
        return 0

    if len(rest) < 2 or rest[0] != "--timeout" or not _DIGITS_RE.fullmatch(rest[1]):
        return _usage("wait needs --timeout <seconds>")
    timeout = int(rest[1])
    begin = time.monotonic()

    if not started_file.exists():
        print(f"::warning::{name} was not started in the background: run it here instead")
        return 2

    while not status_file.exists():
        if time.monotonic() - begin >= timeout:
            print(_tail(log_file))
            try:
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                os.killpg(pid, signal.SIGTERM)
            except (OSError, ValueError):
                pass
            print(f"::error::{name} did not finish in {timeout} s: stopped")
            return 1
        time.sleep(0.25)

    code_str, ended_str = status_file.read_text(encoding="utf-8").strip().split(" ")
    code = int(code_str)
    ended = int(ended_str)
    started = int(started_file.read_text(encoding="utf-8").strip())
    waited = _js_round(time.monotonic() - begin)
    _output(f"{name}-seconds", ended - started)
    _output(f"{name}-wait-seconds", waited)
    print(_tail(log_file))
    if code != 0:
        print(f"::error::{name} failed in the background with exit status {code}")
        return code or 1
    print(f"{name} done: ran {ended - started} s, waited {_js_round(time.monotonic() - begin)} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
