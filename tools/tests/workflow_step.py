"""Read a step's name and run block from a repository workflow file (for workflow contract tests)."""

import re


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _blank(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _unquote(value: str) -> str:
    text = re.sub(r"\s+#.*$", "", value).strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].replace('\\"', '"')
    return text


def _dedent(lines: list[str]) -> list[str]:
    depths = [_indent(line) for line in lines if line.strip()]
    depth = min(depths) if depths else 0
    return [line[depth:] for line in lines]


def step_in(text: str, job: str, step_id: str) -> dict | None:
    """Return {'name', 'line', 'run'} for the step with `id: step_id` inside `job`, or None."""
    lines = text.split("\n")
    job_re = re.compile(rf"^\s+{re.escape(job)}:\s*(#.*)?$")
    start = -1
    seen_jobs = False
    for i, line in enumerate(lines):
        if seen_jobs and job_re.search(line):
            start = i
            break
        if line.startswith("jobs:"):
            seen_jobs = True
    if start < 0:
        return None

    start_indent = _indent(lines[start])
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if not _blank(lines[i]) and _indent(lines[i]) <= start_indent:
            end = i
            break

    id_re = re.compile(rf"^\s*(- )?id:\s*['\"]?{re.escape(step_id)}['\"]?\s*(#.*)?$")
    search_start = start
    search_end = end
    at = next((i for i in range(search_start + 1, search_end) if id_re.search(lines[i])), -1)
    if at < 0:
        alias_re = re.compile(r"^\s+steps:\s*\*([A-Za-z0-9_-]+)\s*(#.*)?$")
        alias_match = next(
            (m for line in lines[start + 1 : end] if (m := alias_re.search(line))),
            None,
        )
        if not alias_match:
            return None
        anchor_re = re.compile(rf"^\s+steps:\s*&{re.escape(alias_match.group(1))}\s*(#.*)?$")
        anchor_start = next((i for i, line in enumerate(lines) if anchor_re.search(line)), -1)
        if anchor_start < 0:
            return None
        anchor_indent = _indent(lines[anchor_start])
        anchor_end = next(
            (i for i in range(anchor_start + 1, len(lines)) if not _blank(lines[i]) and _indent(lines[i]) <= anchor_indent),
            len(lines),
        )
        search_start = anchor_start
        search_end = anchor_end
        at = next((i for i in range(search_start + 1, search_end) if id_re.search(lines[i])), -1)
        if at < 0:
            return None

    target_indent = _indent(re.sub(r"^(\s*)- ", r"\1  ", lines[at]))
    item = at
    while item > search_start and not (lines[item].lstrip().startswith("- ") and _indent(lines[item]) + 2 == target_indent):
        item -= 1

    depth = _indent(lines[item])
    keys_indent = depth + 2
    stop = next(
        (i for i in range(item + 1, search_end) if not _blank(lines[i]) and _indent(lines[i]) <= depth),
        search_end,
    )

    step: dict[str, object] = {"name": None, "line": None, "run": None}
    key_re = re.compile(r"^(\s*)(name|run):\s?(.*)$")
    block_re = re.compile(r"^[|>][-+]?\s*(#.*)?$")
    for i in range(item, stop):
        line = re.sub(r"^(\s*)- ", r"\1  ", lines[i]) if i == item else lines[i]
        key = key_re.search(line)
        if not key or len(key.group(1)) != keys_indent:
            continue
        if key.group(2) == "name":
            step["name"] = _unquote(key.group(3))
            continue
        step["line"] = i + 1
        if block_re.search(key.group(3)):
            last = i + 1
            while last < stop and (not lines[last].strip() or _indent(lines[last]) > keys_indent):
                last += 1
            block = _dedent(lines[i + 1 : last])
            joined = "\n".join(block)
            if key.group(3).startswith(">"):
                joined = re.sub(r"([^\n])\n(?=[^\n])", r"\1 ", joined)
            step["run"] = joined.rstrip("\n")
        else:
            step["run"] = _unquote(key.group(3))

    return step
