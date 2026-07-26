#!/usr/bin/env python3
"""Import a recipe from Schema.org JSON-LD or pasted Instagram/plain text.

The script intentionally creates a draft. Imported data must be reviewed before
changing status to "published".
"""
from __future__ import annotations

import argparse
import json
import re
import ssl
import sys
import unicodedata
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; PersonalRecipeImporter/1.0; +https://github.com/)"
UNITS = [
    "kg", "g", "mg", "l", "ml", "dl", "cl", "PL", "ČL", "pl", "čl",
    "ks", "kus", "kusy", "strúčik", "strúčiky", "štipka", "hrnček", "hrnčeky",
    "lyžica", "lyžice", "lyžička", "lyžičky", "balenie", "plechovka"
]
UNIT_PATTERN = "|".join(sorted((re.escape(unit) for unit in UNITS), key=len, reverse=True))
AMOUNT_PATTERN = r"(?:\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?|[¼½¾⅓⅔⅛⅜⅝⅞])"
INGREDIENT_RE = re.compile(
    rf"^\s*(?:(?P<amount>{AMOUNT_PATTERN})\s*)?(?:(?P<unit>{UNIT_PATTERN})\b\s*)?(?P<name>.+?)\s*$",
    re.IGNORECASE,
)


class RecipeHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_json_ld = False
        self.in_title = False
        self.current_script: list[str] = []
        self.json_ld: list[str] = []
        self.title_parts: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag.lower() == "script" and "ld+json" in values.get("type", "").lower():
            self.in_json_ld = True
            self.current_script = []
        elif tag.lower() == "title":
            self.in_title = True
        elif tag.lower() == "meta":
            key = values.get("property") or values.get("name")
            content = values.get("content")
            if key and content:
                self.meta[key.lower()] = content.strip()

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.in_json_ld:
            self.in_json_ld = False
            self.json_ld.append("".join(self.current_script).strip())
        elif tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_json_ld:
            self.current_script.append(data)
        elif self.in_title:
            self.title_parts.append(data)


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    result = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return result or "novy-recept"


def clean_title(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    for separator in (" | ", " – ", " — ", " :: "):
        if separator in value:
            value = value.split(separator, 1)[0].strip()
    return value[:120]


def fetch_html(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "sk,en;q=0.8"})
    context = ssl.create_default_context()
    with urllib.request.urlopen(request, timeout=25, context=context) as response:
        content_type = response.headers.get_content_charset() or "utf-8"
        return response.read(5_000_000).decode(content_type, errors="replace")


def iter_nodes(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from iter_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_nodes(child)


def find_recipe_json(parser: RecipeHTMLParser) -> dict[str, Any] | None:
    for raw in parser.json_ld:
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # Some pages concatenate objects without an array.
            continue
        for node in iter_nodes(data):
            node_type = node.get("@type")
            types = node_type if isinstance(node_type, list) else [node_type]
            if any(str(item).lower() == "recipe" for item in types if item):
                return node
    return None


def flatten_instructions(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if isinstance(value, str):
        for sentence in re.split(r"(?:\r?\n)+", value):
            if sentence.strip():
                result.append({"text": sentence.strip(), "timerMinutes": None})
    elif isinstance(value, list):
        for item in value:
            result.extend(flatten_instructions(item))
    elif isinstance(value, dict):
        node_type = value.get("@type")
        if node_type == "HowToSection":
            result.extend(flatten_instructions(value.get("itemListElement", [])))
        else:
            text = value.get("text") or value.get("name")
            if text:
                result.append({"text": re.sub(r"\s+", " ", str(text)).strip(), "timerMinutes": None})
            elif value.get("itemListElement"):
                result.extend(flatten_instructions(value["itemListElement"]))
    return result


def parse_duration_minutes(value: Any) -> int | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = re.search(r"P(?:\d+D)?T(?:(\d+)H)?(?:(\d+)M)?", str(value), re.IGNORECASE)
    if match:
        return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)
    numeric = re.search(r"\d+", str(value))
    return int(numeric.group()) if numeric else None


def parse_servings(value: Any) -> int:
    if isinstance(value, list):
        value = value[0] if value else None
    match = re.search(r"\d+", str(value or ""))
    return int(match.group()) if match else 4


def parse_amount(value: str | None) -> int | float | str | None:
    if not value:
        return None
    value = value.strip().replace(",", ".")
    fractions = {"¼": 0.25, "½": 0.5, "¾": 0.75, "⅓": 0.333, "⅔": 0.667, "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875}
    if value in fractions:
        return fractions[value]
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        number = float(value)
        return int(number) if number.is_integer() else number
    return value.replace(".", ",")


def parse_ingredient(line: str) -> dict[str, Any]:
    line = re.sub(r"^[\-–—•*✓☐\s]+", "", line).strip()
    line = re.sub(r"\s+", " ", line)
    match = INGREDIENT_RE.match(line)
    if not match:
        return {"amount": None, "unit": "", "name": line}
    name = match.group("name").strip(" -–—")
    unit = (match.group("unit") or "").strip()
    if unit.lower() == "pl": unit = "PL"
    if unit.lower() == "čl": unit = "ČL"
    note = ""
    note_match = re.match(r"^(.*?)(?:\s*\(([^)]+)\)|\s*[,;]\s*(.+))$", name)
    if note_match and len(note_match.group(1).strip()) >= 2:
        name = note_match.group(1).strip()
        note = (note_match.group(2) or note_match.group(3) or "").strip()
    item: dict[str, Any] = {"amount": parse_amount(match.group("amount")), "unit": unit, "name": name}
    if note:
        item["note"] = note
    return item


def parse_plain_text(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    ingredients: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    notes: list[str] = []
    section = "unknown"

    for line in lines:
        normalized = slugify(line)
        if normalized in {"ingrediencie", "suroviny", "potrebujeme", "budete-potrebovat", "ingredients"}:
            section = "ingredients"; continue
        if normalized in {"postup", "priprava", "navod", "instructions", "method"}:
            section = "steps"; continue
        if normalized in {"poznamky", "tip", "tipy", "notes"}:
            section = "notes"; continue

        numbered = re.match(r"^\s*\d+[.)]\s*(.+)$", line)
        has_amount = bool(re.match(rf"^[\-–—•*\s]*(?:{AMOUNT_PATTERN})\s*(?:{UNIT_PATTERN})?\b", line, re.IGNORECASE))

        if section == "ingredients" or (section == "unknown" and has_amount):
            ingredients.append(parse_ingredient(line))
        elif section == "steps" or numbered:
            steps.append({"text": (numbered.group(1) if numbered else line).strip(), "timerMinutes": None})
        elif section == "notes":
            notes.append(line)
        elif len(line) > 55:
            steps.append({"text": line, "timerMinutes": None})
        else:
            notes.append(line)

    return ingredients, steps, notes


def recipe_from_json_ld(node: dict[str, Any], url: str, fallback_title: str = "") -> dict[str, Any]:
    title = clean_title(str(node.get("name") or fallback_title or "Nový recept"))
    ingredients_raw = node.get("recipeIngredient") or node.get("ingredients") or []
    if isinstance(ingredients_raw, str):
        ingredients_raw = ingredients_raw.splitlines()
    ingredients = [parse_ingredient(str(item)) for item in ingredients_raw if str(item).strip()]
    steps = flatten_instructions(node.get("recipeInstructions") or node.get("instructions") or [])
    categories: list[str] = []
    for value in (node.get("recipeCategory"), node.get("keywords")):
        if isinstance(value, str):
            categories.extend(part.strip().lower() for part in re.split(r"[,;]", value) if part.strip())
        elif isinstance(value, list):
            categories.extend(str(part).strip().lower() for part in value if str(part).strip())
    image = node.get("image") or ""
    if isinstance(image, list): image = image[0] if image else ""
    if isinstance(image, dict): image = image.get("url", "")
    author = node.get("author") or ""
    if isinstance(author, dict): author = author.get("name", "")
    if isinstance(author, list): author = ", ".join(str(a.get("name", a)) if isinstance(a, dict) else str(a) for a in author)
    total = parse_duration_minutes(node.get("totalTime"))
    if total is None:
        total = (parse_duration_minutes(node.get("prepTime")) or 0) + (parse_duration_minutes(node.get("cookTime")) or 0)
    return {
        "schemaVersion": 1,
        "slug": slugify(title),
        "title": title,
        "description": re.sub(r"\s+", " ", str(node.get("description") or "Importovaný recept – skontrolujte opis.")).strip(),
        "status": "draft",
        "featured": False,
        "servings": parse_servings(node.get("recipeYield")),
        "totalMinutes": total or 30,
        "categories": list(dict.fromkeys(categories))[:6] or ["importované"],
        "image": str(image) if image else "/assets/images/fallback.svg",
        "ingredients": ingredients or [{"amount": None, "unit": "", "name": "Doplňte ingrediencie"}],
        "steps": steps or [{"text": "Doplňte postup podľa pôvodného zdroja.", "timerMinutes": None}],
        "notes": ["Automaticky importované. Pred publikovaním skontrolujte množstvá, jednotky a teploty."],
        "source": {"type": "website", "author": str(author), "url": url},
        "import": {"importedAt": datetime.now(timezone.utc).isoformat(), "method": "schema.org Recipe JSON-LD", "needsReview": True}
    }


def recipe_from_text(text: str, *, title: str, url: str, source_type: str, author: str = "") -> dict[str, Any]:
    ingredients, steps, notes = parse_plain_text(text)
    clean = clean_title(title or "Importovaný recept")
    review_notes = ["Automaticky spracované z vloženého textu. Pred publikovaním skontrolujte výsledok."]
    review_notes.extend(notes[:6])
    return {
        "schemaVersion": 1,
        "slug": slugify(clean),
        "title": clean,
        "description": "Importovaný recept pripravený na kontrolu a doplnenie.",
        "status": "draft",
        "featured": False,
        "servings": 4,
        "totalMinutes": 30,
        "categories": ["importované"],
        "image": "/assets/images/fallback.svg",
        "ingredients": ingredients or [{"amount": None, "unit": "", "name": "Doplňte ingrediencie"}],
        "steps": steps or [{"text": "Doplňte postup podľa pôvodného zdroja.", "timerMinutes": None}],
        "notes": review_notes,
        "source": {"type": source_type, "author": author, "url": url},
        "import": {"importedAt": datetime.now(timezone.utc).isoformat(), "method": "pasted text", "needsReview": True}
    }


def import_recipe(*, url: str = "", text: str = "", title: str = "", source_type: str = "website") -> dict[str, Any]:
    fetch_error = ""
    if url and source_type != "instagram":
        try:
            page = fetch_html(url)
            parser = RecipeHTMLParser()
            parser.feed(page)
            node = find_recipe_json(parser)
            fallback_title = title or parser.meta.get("og:title") or " ".join(parser.title_parts)
            if node:
                return recipe_from_json_ld(node, url, fallback_title)
            if not title:
                title = clean_title(fallback_title or "Importovaný recept")
        except Exception as exc:  # Network sources are inherently unreliable.
            fetch_error = str(exc)

    recipe = recipe_from_text(text, title=title or "Importovaný recept", url=url, source_type=source_type)
    if fetch_error:
        recipe["notes"].append(f"Web sa nepodarilo načítať automaticky: {fetch_error[:240]}")
    elif url and not text:
        recipe["notes"].append("Zdroj neobsahoval rozpoznateľné Recipe JSON-LD. Doplňte obsah ručne.")
    return recipe


def unique_path(output_dir: Path, slug: str) -> Path:
    candidate = output_dir / f"{slug}.json"
    index = 2
    while candidate.exists():
        candidate = output_dir / f"{slug}-{index}.json"
        index += 1
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="")
    parser.add_argument("--text", default="")
    parser.add_argument("--text-file", default="")
    parser.add_argument("--title", default="")
    parser.add_argument("--source-type", choices=["website", "instagram", "manual", "other"], default="website")
    parser.add_argument("--output-dir", default=str(Path(__file__).resolve().parents[1] / "content" / "recipes"))
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    text = args.text
    if args.text_file:
        text = Path(args.text_file).read_text(encoding="utf-8")
    recipe = import_recipe(url=args.url.strip(), text=text.strip(), title=args.title.strip(), source_type=args.source_type)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = Path(args.output) if args.output else unique_path(output_dir, recipe["slug"])
    path.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
