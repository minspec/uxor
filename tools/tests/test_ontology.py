"""Unit and live-repository tests for config/project/ontology.json, tools/lib/ontology.py, and tools/ontology.py.

Run: python3 -B -m unittest tools/tests/test_ontology.py
"""

import copy
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any
import unittest

from tools.lib.kit import REPO_ROOT, read_utf8
from tools.lib.ontology import (
    load_ontology,
    matches_path_pattern,
    render_llms_ontology_lines,
    render_ontology_doc,
    scan_repository,
    validate_ontology,
)


class OntologyTest(unittest.TestCase):
    def _make_fixture(self) -> tuple[Path, dict[str, Any]]:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-ontology-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)

        def _write(rel: str, content: str) -> None:
            full = root / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")

        _write("manifest.json", "{}")
        _write("test-host/README.md", "# Test host\n")
        _write("website/index.html", "<h1>Docs</h1>\n")
        ontology: dict[str, Any] = {
            "version": 1,
            "authority": "Maintainers",
            "stabilityRule": "Low-entropy carrier: change only by dedicated maintainer-ratified amendment.",
            "amendmentRule": "Edit config/project/ontology.json and regenerate docs/ONTOLOGY.md.",
            "boundaries": [
                {"id": "kit-vs-host", "title": "Kit vs. test host", "rule": "Keep kit and test host separate.", "public": True},
                {"id": "ports-vs-adapters", "title": "Ports vs. adapters", "rule": "Keep ports pure and adapters thin.", "public": False},
            ],
            "terms": [
                {
                    "id": "kit",
                    "term": "UXor kit",
                    "kind": "deliverable",
                    "public": True,
                    "location": "manifest.json",
                    "inKitArchive": True,
                    "definition": "The shipped kit.",
                    "aliases": ["kit"],
                    "relations": [{"type": "verified_by", "target": "test-host"}],
                    "not": [{"prior": "internal test harness", "use": "test-host"}],
                },
                {
                    "id": "test-host",
                    "term": "test host",
                    "kind": "internal",
                    "public": False,
                    "location": "test-host",
                    "inKitArchive": False,
                    "definition": "Internal fixture host.",
                    "aliases": [],
                    "relations": [{"type": "verifies", "target": "kit"}],
                    "not": [{"prior": "the shipped kit", "use": "kit"}],
                },
                {
                    "id": "website",
                    "term": "documentation website",
                    "kind": "deliverable",
                    "public": True,
                    "location": "website",
                    "inKitArchive": False,
                    "definition": "Static documentation website.",
                    "aliases": [],
                    "relations": [{"type": "documents", "target": "kit"}],
                    "not": [{"prior": "dynamic host", "use": "test-host"}],
                },
            ],
            "banned": [
                {
                    "id": "legacy-demo-dir",
                    "term": "demo/",
                    "pattern": r"(?:^|[\s(`'\"/])demo/",
                    "flags": "",
                    "use": "test-host",
                    "reason": "Collides with public demo app.",
                    "allowPaths": ["fixtures/older/**"],
                    "allowPatterns": [r"https://example\.invalid/demo/"],
                },
                {
                    "id": "legacy-gallery",
                    "term": "gallery",
                    "pattern": r"\bgallery\b",
                    "flags": "i",
                    "use": "website",
                    "reason": "Use documentation website.",
                    "allowPaths": [],
                    "allowPatterns": [],
                },
            ],
            "exemptPaths": ["CHANGELOG.md", "docs/ONTOLOGY.md"],
        }
        return root, ontology

    def test_matches_path_pattern_handles_exact_paths_prefixes_and_recursive_globs(self) -> None:
        self.assertTrue(matches_path_pattern("CHANGELOG.md", "CHANGELOG.md"))
        self.assertFalse(matches_path_pattern("docs/CHANGELOG.md", "CHANGELOG.md"))
        self.assertTrue(matches_path_pattern("fixtures/older/a/b.html", "fixtures/older/**"))
        self.assertFalse(matches_path_pattern("fixtures/other/b.html", "fixtures/older/**"))
        self.assertTrue(matches_path_pattern("fixtures/older/a.html", "fixtures/older/"))

    def test_validate_ontology_catches_missing_locations_broken_relations_and_collisions(self) -> None:
        root, ontology = self._make_fixture()
        self.assertEqual(validate_ontology(ontology, root), [])

        missing_stability = copy.deepcopy(ontology)
        missing_stability["stabilityRule"] = ""
        self.assertRegex("\n".join(validate_ontology(missing_stability, root)), r'missing non-empty "stabilityRule"')

        broken = copy.deepcopy(ontology)
        broken["terms"][0]["location"] = "does/not/exist.json"
        broken["terms"][0]["relations"].append({"type": "verifies", "target": "nonexistent-term"})
        broken["terms"][0]["relations"].append({"type": "loops", "target": "kit"})
        broken["terms"][0]["not"].append({"prior": "bad redirect", "use": "unknown-target"})
        broken["terms"][2]["aliases"] = ["gallery"]

        problems = "\n".join(validate_ontology(broken, root))
        self.assertRegex(problems, r'local location "does/not/exist\.json" does not exist')
        self.assertRegex(problems, r'points to unknown term "nonexistent-term"')
        self.assertRegex(problems, r'must not self-reference "kit"')
        self.assertRegex(problems, r'anti-definition redirect "unknown-target" is not a canonical term id')
        self.assertRegex(problems, r'alias "gallery" collides with banned rule "legacy-gallery"')

    def test_scan_repository_flags_banned_terms_and_respects_exemptions(self) -> None:
        root, ontology = self._make_fixture()
        for rel, content in (
            ("src/clean.md", "See test-host/ and https://example.invalid/demo/page.\n"),
            ("src/bad.md", "Run cd demo/ and open the gallery.\n"),
            ("fixtures/older/legacy.html", '<a href="/demo/old">Old</a>\n'),
            ("CHANGELOG.md", "Renamed demo/ and gallery.\n"),
        ):
            full = root / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content, encoding="utf-8")

        findings = scan_repository(
            ontology,
            root,
            [
                "src/clean.md",
                "src/bad.md",
                "fixtures/older/legacy.html",
                "CHANGELOG.md",
            ],
        )
        self.assertEqual(len(findings), 2)
        self.assertEqual(
            [[f["file"], f["line"], f["ruleId"]] for f in findings],
            [
                ["src/bad.md", 1, "legacy-demo-dir"],
                ["src/bad.md", 1, "legacy-gallery"],
            ],
        )

    def test_render_ontology_doc_and_llms_lines_render_deterministic_docs_and_filter_internal_terms(self) -> None:
        _, ontology = self._make_fixture()
        doc = render_ontology_doc(ontology)
        self.assertRegex(doc, r"<!-- Generated from config/project/ontology\.json by `python3 -I -S -B tools/ontology\.py --write`\.")
        self.assertRegex(doc, r"\*\*Stability:\*\* Low-entropy carrier:")
        self.assertRegex(doc, r"Specimen rule:")
        self.assertRegex(doc, r"\*\*Ports vs\. adapters:\*\* Keep ports pure and adapters thin\.")
        self.assertRegex(doc, r"### test-host")
        self.assertRegex(doc, r"Checked deterministically across tracked repository files by `python3 -I -S -B tools/ontology\.py --check`\.")
        self.assertRegex(doc, r"\| demo/ \| \[test host\]\(#test-host\) \|")

        llms = "\n".join(render_llms_ontology_lines(ontology, "https://example.invalid/docs/ONTOLOGY.md"))
        self.assertRegex(llms, r"## Terminology and boundaries")
        self.assertRegex(llms, r"\*\*Kit vs\. test host:\*\*")
        self.assertNotRegex(llms, r"Ports vs\. adapters")
        self.assertRegex(llms, r"\*\*UXor kit\*\* \(`kit`, ships in kit archive\)")
        self.assertRegex(llms, r"\*\*documentation website\*\* \(`website`, outside kit archive\)")
        self.assertNotRegex(llms, r"\*\*test host\*\* \(`test-host`")

    def test_live_repository_ontology_passes_validation_scan_and_freshness_check(self) -> None:
        ontology = load_ontology(REPO_ROOT)
        self.assertEqual(validate_ontology(ontology, REPO_ROOT), [])
        doc = read_utf8(REPO_ROOT / "docs/ONTOLOGY.md")
        self.assertEqual(doc, render_ontology_doc(ontology))
        self.assertEqual(scan_repository(ontology, REPO_ROOT), [])

        boundaries_by_id = {b["id"]: b for b in ontology["boundaries"]}
        self.assertIn("ports-vs-adapters", boundaries_by_id)
        self.assertFalse(boundaries_by_id["ports-vs-adapters"]["public"])
        self.assertIn(boundaries_by_id["ports-vs-adapters"]["title"], doc)
        llms = "\n".join(render_llms_ontology_lines(ontology, "https://example.invalid/docs/ONTOLOGY.md"))
        self.assertNotIn(boundaries_by_id["ports-vs-adapters"]["title"], llms)

        terms_by_id = {t["id"]: t for t in ontology["terms"]}
        self.assertIn("symple", terms_by_id)
        self.assertNotIn("php-xor", terms_by_id)

        out = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "tools/ontology.py", "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertRegex(out, r"Ontology verified")


if __name__ == "__main__":
    unittest.main()
