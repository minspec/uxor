"""Read a step's name and run block from a repository workflow file (for workflow contract tests)."""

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
