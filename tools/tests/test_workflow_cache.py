"""Build caches across .github/workflows: a build reads (cache-from) only caches some build writes (cache-to).

So no workflow keeps reading a cache that nothing fills any more. A registry cache is matched by its
image (each workflow names it in its `cache` step) and tag; a GitHub Actions cache by its scope.

Run: python3 -m unittest tools/tests/test_workflow_cache.py
"""

from pathlib import Path
import re
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.lib.workflow_yaml import (  # noqa: E402
    MappingNode,
    ScalarNode,
    SequenceNode,
    iter_scalar_slots,
    mapping_get,
    node_line,
    parse_workflow_yaml,
)

WORKFLOWS_DIR = REPO_ROOT / ".github/workflows"

_IMAGE_RE = re.compile(r'^\s*image="([^"]+)"')
_CACHE_LINE_RE = re.compile(r"cache-(from|to)=")
_FORMAT_RE = re.compile(r"format\('([^']*)'((?:,[^,)]+)*)\)")
_ENTRY_RE = re.compile(r"cache-(from|to)=type=(registry|gha),[^\s'\"]*?(ref|scope)=((?:\$\{[^}]+\}|[^,\s'\"])+)")
_EXPR_RE = re.compile(r"\$\{\{\s*([^}]*?)\s*\}\}")
_SHELL_VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_TAG_SUFFIX_RE = re.compile(r":[^:/]*$")


def _glob_matches(pattern: str, value: str) -> bool:
    escaped = re.escape(pattern).replace(r"\*", ".*")
    return re.fullmatch(escaped, value) is not None


def _env_map(node: MappingNode) -> dict[str, str]:
    env_node = mapping_get(node, "env")
    if not isinstance(env_node, MappingNode):
        return {}
    result: dict[str, str] = {}
    for key_node, val_node in env_node.value:
        if isinstance(key_node, ScalarNode) and isinstance(val_node, ScalarNode):
            result[key_node.value.strip()] = val_node.value.strip()
    return result


class WorkflowCacheTest(unittest.TestCase):
    def _resolve(self, value: str, image: str | None, file_name: str, env: dict[str, str] | None = None) -> str:
        text = value
        if env:
            text = _SHELL_VAR_RE.sub(
                lambda m: env[name] if (name := (m.group(1) or m.group(2))) in env else m.group(0),
                text,
            )
        text = _EXPR_RE.sub(r"\1", text)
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
            source = path.read_text(encoding="utf-8")
            lines = source.split("\n")
            image = next((m.group(1) for line in lines if (m := _IMAGE_RE.search(line))), None)
            doc = parse_workflow_yaml(source, file=path.name, allow_aliases=False)
            self.assertFalse(doc.fatal, f"{path.name}: {doc.problems}")
            self.assertIsNotNone(doc.root)
            assert doc.root is not None
            root_env = _env_map(doc.root)
            jobs = mapping_get(doc.root, "jobs")
            if not isinstance(jobs, MappingNode):
                continue
            for _job_key, job_node in jobs.value:
                if not isinstance(job_node, MappingNode):
                    continue
                job_env = {**root_env, **_env_map(job_node)}
                steps_node = mapping_get(job_node, "steps")
                if not isinstance(steps_node, SequenceNode):
                    continue
                for step_node in steps_node.value:
                    if not isinstance(step_node, MappingNode):
                        continue
                    step_env = {**job_env, **_env_map(step_node)}
                    for _slot, scalar in iter_scalar_slots(step_node):
                        if not _CACHE_LINE_RE.search(scalar.value):
                            continue
                        base_line = node_line(scalar) + (1 if scalar.style in ("|", ">") else 0)
                        for offset, line in enumerate(scalar.value.splitlines()):
                            if not _CACHE_LINE_RE.search(line):
                                continue
                            text = line
                            fmt = _FORMAT_RE.search(line)
                            if fmt:
                                args = [arg.strip() for arg in fmt.group(2).split(",")[1:]]
                                text = re.sub(r"\{(\d)\}", lambda m: args[int(m.group(1))], fmt.group(1))
                            entry = _ENTRY_RE.search(self._resolve(text, image, path.name, step_env))
                            self.assertIsNotNone(
                                entry, f"{path.name}:{base_line + offset}: a cache this test cannot read: {line.strip()}"
                            )
                            found.append(
                                {
                                    "file": path.name,
                                    "line": base_line + offset,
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

    def test_ci_cache_job_reads_and_writes_registry_cache_across_build_and_push(self) -> None:
        ci_entries = [c for c in self._caches() if c["file"] == "ci.yml" and c["type"] == "registry"]
        writes = [c for c in ci_entries if c["kind"] == "to"]
        self.assertEqual(len(writes), 1, f"expected single ci.yml registry cache-to writer, got {writes}")
        self.assertEqual(writes[0]["key"], "ghcr.io/${REPO,,}-cache:*")
        reads = [c["key"] for c in ci_entries if c["kind"] == "from"]
        self.assertGreaterEqual(reads.count("ghcr.io/${REPO,,}-cache:*"), 2, f"expected pre-login build + post-login push cache-from reads: {reads}")


if __name__ == "__main__":
    unittest.main()
