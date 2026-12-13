"""Read structured workflow and YAML data through tools/lib/workflow_yaml.py (for contract tests)."""

from typing import Any

from tools.lib.workflow_yaml import (
    MappingNode,
    ScalarNode,
    SequenceNode,
    mapping_get,
    mapping_get_pair,
    node_line,
    parse_workflow_yaml,
)


def yaml_to_python(node: Any) -> Any:
    """Convert a workflow_yaml AST node into plain Python dicts, lists, and strings."""
    if isinstance(node, ScalarNode):
        return node.value.rstrip("\n") if node.style in ("|", ">") else node.value
    if isinstance(node, SequenceNode):
        return [yaml_to_python(item) for item in node.value]
    if isinstance(node, MappingNode):
        return {key.value: yaml_to_python(val) for key, val in node.value if isinstance(key, ScalarNode)}
    return None


def load_yaml(text: str, *, file: str = "<yaml>") -> dict[str, Any]:
    """Parse a YAML mapping document via workflow_yaml.py AST (failing on parse errors)."""
    doc = parse_workflow_yaml(text, file=file, allow_aliases=True, reject_escaped_double_quotes=False)
    if doc.fatal or not isinstance(doc.root, MappingNode):
        raise AssertionError(f"Failed to parse {file}: {doc.problems}")
    data = yaml_to_python(doc.root)
    assert isinstance(data, dict)
    return data


def workflow_jobs(text: str, *, file: str = "<workflow>") -> dict[str, dict[str, Any]]:
    """Return the parsed `jobs:` mapping of a GitHub Actions workflow."""
    data = load_yaml(text, file=file)
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        raise AssertionError(f"{file}: missing jobs mapping")
    return jobs


def step_in(text: str, job: str, step_id: str) -> dict[str, Any] | None:
    """Return {'name', 'line', 'run'} for the step with `id: step_id` inside `job`, or None."""
    doc = parse_workflow_yaml(text, allow_aliases=True, reject_escaped_double_quotes=False)
    if doc.fatal or doc.root is None:
        return None

    jobs_node = mapping_get(doc.root, "jobs")
    if not isinstance(jobs_node, MappingNode):
        return None

    job_node = mapping_get(jobs_node, job)
    if not isinstance(job_node, MappingNode):
        return None

    steps_node = mapping_get(job_node, "steps")
    if not isinstance(steps_node, SequenceNode):
        return None

    for item in steps_node.value:
        if not isinstance(item, MappingNode):
            continue
        id_node = mapping_get(item, "id")
        if not isinstance(id_node, ScalarNode) or id_node.value != step_id:
            continue

        name_node = mapping_get(item, "name")
        name = name_node.value if isinstance(name_node, ScalarNode) else None

        run_pair = mapping_get_pair(item, "run")
        if run_pair is not None and isinstance(run_pair[1], ScalarNode):
            run_key_node, run_val_node = run_pair
            line: int | None = node_line(run_key_node)
            run_text: str | None = (
                run_val_node.value.rstrip("\n") if run_val_node.style in ("|", ">") else run_val_node.value
            )
        else:
            line = None
            run_text = None

        return {"name": name, "line": line, "run": run_text}

    return None
