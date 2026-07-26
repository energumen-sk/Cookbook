#!/usr/bin/env python3
"""Convert a GitHub Issue Form event into a draft recipe file."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from import_recipe import import_recipe, unique_path


def parse_sections(body: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current = ""
    buffer: list[str] = []
    for line in body.splitlines():
        match = re.match(r"^###\s+(.+?)\s*$", line)
        if match:
            if current:
                sections[current] = "\n".join(buffer).strip()
            current = match.group(1).strip().lower()
            buffer = []
        else:
            buffer.append(line)
    if current:
        sections[current] = "\n".join(buffer).strip()
    return sections


def pick(sections: dict[str, str], *needles: str) -> str:
    for key, value in sections.items():
        if all(needle in key for needle in needles):
            value = value.strip()
            return "" if value == "_No response_" else value
    return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--github-output", default="")
    args = parser.parse_args()

    event = json.loads(Path(args.event).read_text(encoding="utf-8"))
    issue = event["issue"]
    sections = parse_sections(issue.get("body", ""))
    url = pick(sections, "url")
    source_type_raw = pick(sections, "typ", "zdroja").lower()
    source_type = "instagram" if "instagram" in source_type_raw else "website"
    title = pick(sections, "názov") or pick(sections, "nazov")
    text = pick(sections, "text")
    note = pick(sections, "poznámka") or pick(sections, "poznamka")

    recipe = import_recipe(url=url, text=text, title=title, source_type=source_type)
    if note:
        recipe.setdefault("notes", []).append(note)
    recipe.setdefault("import", {})["githubIssue"] = issue.get("html_url", "")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = unique_path(output_dir, recipe["slug"])
    path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.github_output:
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"recipe_path={path.as_posix()}\n")
            handle.write(f"recipe_slug={recipe['slug']}\n")
            handle.write(f"recipe_title={recipe['title']}\n")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
