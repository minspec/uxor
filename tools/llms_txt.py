#!/usr/bin/env python3
"""Writes and verifies the website and agent-facing lists of recipes and companion sections.

Sources: docs/RECIPES.md, CHANGELOG.md, manifest.json, website/resources/guides.json,
config/project/companions.json, config/project/ontology.json.

Outputs:
- llms.txt (pinned to CHANGELOG.md's latest X.Y.Z release tag when tagged)
- FOR-AGENTS.md (*Which recipe* table)
- INSTALL.md and SECURITY.md (companion-package sections + pinned release ref links)
- README.md (pinned release ref links)
- website/resources/recipe-categories.json
- Each recipe README.md (published catalog link & revision install note beside `::: installation`)

Usage:
  python3 -I -B tools/llms_txt.py           # writes all generated files
  python3 -I -B tools/llms_txt.py --check   # compares every generated file and validates sources (CI)
"""

from pathlib import Path
import re
import subprocess
import sys
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.append(_REPO_ROOT)

from tools.kit_identity import kit_identity  # noqa: E402
from tools.lib.companions import (  # noqa: E402
    load_companions,
    render_install_companions_block,
    render_llms_companions_lines,
    render_security_companions_block,
    replace_marked_block,
)
from tools.lib.config import COMPANIONS_CONFIG_REL, ONTOLOGY_CONFIG_REL  # noqa: E402
from tools.lib.kit import (  # noqa: E402
    REPO_ROOT,
    dumps_strict_json,
    list_recipes,
    loads_strict_json,
    read_utf8,
    write_utf8,
)
from tools.lib.ontology import load_ontology, render_llms_ontology_lines  # noqa: E402

_MD_LINK_TEXT_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_STAR_MARKER_RE = re.compile(r"\s*✦\s*")
_CHANGELOG_REF_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)
_GROUP_HEADING_RE = re.compile(r"^## (.+)\Z")
_RECIPE_ROW_RE = re.compile(r"^\| \[`([a-z0-9-]+)`\]\((?:\.\./)?\1/README\.md\)[^|]*\| (.+) \|\Z")
_UX_INSTALL_RE = re.compile(r"ux:install ([a-z0-9][a-z0-9-]*)")
_README_LINK_RE = re.compile(r"\]\(([a-z0-9][a-z0-9-]*)/README\.md")
_INSTALLATION_RE = re.compile(
    r"^::: installation[ \t]*(?=\r?$)(?:(\r?\n)\1[^\r\n]* <!-- recipe-source-note -->(?=\r?$))?",
    re.MULTILINE,
)
_NEWLINE_RE = re.compile(r"\r?\n")
_INSTALL_COMPANIONS_H2_RE = re.compile(r"^## Optional companion packages\r?$", re.MULTILINE)
_SECURITY_COMPANIONS_H2_RE = re.compile(r"^## Companion packages\r?$", re.MULTILINE)


def _plain(text: str) -> str:
    """Table text as plain markdown: links keep their text, the ✦ marker goes."""
    return _STAR_MARKER_RE.sub(" ", _MD_LINK_TEXT_RE.sub(r"\1", text)).strip()


_COMPANIONS_SECTION_RE = re.compile(
    r"(?m)^## Optional companion packages\n.*?(?=^## |\Z)",
    re.DOTALL,
)
_ONTOLOGY_SECTION_RE = re.compile(
    r"(?m)^## Terminology and boundaries\n.*?(?=^## |\Z)",
    re.DOTALL,
)


def _rewrite_tagged_llms(
    tagged_text: str,
    tagged_kit: dict[str, Any],
    current_kit: dict[str, Any],
    ref: str,
    companions: list[dict[str, Any]] | None,
    ontology: dict[str, Any] | None = None,
) -> str:
    """Preserve the tagged llms.txt catalog while rewriting repository URLs after an org/homepage change."""
    rewritten = tagged_text
    replacements = (
        (tagged_kit["raw"](ref), current_kit["raw"](ref)),
        (tagged_kit["homepage"], current_kit["homepage"]),
        (tagged_kit["pages"], current_kit["pages"]),
    )
    for old, new in replacements:
        if old != new:
            rewritten = rewritten.replace(old, new)
    if companions is not None:
        section_lines = render_llms_companions_lines(
            companions, f"{current_kit['raw'](ref)}/INSTALL.md#optional-companion-packages"
        )
        if section_lines and _COMPANIONS_SECTION_RE.search(rewritten) is not None:
            replacement = "\n".join(section_lines) + "\n"
            rewritten = _COMPANIONS_SECTION_RE.sub(lambda _m: replacement, rewritten, count=1)
    if ontology is not None:
        ontology_lines = render_llms_ontology_lines(ontology, f"{current_kit['raw'](ref)}/docs/ONTOLOGY.md")
        if ontology_lines and _ONTOLOGY_SECTION_RE.search(rewritten) is not None:
            replacement = "\n".join(ontology_lines) + "\n"
            rewritten = _ONTOLOGY_SECTION_RE.sub(lambda _m: replacement, rewritten, count=1)
    return rewritten


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(REPO_ROOT)

    def _read(rel: str) -> str:
        return read_utf8(root / rel)

    errors: list[str] = []

    # The release the links name: CHANGELOG.md's latest `## [X.Y.Z]` heading, never a branch
    changelog = _read("CHANGELOG.md")
    ref_match = _CHANGELOG_REF_RE.search(changelog)
    if ref_match is None:
        print("CHANGELOG.md has no `## [X.Y.Z]` heading: no release for the links.", file=sys.stderr)
        return 1
    ref = ref_match.group(1)

    manifest = loads_strict_json(_read("manifest.json"))
    kit = kit_identity(manifest)
    raw = kit["raw"](ref)

    # Once the release is tagged, its llms.txt is the one the tag holds — preserving the tagged
    # recipe/guide catalog so unreleased entries never get broken links to the older tag. If the kit's
    # repository homepage changed since that tag (e.g. an organization transfer), rewrite only the
    # repository coordinates (and evergreen companion links) inside the tagged index.
    released: str | None = None
    tagged_llms_text: str | None = None
    tagged_kit: dict[str, Any] | None = None
    tagged = subprocess.run(
        ["git", "-C", str(root), "show", f"refs/tags/{ref}:llms.txt"],
        capture_output=True,
    )
    if tagged.returncode == 0:
        tagged_llms_text = tagged.stdout.decode("utf-8")
        tagged_manifest_proc = subprocess.run(
            ["git", "-C", str(root), "show", f"refs/tags/{ref}:manifest.json"],
            capture_output=True,
        )
        if tagged_manifest_proc.returncode == 0:
            try:
                tagged_kit = kit_identity(loads_strict_json(tagged_manifest_proc.stdout.decode("utf-8")))
            except Exception:
                tagged_kit = None
        if tagged_kit is None or tagged_kit["homepage"] == kit["homepage"]:
            released = tagged_llms_text
    recipes = list_recipes(root)

    # docs/RECIPES.md: each "## Group" heading, then rows "| [`name`](../name/README.md) ... | description |"
    groups: list[dict[str, Any]] = []
    for line in _read("docs/RECIPES.md").split("\n"):
        heading = _GROUP_HEADING_RE.match(line)
        if heading is not None:
            groups.append({"title": _plain(heading.group(1)), "rows": []})
            continue
        row = _RECIPE_ROW_RE.match(line)
        if row is not None and groups:
            groups[-1]["rows"].append({"name": row.group(1), "description": row.group(2).strip()})

    listed = [row["name"] for group in groups for row in group["rows"]]
    listed_set = set(listed)
    recipes_set = set(recipes)
    missing = [name for name in recipes if name not in listed_set]
    unknown = [name for name in listed if name not in recipes_set]
    seen_names: set[str] = set()
    twice: list[str] = []
    for name in listed:
        if name in seen_names:
            twice.append(name)
        else:
            seen_names.add(name)

    if missing or unknown or twice:
        print("docs/RECIPES.md's recipe tables do not match the recipe directories:", file=sys.stderr)
        for label, names in (("missing", missing), ("not a recipe", unknown), ("listed twice", twice)):
            if names:
                print(f"  {label}: {', '.join(names)}", file=sys.stderr)
        return 1

    def _ships(name: str) -> bool:
        return name in recipes_set and name in listed_set

    # --- llms.txt
    guides_raw = loads_strict_json(_read("website/resources/guides.json"))
    guides = list(guides_raw.values())
    guide_sections: dict[str, list[dict[str, Any]]] = {}
    contributor_guides: list[dict[str, Any]] = []
    for guide in guides:
        if guide.get("audience") == "contributor":
            contributor_guides.append(guide)
            continue
        section = guide.get("section") if guide.get("section") is not None else "Guides"
        guide_sections.setdefault(section, []).append(guide)

    lines: list[str] = [
        f"# {kit['name']}",
        "",
        f"> {manifest['description']}",
        "",
        "The UXor Symfony UX Toolkit supplies recipes that copy source files directly into your Symfony application. Each recipe documents its use and any component API.",
        "",
        f"The links below point at release `{ref}`, the version this file was written for: install recipes directly with `--kit={kit['homepage']}:{ref}` (zero dev companion packages) or start with an optional `require-dev` companion package listed below.",
        "",
        "## Start here",
        "",
    ]
    for section, entries in guide_sections.items():
        lines.extend([f"### {section}", ""])
        for entry in entries:
            lines.append(f"- [{entry['title']}]({raw}/{entry['file']}): {entry['description']}")
        lines.append("")

    lines.extend(
        [
            "### Repository and agent references",
            "",
            f"- [For agents]({raw}/FOR-AGENTS.md): use UXor in the selected Symfony application",
            f"- [Project agents snippet]({raw}/docs/PROJECT-AGENTS-SNIPPET.md): optional application guidance when existing project or package-managed instructions need a short UXor entry",
            f"- [README]({raw}/README.md): what the kit is, how to install it, requirements",
            f"- [Recipes]({raw}/docs/RECIPES.md): every recipe, one line each",
            "",
        ]
    )
    for group in groups:
        lines.extend([f"## {group['title']}", ""])
        for row in group["rows"]:
            lines.append(f"- [{row['name']}]({raw}/{row['name']}/README.md): {_plain(row['description'])}")
        lines.append("")

    companions = load_companions(root) if (root / COMPANIONS_CONFIG_REL).exists() else None
    ontology = load_ontology(root) if (root / ONTOLOGY_CONFIG_REL).exists() else None

    optional_docs: list[str] = []
    if not any(guide.get("file") == "CHANGELOG.md" for guide in guides):
        optional_docs.append(f"- [Changelog]({raw}/CHANGELOG.md): what each version changes")
    optional_docs.append(f"- [Security]({raw}/SECURITY.md): reporting a vulnerability")
    if ontology is not None:
        optional_docs.append(
            f"- [Ontology]({raw}/docs/ONTOLOGY.md): canonical project terms, boundaries, relationships, and retired vocabulary"
        )
    if not any(guide.get("file") == "CONTRIBUTING.md" for guide in guides):
        optional_docs.append(
            f"- [Contributing]({raw}/CONTRIBUTING.md): developing the kit: project boundaries, conventions and checks"
        )

    lines.extend(render_llms_companions_lines(companions, f"{raw}/INSTALL.md#optional-companion-packages"))
    lines.extend(render_llms_ontology_lines(ontology, f"{raw}/docs/ONTOLOGY.md"))
    if contributor_guides:
        lines.extend(["## Contributing", ""])
        for entry in contributor_guides:
            lines.append(f"- [{entry['title']}]({raw}/{entry['file']}): {entry['description']}")
        lines.append("")
    lines.extend(["## Optional", "", *optional_docs, ""])
    if released is None and tagged_llms_text is not None and tagged_kit is not None:
        released = _rewrite_tagged_llms(tagged_llms_text, tagged_kit, kit, ref, companions, ontology)
    llms = released if released is not None else "\n".join(lines)

    # --- FOR-AGENTS.md, *Which recipe*: one table per group, as docs/RECIPES.md has them (without the ✦)
    start = "<!-- recipes:start: written by tools/llms_txt.py from docs/RECIPES.md's tables; edit those, then run it -->"
    end = "<!-- recipes:end -->"
    table: list[str] = [start]
    for group in groups:
        table.extend(["", f"**{group['title']}**", "", "| Install | What it is |", "|---|---|"])
        for row in group["rows"]:
            table.append(f"| [`{row['name']}`]({row['name']}/README.md) | {row['description']} |")
    table.extend(["", end])

    for_agents = _read("FOR-AGENTS.md")
    try:
        for_agents_output = replace_marked_block(for_agents, "recipes", "\n".join(table), "FOR-AGENTS.md")
    except ValueError as exc:
        print(f"{exc} Put them where the recipe table goes.", file=sys.stderr)
        return 1

    # --- the agent pages name only recipes that exist
    for doc_path in ("FOR-AGENTS.md", "docs/PROJECT-AGENTS-SNIPPET.md"):
        text = _read(doc_path)
        named = list(
            dict.fromkeys(
                [
                    *(m.group(1) for m in _UX_INSTALL_RE.finditer(text)),
                    *(m.group(1) for m in _README_LINK_RE.finditer(text)),
                ]
            )
        )
        for name in named:
            if not _ships(name):
                errors.append(
                    f"{doc_path} names `{name}`, which is not a recipe (no {name}/manifest.json, or not in docs/RECIPES.md's tables)."
                )

    # --- write or check
    categories = [
        {
            "title": group["title"].replace("`", ""),
            "recipes": [row["name"] for row in group["rows"]],
        }
        for group in groups
        if group["rows"]
    ]
    outputs: list[tuple[str, str]] = [
        ("llms.txt", llms),
        ("FOR-AGENTS.md", for_agents_output),
        ("website/resources/recipe-categories.json", dumps_strict_json(categories, indent=2) + "\n"),
    ]
    for recipe in recipes:
        readme_path = f"{recipe}/README.md"
        current = _read(readme_path)
        matches = list(_INSTALLATION_RE.finditer(current))
        if len(matches) != 1:
            errors.append(f"{readme_path}: expected one Toolkit installation directive for the published recipe link.")
            continue
        nl_match = _NEWLINE_RE.search(current)
        newline = nl_match.group(0) if nl_match is not None else "\n"
        note = (
            f"[Find this recipe in the latest published catalog]({kit['pages']}?recipe={recipe}#recipes). "
            f"To install `{recipe}` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). "
            "<!-- recipe-source-note -->"
        )
        updated = _INSTALLATION_RE.sub(lambda _m: f"::: installation{newline}{newline}{note}", current)
        outputs.append((readme_path, updated))

    # Shipped kit entry docs (README.md, INSTALL.md) keep repository links pinned to the release ref.
    repo_blob_ref = re.compile(rf"({re.escape(kit['homepage'])}/blob/)(?:\d+\.\d+\.\d+|main|master|dev|HEAD)(/)")
    for entry_doc in ("README.md", "INSTALL.md"):
        if not (root / entry_doc).exists():
            continue
        nxt = repo_blob_ref.sub(lambda m: f"{m.group(1)}{ref}{m.group(2)}", _read(entry_doc))
        if entry_doc == "INSTALL.md" and companions is not None and "<!-- companions:start" in nxt:
            nxt = replace_marked_block(nxt, "companions", render_install_companions_block(companions), "INSTALL.md")
        elif (
            entry_doc == "INSTALL.md"
            and companions is not None
            and _INSTALL_COMPANIONS_H2_RE.search(nxt) is not None
        ):
            errors.append(
                'INSTALL.md has "## Optional companion packages" without "<!-- companions:start" … "<!-- companions:end -->" markers.'
            )
        outputs.append((entry_doc, nxt))

    if companions is not None and (root / "SECURITY.md").exists():
        current = _read("SECURITY.md")
        if "<!-- companions:start" in current:
            outputs.append(
                (
                    "SECURITY.md",
                    replace_marked_block(current, "companions", render_security_companions_block(companions), "SECURITY.md"),
                )
            )
        elif _SECURITY_COMPANIONS_H2_RE.search(current) is not None:
            errors.append(
                'SECURITY.md has "## Companion packages" without "<!-- companions:start" … "<!-- companions:end -->" markers.'
            )

    llms_origin = f"as tag {ref} holds it" if released is not None else f"links at {ref}"
    if "--check" in args:
        for out_path, output in outputs:
            current = _read(out_path) if (root / out_path).exists() else ""
            if current != output:
                errors.append(
                    f"{out_path} is stale: run `python3 -I -B tools/llms_txt.py` "
                    "(with the release tags fetched: git fetch --tags) and commit the result."
                )
        if errors:
            for error in errors:
                print(error, file=sys.stderr)
            return 1
        print(
            f"Website categories, recipe source notes, llms.txt and FOR-AGENTS.md are up to date "
            f"({len(listed)} recipes, llms.txt {llms_origin})."
        )
        return 0

    for out_path, output in outputs:
        write_utf8(root / out_path, output)
    for error in errors:
        print(error, file=sys.stderr)
    print(
        f"Wrote website categories, recipe source notes, llms.txt and FOR-AGENTS.md "
        f"({len(listed)} recipes, llms.txt {llms_origin})."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
