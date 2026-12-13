"""Repository verification documentation, archive link, companion policy, and relative link checks.

Run: python3 -B -m unittest tools/tests/test_verification_docs.py
"""

from collections.abc import Callable
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

from tools.check_companions import (
    ALLOWED_LIVE_HOSTS,
    COMPANION_POLICY,
    companion_docs_policy_problems,
    expand_packagist_p2_versions,
    load_tracked_markdown,
    parse_stable_semver,
    validate_companion_live_state,
)
from tools.check_kit_archive import parse_tar_entries
from tools.ci.plan_lanes import LANES
from tools.lib.kit import REPO_ROOT, load_strict_json, read_utf8
from tools.lib.markdown import broken_relative_markdown_links, scan_markdown

_MOVING_REF_URL_RE = re.compile(
    r"https?://(?:github\.com/minspec/uxor/(?:blob|tree|raw)|raw\.githubusercontent\.com/minspec/uxor)/"
    r"(?:main|master|dev|HEAD)(?:/|\b)",
    re.IGNORECASE,
)
_INLINE_LINK_RE = re.compile(r"!?\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))")
_EXTERNAL_OR_FRAGMENT_RE = re.compile(r"^(?:[#?]|//|[a-z][a-z0-9+.-]*:)", re.IGNORECASE)


def _moving_ref_violations(files: list[tuple[str, str]]) -> list[str]:
    violations: list[str] = []
    for path, text in files:
        for match in _MOVING_REF_URL_RE.finditer(text):
            violations.append(f"{path}: {match.group(0)}")
    return violations


class VerificationDocsTest(unittest.TestCase):
    def _clone_inventory_checkout(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="uxor-inventory-test-")
        self.addCleanup(tmp.cleanup)
        checkout = Path(tmp.name) / "checkout"
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", str(REPO_ROOT), str(checkout)],
            check=True,
            capture_output=True,
        )
        tracked_tools = subprocess.run(
            ["git", "ls-files", "-z", "--", "tools/"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split("\0")
        overlay = {
            "tools/__init__.py",
            "tools/lib/__init__.py",
            "tools/lib/kit.py",
            "tools/test_inventory.py",
            "config/tests/inventory.json",
            "docs/TEST-INVENTORY.md",
            "FOR-AGENTS.md",
            *(rel for rel in tracked_tools if rel and (REPO_ROOT / rel).is_file()),
        }
        for rel in sorted(overlay):
            dest = checkout / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / rel, dest)
        return checkout

    def test_test_inventory_diagnoses_missing_cited_tool_script(self) -> None:
        checkout = self._clone_inventory_checkout()

        def _verify() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, "-I", "-B", "tools/test_inventory.py"],
                cwd=checkout,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

        baseline = _verify()
        self.assertEqual(baseline.returncode, 0, baseline.stderr)

        checks = ("tools/security_policy.py", "tools/tests/ci-changes.sh")
        for rel in checks:
            (checkout / rel).unlink()

        absent = _verify()
        self.assertNotEqual(absent.returncode, 0, "inventory verification rejects missing cited scripts")
        for rel in checks:
            self.assertIn(rel, absent.stderr, f"the diagnostic names {rel}:\n{absent.stderr}")

    def test_test_inventory_names_uncited_browser_spec_or_test_host_phpunit_class(self) -> None:
        checkout = self._clone_inventory_checkout()

        def _verify() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, "-I", "-B", "tools/test_inventory.py"],
                cwd=checkout,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

        self.assertEqual(_verify().returncode, 0, "the inventory cites every test of the checkout")

        # a lab spec, a spec whose name is a word of the inventory's prose, and a test host test class, none of them cited
        (checkout / "tests/e2e/lab.uncited.spec.ts").write_text("", encoding="utf-8")
        (checkout / "tests/e2e/states.spec.ts").write_text("", encoding="utf-8")
        uncited_php = checkout / "test-host/tests/Uncited/UncitedTest.php"
        uncited_php.parent.mkdir(parents=True, exist_ok=True)
        uncited_php.write_text("<?php\n", encoding="utf-8")

        result = _verify()
        self.assertNotEqual(result.returncode, 0, "an uncited test fails the inventory")
        for rel in ("tests/e2e/lab.uncited.spec.ts", "tests/e2e/states.spec.ts", "test-host/tests/Uncited/UncitedTest.php"):
            self.assertIn(f"{rel} is cited nowhere", result.stderr, f"the diagnostic names {rel}:\n{result.stderr}")

    def test_kit_archive_contains_relative_inline_link_and_image_targets_of_entry_pages(self) -> None:
        tar_buffer = subprocess.run(
            ["git", "archive", "--format=tar", "HEAD"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
        ).stdout
        members: set[str] = set()
        for entry in parse_tar_entries(tar_buffer):
            name = entry["name"]
            members.add(name)
            members.add(name.rstrip("/"))
            if entry["typeflag"] == "5":
                members.add(name.rstrip("/") + "/")

        broken: list[str] = []
        for path in ("README.md", "INSTALL.md"):
            self.assertIn(path, members, f"{path} ships in the archive")
            markdown = read_utf8(REPO_ROOT / path)
            for match in _INLINE_LINK_RE.finditer(markdown):
                target = match.group(1) if match.group(1) is not None else match.group(2)
                if _EXTERNAL_OR_FRAGMENT_RE.match(target) is not None:
                    continue
                rel_part = urllib.parse.unquote(re.split(r"[?#]", target, maxsplit=1)[0])
                base_dir = posixpath.dirname(path) or "."
                destination = posixpath.normpath(f"{base_dir}/{rel_part}")
                if destination not in members and f"{destination}/" not in members:
                    broken.append(f"{path} → {target}")
        self.assertEqual(broken, [], "relative links and images work when browsing the distribution archive")

    def test_top_level_readme_security_claims_stay_aligned_with_layouts_csp_and_trusted_input(self) -> None:
        base_layout = read_utf8(REPO_ROOT / "layouts/templates/layouts/base.html.twig")
        has_inline_layout_script = (
            re.search(r"<script\b", base_layout) is not None or re.search(r"importmap\s*\(", base_layout) is not None
        )
        self.assertTrue(has_inline_layout_script, "layouts/base.html.twig still carries the inline theme/importmap scripts")

        text = read_utf8(REPO_ROOT / "README.md")
        self.assertNotRegex(
            text,
            re.compile(r"(?<!component )recipes emit (?:zero|no) inline scripts", re.IGNORECASE),
            "README.md must scope inline-script claims to component recipes rather than all recipes",
        )
        self.assertRegex(text, r"csp_script_nonce", "README.md must disclose layouts CSP nonce setup")
        self.assertRegex(text, r"layouts/README\.md#content-security-policy", "README.md must link to the layouts CSP contract")
        self.assertRegex(
            text,
            re.compile(r"trusted input", re.IGNORECASE),
            "README.md must disclose the trusted-input boundary for props and attribute names",
        )
        self.assertRegex(
            text,
            r"INSTALL\.md#security-and-trusted-input",
            "README.md must link trusted-input guidance inside the shipped archive",
        )

    def test_shipped_kit_archive_markdown_contains_no_moving_ref_links(self) -> None:
        tar_buffer = subprocess.run(
            ["git", "archive", "--format=tar", "HEAD"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
        ).stdout
        archived_markdown: list[tuple[str, str]] = []
        for entry in parse_tar_entries(tar_buffer):
            if entry["typeflag"] == "0" and entry["name"].endswith(".md") and entry["content"] is not None:
                archived_markdown.append((entry["name"], entry["content"].decode("utf-8")))
        self.assertTrue(any(name == "README.md" for name, _ in archived_markdown), "README.md is checked from archive")
        self.assertTrue(any(name == "INSTALL.md" for name, _ in archived_markdown), "INSTALL.md is checked from archive")

        # Also check working-tree README.md and INSTALL.md before commit so local edits fail immediately.
        working_entry_docs = [(name, read_utf8(REPO_ROOT / name)) for name in ("README.md", "INSTALL.md")]
        self.assertEqual(
            _moving_ref_violations(working_entry_docs),
            [],
            "working-tree shipped entry docs must not link moving refs",
        )
        self.assertEqual(
            _moving_ref_violations(archived_markdown),
            [],
            "exported archive markdown must not link moving refs",
        )

        samples = (
            "https://github.com/minspec/uxor/blob/main/FOR-AGENTS.md",
            "https://github.com/minspec/uxor/raw/main/docs/RECIPES.md",
            "https://github.com/minspec/uxor/blob/dev/docs/GUIDE.md",
            "https://github.com/minspec/uxor/blob/HEAD/SECURITY.md",
            "https://raw.githubusercontent.com/minspec/uxor/main/docs/RECIPES.md",
            "https://raw.githubusercontent.com/minspec/uxor/dev/FOR-AGENTS.md",
            "https://raw.githubusercontent.com/minspec/uxor/HEAD/INSTALL.md",
        )
        for url in samples:
            hits = _moving_ref_violations([("README.md", f"See [doc]({url}).\n")])
            self.assertEqual(len(hits), 1, f"expected moving-ref rejection for {url}")

    def test_companion_tooling_docs_bind_identity_disclosure_and_boundaries_without_volatile_pins(self) -> None:
        volatile_keys = (
            "pinnedSha",
            "bundledReference",
            "expectedMateTools",
            "expectedBins",
            "expectedPluginClass",
            "capabilitiesPath",
            "bundledIndexPath",
            "provenancePatterns",
        )
        for entry in COMPANION_POLICY:
            for key in volatile_keys:
                self.assertNotIn(
                    key,
                    entry,
                    f'config/project/companions.json entry {entry["packageName"]} must not carry volatile pin "{key}"',
                )
        self.assertNotIn(
            "raw.githubusercontent.com",
            ALLOWED_LIVE_HOSTS,
            "live companion checks must not scrape raw companion repository files",
        )

        docs_by_path = load_tracked_markdown(REPO_ROOT)
        self.assertIn("AGENTS.md", docs_by_path, "tracked Markdown scan includes AGENTS.md")
        self.assertIn("INSTALL.md", docs_by_path, "tracked Markdown scan includes INSTALL.md")
        self.assertIn("SECURITY.md", docs_by_path, "tracked Markdown scan includes SECURITY.md")
        self.assertEqual(companion_docs_policy_problems(docs_by_path), [])

        def _mutate(path: str, transform: Callable[[str], str]) -> str:
            copy_docs = dict(docs_by_path)
            copy_docs[path] = transform(copy_docs[path])
            return "\n".join(companion_docs_policy_problems(copy_docs))

        self.assertRegex(
            _mutate("INSTALL.md", lambda s: s.replace("https://github.com/minspec/uxor-companion", "https://example.invalid")),
            r"row for minspec/uxor-companion missing canonical source",
        )
        self.assertRegex(
            _mutate("INSTALL.md", lambda s: s.replace("https://packagist.org/packages/minspec/symple", "https://example.invalid")),
            r"row for minspec/symple missing Packagist registry",
        )
        self.assertRegex(
            _mutate(
                "INSTALL.md",
                lambda s: s.replace("https://github.com/minspec/uxor-companion/security/advisories/new", "__SWAP__", 1)
                .replace(
                    "https://github.com/minspec/symple/security/advisories/new",
                    "https://github.com/minspec/uxor-companion/security/advisories/new",
                    1,
                )
                .replace("__SWAP__", "https://github.com/minspec/symple/security/advisories/new", 1),
            ),
            r"row for minspec/uxor-companion missing private security disclosure",
            "swapping URLs across companion rows must fail structural per-row verification",
        )
        self.assertRegex(
            _mutate(
                "SECURITY.md",
                lambda s: s.replace("https://github.com/minspec/uxor-companion/security/advisories/new", "https://example.invalid"),
            ),
            r"entry for minspec/uxor-companion missing private security disclosure",
        )
        self.assertRegex(
            _mutate(
                "SECURITY.md",
                lambda s: s.replace(
                    "https://github.com/minspec/uxor-companion/security/advisories/new",
                    "https://evil.example/?next=https://github.com/minspec/uxor-companion/security/advisories/new",
                ),
            ),
            r"entry for minspec/uxor-companion missing private security disclosure",
        )
        self.assertRegex(_mutate("INSTALL.md", lambda s: s.replace("--no-dev", "removed")), r"boundary/trust field")
        self.assertRegex(_mutate("INSTALL.md", lambda s: s.replace("--trust-project-code", "removed")), r"boundary/trust field")
        self.assertRegex(
            _mutate("INSTALL.md", lambda s: s.replace("all-in-one `require-dev` starter", "no install-time Composer plugin", 1)),
            r"falsely claims no install-time Composer plugin",
        )
        self.assertEqual(
            _mutate("FOR-AGENTS.md", lambda s: f"{s}\nMate tools (`uxor_plan`).\n"),
            "",
            "companion Mate tool inventories belong to the companion repository and must not fail kit checks",
        )
        self.assertRegex(
            _mutate("README.md", lambda s: f"{s}\nUse the version-matched bundled references.\n"),
            r"version-matched",
        )
        self.assertRegex(
            _mutate("docs/TESTING.md", lambda _s: "Install `minspec/symple` to run browser diagnostics.\n"),
            r"without linking its trust/security handoff",
        )
        self.assertRegex(
            _mutate("AGENTS.md", lambda _s: "Install `minspec/symple` for Mago.\n"),
            r"AGENTS\.md advertises executable companion tooling without linking",
        )

    def test_static_companion_live_readiness_validator_verifies_packagist_semver_and_pvr(self) -> None:
        symple = next((entry for entry in COMPANION_POLICY if entry["packageName"] == "minspec/symple"), None)
        uxor_companion = next((entry for entry in COMPANION_POLICY if entry["packageName"] == "minspec/uxor-companion"), None)
        self.assertIsNotNone(symple)
        self.assertIsNotNone(uxor_companion)
        assert symple is not None and uxor_companion is not None

        self.assertEqual(parse_stable_semver("0.1.0"), [0, 1, 0, 0])
        self.assertEqual(parse_stable_semver("v1.2.3"), [1, 2, 3, 0])
        self.assertIsNone(parse_stable_semver("dev-main"))
        self.assertIsNone(parse_stable_semver("0.1.0-beta1"))
        self.assertEqual(
            [
                [v.get("version"), (v.get("source") or {}).get("url")]
                for v in expand_packagist_p2_versions(
                    [
                        {"version": "0.1.1", "source": {"url": "https://github.com/minspec/symple.git"}},
                        {"version": "0.1.0"},
                    ]
                )
            ],
            [
                ["0.1.1", "https://github.com/minspec/symple.git"],
                ["0.1.0", "https://github.com/minspec/symple.git"],
            ],
        )

        valid_symple = {
            "packagistJson": {
                "package": {
                    "name": "minspec/symple",
                    "repository": "https://github.com/minspec/symple.git",
                    "abandoned": False,
                }
            },
            "packagistP2Json": {
                "packages": {
                    "minspec/symple": [
                        {"version": "0.1.0", "source": {"url": "https://github.com/minspec/symple.git"}},
                    ]
                }
            },
            "privateReportingJson": {"enabled": True},
        }
        self.assertEqual(validate_companion_live_state(symple, valid_symple), [])

        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {
                        **valid_symple,
                        "packagistJson": {"package": {**valid_symple["packagistJson"]["package"], "name": "minspec/other-package"}},
                    },
                )
            ),
            r'Packagist package name is "minspec/other-package"',
        )
        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {
                        **valid_symple,
                        "packagistJson": {
                            "package": {**valid_symple["packagistJson"]["package"], "repository": "https://github.com/minspec/other.git"}
                        },
                    },
                )
            ),
            r"Packagist repository is",
        )
        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {
                        **valid_symple,
                        "packagistJson": {"package": {**valid_symple["packagistJson"]["package"], "abandoned": True}},
                    },
                )
            ),
            r"marked abandoned",
        )
        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {**valid_symple, "packagistP2Json": {"packages": {"minspec/symple": []}}},
                )
            ),
            r"publishes no releases",
        )
        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {
                        **valid_symple,
                        "packagistP2Json": {
                            "packages": {
                                "minspec/symple": [
                                    {"version": "dev-main", "source": {"url": "https://github.com/minspec/symple.git"}},
                                    {"version": "0.2.0-beta1", "source": {"url": "https://github.com/minspec/symple.git"}},
                                ]
                            }
                        },
                    },
                )
            ),
            r"no published stable Packagist release from https://github\.com/minspec/symple",
        )
        self.assertRegex(
            "\n".join(
                validate_companion_live_state(
                    symple,
                    {
                        **valid_symple,
                        "packagistP2Json": {
                            "packages": {
                                "minspec/symple": [
                                    {"version": "0.1.0", "source": {"url": "https://github.com/minspec/uxor.git"}},
                                ]
                            }
                        },
                    },
                )
            ),
            r"no published stable Packagist release from https://github\.com/minspec/symple",
        )
        self.assertRegex(
            "\n".join(validate_companion_live_state(symple, {**valid_symple, "packagistJson": None})),
            r"Packagist package metadata unavailable",
        )
        self.assertRegex(
            "\n".join(validate_companion_live_state(symple, {**valid_symple, "privateReportingJson": {"enabled": False}})),
            r"private vulnerability reporting is not enabled",
        )

        valid_uxor_companion = {
            "packagistJson": {"package": {"name": "minspec/uxor-companion", "repository": "https://github.com/minspec/uxor-companion"}},
            "packagistP2Json": {
                "packages": {
                    "minspec/uxor-companion": [
                        {"version": "0.1.0", "source": {"url": "https://github.com/minspec/uxor-companion.git"}},
                    ]
                }
            },
            "privateReportingJson": {"enabled": True},
        }
        self.assertEqual(validate_companion_live_state(uxor_companion, valid_uxor_companion), [])

    def test_tracked_markdown_relative_links_and_heading_anchors_resolve_across_repository(self) -> None:
        docs_by_path = load_tracked_markdown(REPO_ROOT)
        self.assertEqual(
            broken_relative_markdown_links(
                docs_by_path,
                file_exists=lambda rel: (REPO_ROOT / rel).exists(),
                read_file=lambda rel: read_utf8(REPO_ROOT / rel),
            ),
            [],
        )

        broken_file = {"docs/a.md": "See [missing](missing.md).\n"}
        self.assertRegex(
            "\n".join(
                broken_relative_markdown_links(broken_file, file_exists=lambda _p: False, read_file=lambda _p: "")
            ),
            r"missing target docs/missing\.md",
        )

        broken_anchor = {
            "docs/a.md": "See [section](b.md#does-not-exist).\n",
            "docs/b.md": "# Guide\n\n## Real Section\n",
        }
        self.assertRegex(
            "\n".join(
                broken_relative_markdown_links(broken_anchor, file_exists=lambda _p: False, read_file=lambda _p: "")
            ),
            r"missing anchor #does-not-exist in docs/b\.md",
        )

    def test_ci_reference_and_synced_guides_stay_aligned_with_workflows_lanes_and_pages(self) -> None:
        ci_doc = read_utf8(REPO_ROOT / "docs/CI.md")
        contributing = read_utf8(REPO_ROOT / "CONTRIBUTING.md")

        for wf in sorted((REPO_ROOT / ".github/workflows").glob("*.yml")):
            self.assertIn(wf.name, ci_doc, f"docs/CI.md must document workflow {wf.name}")
        for lane in LANES:
            self.assertRegex(ci_doc, rf"(?<![\w-]){re.escape(lane)}(?![\w-])", f"docs/CI.md must document CI lane {lane}")

        self.assertIn("tools/check", contributing, "CONTRIBUTING.md must reference tools/check")
        self.assertIn("tools/check", ci_doc, "docs/CI.md must reference tools/check")
        self.assertEqual(_moving_ref_violations([("docs/CI.md", ci_doc)]), [], "docs/CI.md must not link moving refs")

        guides = load_strict_json(REPO_ROOT / "website/resources/guides.json")
        self.assertIsInstance(guides, dict)
        descriptions: dict[str, str] = {}
        for slug, entry in guides.items():
            rel_file = entry["file"]
            self.assertTrue((REPO_ROOT / rel_file).is_file(), f"guides.json {slug}: missing file {rel_file}")
            audience = entry.get("audience", "consumer")
            self.assertIn(audience, ("consumer", "contributor"), f"guides.json {slug}: invalid audience {audience!r}")
            description = entry["description"]
            self.assertLessEqual(len(description), 160, f"guides.json {slug}: description exceeds 160 chars")
            descriptions[slug] = description

            selected = subprocess.run(
                ["bash", "tools/ci-changes.sh"],
                cwd=REPO_ROOT,
                input=f"{rel_file}\n",
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            self.assertRegex(
                selected,
                re.compile(r"^static-site=true$", re.MULTILINE),
                f"guides.json {slug} ({rel_file}) must select static-site",
            )
            self.assertRegex(
                selected,
                re.compile(r"^contrast=true$", re.MULTILINE),
                f"guides.json {slug} ({rel_file}) must select contrast",
            )

            mermaid_blocks: list[int] = []
            scan_markdown(
                read_utf8(REPO_ROOT / rel_file),
                on_code_block=lambda block: mermaid_blocks.append(block["start_line"])
                if block["words"] and block["words"][0].lower() == "mermaid"
                else None,
                include_do_not=True,
            )
            self.assertEqual(mermaid_blocks, [], f"guides.json {slug} ({rel_file}) must not use raw mermaid fences")

        self.assertEqual(len(set(descriptions.values())), len(descriptions), "guides.json descriptions must be unique")

    def test_bundled_kit_guides_omit_unversioned_pages_agent_indexes(self) -> None:
        omit_re = re.compile(r"\n?<!--\s*bundle:omit:start\s*-->(.*?)<!--\s*bundle:omit:end\s*-->\n?", re.S)
        unversioned_re = re.compile(r"https://minspec\.github\.io/uxor/(?:llms(?:-full)?\.txt|recipes\.json)\b", re.I)
        forbidden_in_omit_re = re.compile(
            r"(?:^#{1,6}\s|security/advisories|trust-project-code|auto-setup|allow-plugins|trusted input)",
            re.M | re.I,
        )
        bundled_guides = [
            "README.md",
            "INSTALL.md",
            "FOR-AGENTS.md",
            "docs/GUIDE.md",
            "docs/APPLICATION-TESTING.md",
            "docs/RECIPES.md",
            "docs/PROJECT-AGENTS-SNIPPET.md",
            "LICENSE",
            "NOTICE",
        ] + sorted(str(p.relative_to(REPO_ROOT)) for p in REPO_ROOT.glob("*/README.md"))

        violations: list[str] = []
        for rel in bundled_guides:
            content = read_utf8(REPO_ROOT / rel)
            for match in omit_re.finditer(content):
                block = match.group(1)
                if not unversioned_re.search(block):
                    violations.append(f"{rel}: bundle:omit block has no unversioned Pages agent index URL")
                bad = forbidden_in_omit_re.search(block)
                if bad:
                    violations.append(f"{rel}: bundle:omit block must not suppress headings or security/trust text ({bad.group(0)!r})")
            stripped = omit_re.sub("\n", content)
            for match in unversioned_re.finditer(stripped):
                violations.append(f"{rel}: {match.group(0)}")
        self.assertEqual(
            violations,
            [],
            "bundled guides must narrowly wrap unversioned GitHub Pages llms.txt/recipes.json links in bundle:omit markers",
        )

    def test_changelog_release_headings_match_comparison_links(self) -> None:
        changelog = read_utf8(REPO_ROOT / "CHANGELOG.md")
        headings = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
        self.assertTrue(headings, "CHANGELOG.md must declare at least one release heading")
        links = dict(re.findall(r"^\[([^\]]+)\]:\s*(\S+)\s*$", changelog, re.M))
        self.assertIn("Unreleased", links, "CHANGELOG.md must define an [Unreleased] comparison link")
        self.assertTrue(
            links["Unreleased"].endswith(f"/compare/{headings[0]}...HEAD"),
            f"[Unreleased] must compare from latest heading {headings[0]}, got {links['Unreleased']}",
        )
        for index, version in enumerate(headings):
            self.assertIn(version, links, f"CHANGELOG.md missing comparison link for [{version}]")
            if index + 1 < len(headings):
                prev = headings[index + 1]
                self.assertTrue(
                    links[version].endswith(f"/compare/{prev}...{version}"),
                    f"[{version}] must compare {prev}...{version}, got {links[version]}",
                )


if __name__ == "__main__":
    unittest.main()
