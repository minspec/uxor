"""Unit and live-repository consistency tests for ``config/`` and ``tools/lib/config.py``.

Run: python3 -I -S -B -m unittest discover -s tools/tests -t . -p 'test_config.py'
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.lib.config import (
    AGENT_SETUP_CONFIG_REL,
    ALL_CONFIG_RELS,
    BROWSER_SCOPE_CONFIG_REL,
    COMPANIONS_CONFIG_REL,
    INDEX_CONFIG_REL,
    KIT_CONFIG_REL,
    ONTOLOGY_CONFIG_REL,
    PROJECT_CONFIG_REL,
    TEST_INVENTORY_CONFIG_REL,
    WEBSITE_SITE_CONFIG_REL,
    load_agent_setup_config,
    load_browser_scope_config,
    load_config_index,
    load_kit_config,
    load_project_config,
    load_test_inventory_config,
    validate_config_index,
    validate_project_config_consistency,
    validate_toolchain_parity,
)
from tools.lib.kit import REPO_ROOT


class ConfigTest(unittest.TestCase):
    def test_all_declared_config_files_exist_as_regular_non_symlink_files(self) -> None:
        for rel in (INDEX_CONFIG_REL, *ALL_CONFIG_RELS):
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file() and not path.is_symlink(), f"Expected regular file at {rel}")

    def test_live_project_config_matches_manifest_companions_ontology_and_toolchain(self) -> None:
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
        self.assertEqual(validate_toolchain_parity(REPO_ROOT), [])

    def test_live_kit_and_browser_scope_configs_validate(self) -> None:
        kit_cfg = load_kit_config(REPO_ROOT)
        self.assertIn("manifest.json", kit_cfg["allowedRootFiles"])
        self.assertIn("config", kit_cfg["reservedTopLevelNames"])
        self.assertEqual(set(kit_cfg["defaultCategoryByType"].keys()), {"component", "block", "layout"})

        scope_cfg = load_browser_scope_config(REPO_ROOT)
        self.assertGreaterEqual(scope_cfg["chromiumShards"], 1)
        self.assertIn(BROWSER_SCOPE_CONFIG_REL, scope_cfg["nonBrowserConfigExactPaths"])
        self.assertIn(INDEX_CONFIG_REL, scope_cfg["nonBrowserConfigExactPaths"])
        # Every config/ file must be classified in either globalExactPaths or nonBrowserConfigExactPaths.
        classified = scope_cfg["globalExactPaths"] | scope_cfg["nonBrowserConfigExactPaths"]
        for rel in (INDEX_CONFIG_REL, *ALL_CONFIG_RELS):
            self.assertIn(rel, classified, f"{rel} must be classified in {BROWSER_SCOPE_CONFIG_REL}")

    def test_live_agent_setup_config_validates_and_aligns_generated_and_forbidden_paths(self) -> None:
        cfg = load_agent_setup_config(REPO_ROOT)
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(len(cfg["serena"]["commitSha"]), 40)
        self.assertIn(cfg["serena"]["defaultPhpBackend"], cfg["serena"]["supportedPhpBackends"])
        for rel in cfg["mate"]["pinnedFiles"]:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file() and not path.is_symlink(), f"Missing Mate pinned file {rel}")

        forbidden = cfg["forbiddenTrackedPaths"]
        for gen_rel in cfg["generatedPaths"]:
            covered = any(gen_rel == item or gen_rel.startswith(f"{item}/") for item in forbidden)
            self.assertTrue(covered, f"generatedPaths entry {gen_rel!r} must be covered by forbiddenTrackedPaths")
            ignored = subprocess.run(
                ["git", "check-ignore", "--quiet", "--no-index", gen_rel],
                cwd=REPO_ROOT,
                capture_output=True,
                check=False,
            )
            self.assertEqual(ignored.returncode, 0, f"generatedPaths entry {gen_rel!r} must be matched by .gitignore")

    def test_live_config_index_covers_every_config_file_with_valid_edges_and_ci_lanes(self) -> None:
        index = load_config_index(REPO_ROOT)
        self.assertEqual(len(index["files"]), len(ALL_CONFIG_RELS))
        self.assertEqual(validate_config_index(REPO_ROOT), [])

    def test_live_test_inventory_config_loads_strictly(self) -> None:
        inv = load_test_inventory_config(REPO_ROOT)
        self.assertEqual(inv["version"], 1)
        self.assertTrue(inv["matrix"]["rows"])
        self.assertTrue(inv["rulesAndTests"]["rows"])

    def test_website_quickstart_commands_match_the_application_guides(self) -> None:
        site_data = json.loads((REPO_ROOT / WEBSITE_SITE_CONFIG_REL).read_text(encoding="utf-8"))
        cmds = site_data["quickStart"]["agentCommands"]
        expected_fence = "```bash\n" + "\n".join(cmds) + "\n```"
        for guide in ("INSTALL.md", "README.md", "FOR-AGENTS.md"):
            with self.subTest(guide=guide):
                self.assertIn(
                    expected_fence,
                    (REPO_ROOT / guide).read_text(encoding="utf-8"),
                    f"{WEBSITE_SITE_CONFIG_REL} quickStart.agentCommands must match {guide} Quick start block",
                )

    def test_project_config_consistency_catches_url_and_manifest_drift(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-config-drift-") as tmp:
            root = Path(tmp)
            for rel in ("manifest.json", PROJECT_CONFIG_REL, COMPANIONS_CONFIG_REL, ONTOLOGY_CONFIG_REL):
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO_ROOT / rel, dst)

            self.assertEqual(validate_project_config_consistency(root), [])

            project_path = root / PROJECT_CONFIG_REL
            data = json.loads(project_path.read_text(encoding="utf-8"))
            data["repos"]["uxor-demo-app"]["docsUrl"] = "https://example.invalid/wrong-demo/"
            project_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

            problems = validate_project_config_consistency(root)
            self.assertTrue(
                any("uxor-demo-app" in p and "demo-app" in p for p in problems),
                f"Expected demo-app drift diagnostic, got: {problems}",
            )

    def test_config_index_detects_unindexed_file_and_broken_consumer(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-config-index-") as tmp:
            root = Path(tmp)
            shutil.copytree(REPO_ROOT / "config", root / "config")
            # Copy referenced files so only our intentional defect fails.
            index_data = json.loads((root / INDEX_CONFIG_REL).read_text(encoding="utf-8"))
            for entry in index_data["files"]:
                for ref in (*entry["docs"], *entry["consumers"], *entry["enforcedBy"]):
                    dst = root / ref
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        dst.write_text("stub\n", encoding="utf-8")

            self.assertEqual(validate_config_index(root), [])

            # Add an unindexed stray file under config/ and break one consumer ref.
            (root / "config" / "project" / "stray.json").write_text("{}\n", encoding="utf-8")
            index_data["files"][0]["consumers"].append("tools/does_not_exist.py")
            (root / INDEX_CONFIG_REL).write_text(json.dumps(index_data, indent=2) + "\n", encoding="utf-8")

            problems = validate_config_index(root)
            self.assertTrue(any("stray.json" in p for p in problems), problems)
            self.assertTrue(any("tools/does_not_exist.py" in p for p in problems), problems)

    def test_loaders_reject_invalid_schema(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uxor-config-bad-") as tmp:
            root = Path(tmp)
            proj = root / PROJECT_CONFIG_REL
            proj.parent.mkdir(parents=True, exist_ok=True)
            proj.write_text('{"version": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "version must be 1"):
                load_project_config(root)

            kit = root / KIT_CONFIG_REL
            kit.write_text('{"version": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "version must be 1"):
                load_kit_config(root)

            inv = root / TEST_INVENTORY_CONFIG_REL
            inv.parent.mkdir(parents=True, exist_ok=True)
            inv.write_text('{"version": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "version must be 1"):
                load_test_inventory_config(root)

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
                        "agy": {"pluginName": "uxor-local"},
                        "generatedPaths": [".mcp.json"],
                        "forbiddenTrackedPaths": [".mcp.json"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "40-character lowercase hex SHA"):
                load_agent_setup_config(root)


if __name__ == "__main__":
    unittest.main()
