"""Unit and live-repository consistency tests for ``config/`` and ``tools/lib/config.py``.

Run: python3 -I -S -B -m unittest discover -s tools/tests -t . -p 'test_config.py'
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.lib.config import (
    AGENT_SETUP_CONFIG_REL,
    COMPANIONS_CONFIG_REL,
    LAB_PAGES_CONFIG_REL,
    ONTOLOGY_CONFIG_REL,
    PERF_BASELINE_CONFIG_REL,
    PHPSTAN_CONFIG_REL,
    PLANTED_FAULTS_CONFIG_REL,
    PLAYWRIGHT_IMAGE_CONFIG_REL,
    PROJECT_CONFIG_REL,
    SECURITY_SINKS_CONFIG_REL,
    SHARD_TIMINGS_CONFIG_REL,
    load_agent_setup_config,
    load_project_config,
    validate_project_config_consistency,
)
from tools.lib.kit import REPO_ROOT


class ConfigTest(unittest.TestCase):
    def test_all_declared_config_files_exist_as_regular_non_symlink_files(self) -> None:
        all_paths = (
            PROJECT_CONFIG_REL,
            COMPANIONS_CONFIG_REL,
            ONTOLOGY_CONFIG_REL,
            PLAYWRIGHT_IMAGE_CONFIG_REL,
            SHARD_TIMINGS_CONFIG_REL,
            SECURITY_SINKS_CONFIG_REL,
            LAB_PAGES_CONFIG_REL,
            PERF_BASELINE_CONFIG_REL,
            PLANTED_FAULTS_CONFIG_REL,
            AGENT_SETUP_CONFIG_REL,
            PHPSTAN_CONFIG_REL,
        )
        for rel in all_paths:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file() and not path.is_symlink(), f"Expected regular file at {rel}")

    def test_live_project_config_matches_manifest_companions_and_ontology(self) -> None:
        project = load_project_config(REPO_ROOT)
        self.assertEqual(project["version"], 1)
        self.assertEqual(project["org"], "minspec")
        self.assertEqual(project["repo"], "minspec/uxor")
        self.assertEqual(project["docsUrl"], "https://minspec.github.io/uxor/")
        self.assertEqual(
            set(project["repos"].keys()),
            {"uxor", "uxor-companion", "symple", "uxor-demo-app"},
        )
        self.assertEqual(validate_project_config_consistency(REPO_ROOT), [])

    def test_live_agent_setup_config_validates_and_pins_existing_files(self) -> None:
        cfg = load_agent_setup_config(REPO_ROOT)
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(len(cfg["serena"]["commitSha"]), 40)
        self.assertIn(cfg["serena"]["defaultPhpBackend"], cfg["serena"]["supportedPhpBackends"])
        for rel in cfg["mate"]["pinnedFiles"]:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file() and not path.is_symlink(), f"Missing Mate pinned file {rel}")

    def test_project_config_consistency_catches_url_and_manifest_drift(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-config-drift-") as tmp:
            root = Path(tmp)
            for rel in ("manifest.json", PROJECT_CONFIG_REL, COMPANIONS_CONFIG_REL, ONTOLOGY_CONFIG_REL):
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)

            self.assertEqual(validate_project_config_consistency(root), [])

            # Introduce drift in demo-app docsUrl and verify consistency check catches it.
            project_path = root / PROJECT_CONFIG_REL
            data = json.loads(project_path.read_text(encoding="utf-8"))
            data["repos"]["uxor-demo-app"]["docsUrl"] = "https://example.invalid/wrong-demo/"
            project_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            problems = validate_project_config_consistency(root)
            self.assertTrue(
                any("uxor-demo-app" in p and "demo-app" in p for p in problems),
                f"Expected demo-app drift diagnostic, got: {problems}",
            )

    def test_loaders_reject_invalid_schema(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-config-bad-") as tmp:
            root = Path(tmp)
            proj = root / PROJECT_CONFIG_REL
            proj.parent.mkdir(parents=True, exist_ok=True)
            proj.write_text('{"version": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "version must be 1"):
                load_project_config(root)

            agent = root / AGENT_SETUP_CONFIG_REL
            agent.parent.mkdir(parents=True, exist_ok=True)
            agent.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "serena": {
                            "serverName": "uxor-serena",
                            "repoUrl": "https://github.com/oraios/serena.git",
                            "commitSha": "not-a-sha",
                            "defaultPhpBackend": "php",
                            "supportedPhpBackends": ["php"],
                            "projectConfigPath": ".serena/project.yml",
                        },
                        "mate": {
                            "serverName": "uxor-mate",
                            "wrapperGitPath": "uxor-agent/mate-serve",
                            "pinnedFiles": ["test-host/compose.yaml"],
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "40-character lowercase hex SHA"):
                load_agent_setup_config(root)


if __name__ == "__main__":
    unittest.main()
