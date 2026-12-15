"""Run the Changes step with real Git history and a local stand-in for the Actions API."""

import datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.ci.plan_lanes import parse_selection, plan_lanes
from tools.tests.workflow_step import step_in

ROOT = Path(__file__).resolve().parents[2]
REPO = "owner/kit"
BRANCH = "fix/feature"
STEP = step_in((ROOT / ".github/workflows/ci.yml").read_text(), "changes", "jobs")["run"]
BROWSER = "Browser checks (Toolkit browser verification (chromium {}/8))"
PHP = "Kit PHP and Runtime export"
DOCKER = "Fresh install (Symfony Docker, from GitHub)"
HEAVY = {"lint-kit", "php", "runtime-export", "static-site", "fresh-install", "test-host"}


class FeatureChecksTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", ".")
        self.git("commit", "-qm", "test(ci): change inputs")
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runner = Path(temp.name)
        self.repo = self.runner / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", BRANCH)
        self.git("config", "user.name", "xor")
        self.git("config", "user.email", "127287135+xormania@users.noreply.github.com")
        self.git("config", "commit.gpgsign", "false")
        self.base = self.commit({
            "tools/ci-changes.sh": (ROOT / "tools/ci-changes.sh").read_text(),
            "tools/ci/plan_lanes.py": (ROOT / "tools/ci/plan_lanes.py").read_text(),
            "website/resources/guides.json": '{"guide":{"file":"docs/guide.md"}}',
        })
        self.git("update-ref", "refs/remotes/origin/dev", self.base)
        self.before = self.commit({"attributes/src/Helper.php": "changed", "attributes/README.md": "paired"})
        self.followup = self.commit({"docs/notes.md": "follow-up"})
        self.run_data = {
            "id": 42, "run_attempt": 2, "head_branch": BRANCH, "head_sha": self.before,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
            "event": "push", "path": ".github/workflows/ci.yml", "status": "completed", "conclusion": "success",
        }
        steps = {
            "Changes": [], "Quick checks": [], "CI result": [],
            "Lint kit": ["Lint (locked Toolkit)", "Lint (minimum Toolkit)"],
            PHP: ["PHPUnit", "PHPStan", "Syntax", "Build and check the runtime export"],
            "Static site": ["Build the website", "Check website navigation in Chromium"],
            "Fresh install": ["ux:install dashboard-home on a fresh Symfony skeleton"],
            DOCKER: ["ux:install from GitHub in a fresh Symfony Docker project"],
            **{BROWSER.format(i): ["Playwright (selected projects)", "Read the results"] for i in range(1, 9)},
        }
        steps[BROWSER.format(1)].append("Playwright helper unit tests")
        success = {"status": "completed", "conclusion": "success"}
        self.jobs = {
            name: dict(success, name=name, run_id=42, run_attempt=2, head_sha=self.before, head_branch=BRANCH,
                       steps=[dict(success, name=step) for step in names])
            for name, names in steps.items()
        }
        gh = self.runner / "gh"
        gh.write_text("""#!/bin/sh
case "$*" in
    *'/pulls?'*) cat "$RUNNER_TEMP/pulls.json" ;;
    *'/actions/workflows/ci.yml/runs'*) cat "$RUNNER_TEMP/runs.json" ;;
    *'/actions/runs/42/attempts/2/jobs'*) cat "$RUNNER_TEMP/jobs.json" ;;
    *'/actions/runs/43/attempts/1/jobs'*) cat "$RUNNER_TEMP/recent.json" ;;
    *) exit 1 ;;
esac
""")
        gh.chmod(0o755)

    def selected(self, *, target="dev", extra=(), recent=(), **overrides):
        def side(ref):
            return {"repo": {"full_name": REPO}, "ref": ref}
        jobs = [*self.jobs.values(), *extra]
        for name, data in {
            "pulls": [{"head": side(BRANCH), "base": side(target)}],
            "runs": {"workflow_runs": [*recent, self.run_data]},
            "jobs": {"total_count": len(jobs), "jobs": jobs},
        }.items():
            (self.runner / f"{name}.json").write_text(json.dumps(data))
        output = self.runner / "output"
        output.write_text("")
        summary = self.runner / "summary"
        summary.write_text("")
        env = {
            "PATH": f"{self.runner}:{os.environ['PATH']}", "RUNNER_TEMP": str(self.runner),
            "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary),
            "EVENT": "push", "REF": f"refs/heads/{BRANCH}", "REPO": REPO, "BEFORE": self.before,
            "FORCED": "false", "CHROMIUM_SHARDS": "8", "ENGINES_ON": "daily", **overrides,
        }
        proc = subprocess.run(["bash", "-eo", "pipefail", "-c", STEP], cwd=self.repo, env=env,
                              capture_output=True, text=True)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
        self.summary = summary.read_text()
        selection = parse_selection((self.runner / "jobs").read_text())
        self.assertTrue(selection["contrast"])
        self.plan = plan_lanes(ref=env["REF"], selection=selection)
        return {lane for lane in HEAVY if self.plan["lanes"][lane] == "run"}

    def test_sync_keeps_the_new_install_and_website_work_and_the_whole_pr_base(self):
        self.git("checkout", "-qb", "dev", self.base)
        new_base = self.commit({"website/page.twig": "new", "tools/tests/install-scenario.sh": "new"})
        self.git("update-ref", "refs/remotes/origin/dev", new_base)
        self.git("checkout", "-q", BRANCH)
        self.git("merge", "-q", "--no-edit", "dev")
        self.assertEqual({"static-site", "fresh-install"}, self.selected())
        self.assertEqual("skip", self.plan["importmap"])
        self.assertEqual("skip", self.plan["browsers"])
        self.assertEqual(new_base, self.outputs["comparison-base"])
        self.assertEqual(new_base, self.outputs["base"])
        self.assertIn(self.before, self.summary)
        self.assertIn("42/attempts/2", self.summary)
        self.assertIn("lint-kit, php, runtime-export, test-host", self.summary)

    def test_followup_keeps_only_checks_whose_inputs_changed(self):
        self.assertEqual(set(), self.selected())
        self.commit({"test-host/tests/HelperTest.php": "new"})
        self.assertEqual({"php"}, self.selected())
        self.assertEqual("run", self.plan["importmap"])
        self.commit({"attributes/src/Helper.php": "changed again"})
        self.assertEqual(HEAVY, self.selected())

    def test_shared_job_and_matrix_need_direct_evidence_for_each_lane(self):
        helper = self.jobs[BROWSER.format(1)]["steps"].pop()
        self.assertEqual({"test-host"}, self.selected())
        self.jobs[BROWSER.format(1)]["steps"].append(helper)
        self.jobs[PHP]["steps"][0]["conclusion"] = "skipped"
        self.jobs[DOCKER]["conclusion"] = "skipped"
        self.jobs["Static site"]["steps"].pop()
        del self.jobs[BROWSER.format(8)]
        self.assertEqual({"php", "fresh-install", "static-site", "test-host"}, self.selected())
        self.assertEqual("run", self.plan["browsers"])

    def test_server_inputs_still_run_the_browser_helper_tests(self):
        self.commit({"tools/test-host-router.php": "router change"})
        self.assertEqual({"php", "test-host"}, self.selected())
        self.commit({"config/project/project.json": '{"ports":{"testHost":8040}}'})
        self.assertEqual({"php", "test-host", "static-site"}, self.selected())

    def test_consecutive_followups_need_direct_proof_and_stop_at_a_failed_push(self):
        head = self.commit({"test-host/tests/HelperTest.php": "new"})
        current = dict(self.run_data, id=44, head_sha=head, status="in_progress", conclusion=None)
        recent = dict(self.run_data, id=43, run_attempt=1, head_sha=self.followup)
        checks = [dict(self.jobs[name], run_id=43, run_attempt=1, head_sha=self.followup)
                  for name in ("Changes", "Quick checks", "CI result")]
        complete = json.dumps({"total_count": len(checks), "jobs": checks})
        (self.runner / "recent.json").write_text(complete)
        self.assertEqual({"php"}, self.selected(BEFORE=self.followup, recent=[current, recent]))
        (self.runner / "recent.json").write_text(json.dumps({"total_count": len(checks) + 1, "jobs": checks}))
        self.assertEqual(HEAVY, self.selected(BEFORE=self.followup, recent=[current, recent]))
        (self.runner / "recent.json").write_text(complete)
        recent["conclusion"] = "failure"
        self.assertEqual(HEAVY, self.selected(BEFORE=self.followup, recent=[current, recent]))
        self.assertEqual(HEAVY, self.selected(BEFORE=self.followup))

    def test_missing_evidence_or_an_unreachable_api_keeps_the_original_selection(self):
        del self.jobs["CI result"]
        self.assertEqual(HEAVY, self.selected())
        self.jobs["CI result"] = dict(self.jobs["Changes"], name="CI result")
        self.run_data["id"] = 404
        self.assertEqual(HEAVY, self.selected())
        self.assertEqual("", self.summary)

    def test_ambiguous_or_untrusted_history_keeps_the_whole_selection(self):
        for change in ({"event": "workflow_dispatch"}, {"head_branch": "other"},
                       {"head_repository": {"full_name": "fork/kit"}}, {"head_sha": self.git("rev-parse", "HEAD")},
                       {"path": "other.yml"}, {"created_at": "2019-01-01T00:00:00Z"}):
            original = self.run_data
            self.run_data = {**original, **change}
            with self.subTest(change=change):
                self.assertEqual(HEAVY, self.selected())
            self.run_data = original
        self.assertEqual(HEAVY, self.selected(extra=[self.jobs["CI result"]]))
        self.jobs["CI result"]["run_attempt"] = 1
        self.assertEqual(HEAVY, self.selected())

    def test_other_targets_events_and_changed_policy_cannot_narrow(self):
        for options in ({"target": "main"}, {"target": "other"}, {"REF": "refs/heads/release/1.0.0"},
                        {"EVENT": "pull_request", "PR_BASE_SHA": self.base, "PR_BASE_REF": "dev"},
                        {"ENGINES_ON": "every-push"}, {"FORCED": "true"}, {"BEFORE": "0" * 40}):
            with self.subTest(options=options):
                self.assertEqual(HEAVY, self.selected(**options))
        self.commit({"tools/ci/plan_lanes.py": "raise AssertionError('untrusted planner')"})
        self.assertEqual(HEAVY, self.selected())
