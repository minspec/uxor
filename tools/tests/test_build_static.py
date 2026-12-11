"""Exercise the real publication script and fence verifier with a one-recipe tagged repository.

Each producer records the PHP entry points invoked and renders its side of the public URL contract.
Run: python3 -B -m unittest tools/tests/test_build_static.py
"""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"


class BuildStaticTest(unittest.TestCase):
    def _repository(self) -> tuple[Path, object, object, object, object]:
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="uxor-build-static-")))

        def put(rel_path: str, contents: str) -> None:
            target = root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding="utf-8")

        def read(rel_path: str) -> str:
            return (root / rel_path).read_text(encoding="utf-8")

        def run(cmd: list[str], extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
            env = {
                **os.environ,
                "FIXTURE": str(root),
                "PHP": str(root / "php"),
                "COMPOSER_BIN": str(root / "composer"),
                **(extra_env or {}),
            }
            return subprocess.run(cmd, cwd=root, text=True, capture_output=True, env=env, check=False)

        def success(result: subprocess.CompletedProcess[str]) -> None:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        def build(
            out: str,
            flags: list[str] | None = None,
            extra_env: dict[str, str] | None = None,
        ) -> subprocess.CompletedProcess[str]:
            return run(
                [
                    "bash",
                    "tools/build-static.sh",
                    out,
                    "--base-path=/project",
                    "--release-from-tags",
                    "--branch=main",
                    *(flags or []),
                ],
                extra_env,
            )

        (root / "tools/lib").mkdir(parents=True, exist_ok=True)
        for name in ("build-static.sh", "__init__.py", "fence_coverage.py", "lib/__init__.py", "lib/kit.py"):
            shutil.copy2(TOOLS_DIR / name, root / "tools" / name)

        put("button/README.md", '# Button\n\n```twig {"preview":true}\n<button>OK</button>\n```\n')
        put("button/manifest.json", "{}")
        put(
            "composer",
            """#!/bin/sh
set -eu
echo "$*" >> "$FIXTURE/composer-calls"
case "$*" in *--working-dir=*) test -d "$FIXTURE/website";; *) test "$PWD" = "$FIXTURE/test-host";; esac
""",
        )
        put(
            "php",
            """#!/usr/bin/env bash
set -eu
echo "$*" >> "$FIXTURE/php-calls"
case "$1" in
    */website/bin/build) exec bash "$@" ;;
    */tools/sync-test-host) test -d "$FIXTURE/test-host" ;;
    bin/console) exec bash "$@" ;;
    *) exit 1 ;;
esac
""",
        )
        for binary in ("php", "composer"):
            os.chmod(root / binary, 0o755)

        put(
            "website/bin/build",
            """set -eu
dir=$1
mkdir -p "$dir/r/button" "$dir/website-assets"
echo '<link rel="stylesheet" href="/project/website-assets/site.css"><a href="/project/r/button/">Button</a>' > "$dir/index.html"
base=/project
if [ -f "$FIXTURE/bad-frame" ]; then base=; fi
for theme in light dark; do
    echo "<iframe src=\\"$base/preview/button/default/$theme/\\"></iframe>"
done > "$dir/r/button/index.html"
echo '# Button' > "$dir/r/button.md"
cat > "$dir/sitemap.xml" <<'XML'
<urlset>
<url><loc>https://example.com/project/</loc></url>
<url><loc>https://example.com/project/r/button/</loc></url>
</urlset>
XML
echo '[Button](https://example.com/project/r/button.md)' > "$dir/llms.txt"
printf '# Full corpus\\n\\n- Website: https://example.com/project/\\n' > "$dir/llms-full.txt"
printf 'User-agent: *\\nAllow: /\\nDisallow: /project/preview/\\n\\nSitemap: https://example.com/project/sitemap.xml\\n' > "$dir/robots.txt"
echo '{"name":"Project","recipes":[{"name":"button"}]}' > "$dir/recipes.json"
echo 'website CSS' > "$dir/website-assets/site.css"
if [ -f "$FIXTURE/retired-guide" ]; then mkdir "$dir/retired"; echo guide > "$dir/retired/index.html"; echo '# Retired' > "$dir/retired.md"; fi
if [ -f "$FIXTURE/leak" ]; then mkdir "$dir/assets"; fi
""",
        )
        put("test-host/config/packages/symfonycasts_tailwind.yaml", "    binary_version: v4.3.5\n")
        put(
            "test-host/bin/console",
            """set -eu
if [ "$1" != app:export-static ]; then exit 0; fi
dir=$2
mkdir -p "$dir/assets"
echo '{}' > "$dir/assets/manifest.json"
for theme in light dark; do
    mkdir -p "$dir/preview/button/default/$theme"
    echo "$theme button" > "$dir/preview/button/default/$theme/index.html"
    if [ "$theme" = light ]; then echo '<meta name="robots" content="noindex">' >> "$dir/preview/button/default/$theme/index.html"; fi
done
if [ -n "${EXPORT_ALSO:-}" ]; then cp -R "$EXPORT_ALSO" "$dir/"; fi
""",
        )

        success(run(["git", "init", "-q", "--initial-branch=main"]))
        success(
            run(
                [
                    "git",
                    "-c",
                    "user.name=test",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "-c",
                    "tag.gpgSign=false",
                    "commit",
                    "--allow-empty",
                    "-qm",
                    "release",
                ]
            )
        )
        success(run(["git", "-c", "tag.gpgSign=false", "tag", "1.2.3"]))
        return root, put, read, build, success

    @staticmethod
    def _published(root: Path, out: str) -> list[str]:
        """What a build left in an output directory, without dot-prefixed staging and backup directories."""
        with os.scandir(root / out) as entries:
            return sorted(entry.name for entry in entries if not entry.name.startswith("."))

    def test_website_and_runtime_build_independently_and_publish_matching_urls_at_release_tag(self) -> None:
        root, put, read, build, success = self._repository()

        put("retired-guide", "")
        put("out/notes.txt", "unrelated output")
        success(build("out", ["--website-only"]))
        self.assertNotRegex(read("php-calls") + read("composer-calls"), r"sync-test-host|bin/console|tailwind")
        self.assertRegex(read("php-calls"), r"--release=1\.2\.3 .*--latest-release=1\.2\.3")
        self.assertTrue((root / "out/retired/index.html").exists())
        self.assertFalse((root / "out/preview").exists())

        put("bad-frame", "")
        invalid = build("out", ["--website-only"])
        self.assertNotEqual(invalid.returncode, 0)
        self.assertRegex(invalid.stderr, r"missing preview iframe")
        self.assertRegex(read("out/r/button/index.html"), r"/project/preview/")
        (root / "bad-frame").unlink()

        put("leak", "")
        collision = build("out", ["--website-only"])
        self.assertNotEqual(collision.returncode, 0)
        self.assertRegex(collision.stderr, r"website wrote into a runtime export path")
        (root / "leak").unlink()
        (root / "retired-guide").unlink()

        success(build("out"))
        self.assertEqual(read("out/notes.txt"), "unrelated output")
        self.assertFalse((root / "out/retired.md").exists())
        self.assertFalse((root / "out/retired").exists())
        self.assertEqual(read("out/website-assets/site.css"), "website CSS\n")
        self.assertEqual(read("out/assets/manifest.json"), "{}\n")
        self.assertEqual(read("out/preview/button/default/dark/index.html"), "dark button\n")

        (root / "website").rename(root / "website-unavailable")
        put("php-calls", "")
        success(build("out", ["--runtime-only"]))
        self.assertNotRegex(read("php-calls"), r"website/bin/build")
        self.assertEqual(read("out/website-assets/site.css"), "website CSS\n")

        put("unowned/assets/private.txt", "keep")
        occupied = build("unowned", ["--runtime-only"])
        self.assertNotEqual(occupied.returncode, 0)
        self.assertRegex(occupied.stderr, r"existing path is not owned")
        self.assertEqual(read("unowned/assets/private.txt"), "keep")

    def test_runtime_build_publishes_its_assets_and_previews_alone(self) -> None:
        root, _put, read, build, success = self._repository()
        success(build("out", ["--runtime-only"]))
        self.assertEqual(self._published(root, "out"), ["assets", "preview"])
        self.assertEqual(read("out/.uxor-output-runtime"), "assets\npreview\n")

    def test_runtime_build_stops_when_export_writes_tree_besides_assets_and_preview(self) -> None:
        root, put, _read, build, _success = self._repository()
        put("unexpected-tree/index.html", "<h1>Extra</h1>\n")
        extra = build("out", ["--runtime-only"], {"EXPORT_ALSO": str(root / "unexpected-tree")})
        self.assertNotEqual(extra.returncode, 0, extra.stdout + extra.stderr)
        self.assertRegex(extra.stderr, re.compile(r"the runtime wrote outside its export paths: unexpected-tree$", re.MULTILINE))
        self.assertEqual(self._published(root, "out"), [], "nothing is published")

    def test_rebuild_with_unexpected_runtime_inventory_entry_asks_for_fresh_directory(self) -> None:
        root, put, read, build, _success = self._repository()
        put("out/assets/manifest.json", "{}\n")
        put("out/preview/button/default/light/index.html", "light button\n")
        put("out/unexpected-tree/index.html", "<h1>Extra</h1>\n")
        put("out/.uxor-output-runtime", "assets\npreview\nunexpected-tree\n")
        before = self._published(root, "out")
        rebuilt = build("out", ["--runtime-only"])
        log = rebuilt.stdout + rebuilt.stderr
        self.assertNotEqual(rebuilt.returncode, 0, log)
        self.assertRegex(log, r"unexpected inventory entry", log)
        self.assertRegex(log, r"fresh output directory", log)
        self.assertEqual(self._published(root, "out"), before, "the existing output is left as it was")
        self.assertEqual(read("out/.uxor-output-runtime"), "assets\npreview\nunexpected-tree\n")


if __name__ == "__main__":
    unittest.main()
