"""Build caches across .github/workflows: a build reads (cache-from) only caches some build writes (cache-to).

So no workflow keeps reading a cache that nothing fills any more. A registry cache is matched by its
image (each workflow names it in its `cache` step) and tag; a GitHub Actions cache by its scope.

Run: python3 -m unittest tools/tests/test_workflow_cache.py
"""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github/workflows"

_IMAGE_RE = re.compile(r'^\s*image="([^"]+)"')
_CACHE_LINE_RE = re.compile(r"cache-(from|to)=")
_FORMAT_RE = re.compile(r"format\('([^']*)'((?:,[^,)]+)*)\)")
_ENTRY_RE = re.compile(r"cache-(from|to)=type=(registry|gha),[^\s'\"]*?(ref|scope)=([^,\s'\"]+)")
_EXPR_RE = re.compile(r"\$\{\{\s*([^}]*?)\s*\}\}")
_TAG_SUFFIX_RE = re.compile(r":[^:/]*$")


def _glob_matches(pattern: str, value: str) -> bool:
    escaped = re.escape(pattern).replace(r"\*", ".*")
    return re.fullmatch(escaped, value) is not None


class WorkflowCacheTest(unittest.TestCase):
    def _resolve(self, value: str, image: str | None, file_name: str) -> str:
        text = _EXPR_RE.sub(r"\1", value)
        if "steps.cache.outputs.image" in text:
            self.assertTrue(
                image,
                f"{file_name}: a cache names steps.cache.outputs.image, but no step with id: cache sets image=",
            )
            text = text.replace("steps.cache.outputs.image", image)
        text = text.replace("steps.cache.outputs.tag", "*")
        text = re.sub(r"github\.ref(_name)?", "*", text)
        return text

    def _caches(self) -> list[dict]:
        found: list[dict] = []
        for path in sorted(WORKFLOWS_DIR.iterdir()):
            if not path.name.endswith(".yml"):
                continue
            lines = path.read_text(encoding="utf-8").split("\n")
            image = next((m.group(1) for line in lines if (m := _IMAGE_RE.search(line))), None)
            for idx, line in enumerate(lines):
                if not _CACHE_LINE_RE.search(line):
                    continue
                text = line
                fmt = _FORMAT_RE.search(line)
                if fmt:
                    args = [arg.strip() for arg in fmt.group(2).split(",")[1:]]
                    text = re.sub(r"\{(\d)\}", lambda m: args[int(m.group(1))], fmt.group(1))
                entry = _ENTRY_RE.search(self._resolve(text, image, path.name))
                self.assertIsNotNone(entry, f"{path.name}:{idx + 1}: a cache this test cannot read: {line.strip()}")
                found.append(
                    {
                        "file": path.name,
                        "line": idx + 1,
                        "kind": entry.group(1),
                        "type": entry.group(2),
                        "key": entry.group(4),
                    }
                )
        return found

    def test_every_build_reads_only_caches_some_build_writes(self) -> None:
        all_caches = self._caches()
        writes = [c for c in all_caches if c["kind"] == "to"]
        self.assertGreater(len(writes), 0, "no workflow writes a build cache")
        problems = []
        for reader in (c for c in all_caches if c["kind"] == "from"):
            matched = any(
                writer["type"] == reader["type"]
                and (_glob_matches(writer["key"], reader["key"]) or writer["key"] == reader["key"])
                for writer in writes
            )
            if not matched:
                problems.append(
                    f"{reader['file']}:{reader['line']} reads {reader['type']} {reader['key']}, which no cache-to writes"
                )
        self.assertEqual(problems, [])

    def test_registry_cache_every_workflow_reads_is_the_one_ci_names(self) -> None:
        images = {
            _TAG_SUFFIX_RE.sub("", c["key"])
            for c in self._caches()
            if c["type"] == "registry"
        }
        self.assertEqual(len(images), 1, ", ".join(sorted(images)))


if __name__ == "__main__":
    unittest.main()
