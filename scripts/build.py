#!/usr/bin/env python3
"""Build a dependency-free static recipe website from JSON files."""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONTENT_DIR = ROOT / "content" / "recipes"
SITE_DIR = ROOT / "site"
TEMPLATE_DIR = SITE_DIR / "templates"
ASSET_DIR = SITE_DIR / "assets"
DIST_DIR = ROOT / "dist"

REQUIRED_FIELDS = {
    "slug", "title", "description", "status", "servings", "totalMinutes",
    "categories", "ingredients", "steps", "image", "source"
}


def escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")


def format_amount(value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return escape(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def get_base_path() -> str:
    override = os.environ.get("BASE_PATH")
    if override is not None:
        value = override.strip()
        if not value or value == "/":
            return ""
        return "/" + value.strip("/")

    repository = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repository:
        return ""
    owner, name = repository.split("/", 1)
    if name.lower() == f"{owner.lower()}.github.io":
        return ""
    return f"/{name}"


def asset_url(path: str, base: str) -> str:
    if not path:
        return f"{base}/assets/images/fallback.svg"
    if path.startswith(("http://", "https://", "data:")):
        return path
    return f"{base}/{path.lstrip('/')}"


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Neplatný JSON v {path.relative_to(ROOT)}: {exc}") from exc


def validate_recipe(recipe: dict[str, Any], path: Path) -> None:
    missing = REQUIRED_FIELDS - set(recipe)
    if missing:
        raise ValueError(f"{path.name}: chýbajú polia {', '.join(sorted(missing))}")
    if recipe["status"] not in {"draft", "published"}:
        raise ValueError(f"{path.name}: status musí byť draft alebo published")
    if slugify(recipe["slug"]) != recipe["slug"]:
        raise ValueError(f"{path.name}: slug musí byť malými písmenami bez diakritiky")
    if not isinstance(recipe["ingredients"], list) or not recipe["ingredients"]:
        raise ValueError(f"{path.name}: recept musí mať aspoň jednu ingredienciu")
    if not isinstance(recipe["steps"], list) or not recipe["steps"]:
        raise ValueError(f"{path.name}: recept musí mať aspoň jeden krok")


def load_recipes() -> list[dict[str, Any]]:
    recipes: list[dict[str, Any]] = []
    slugs: set[str] = set()
    for path in sorted(CONTENT_DIR.glob("*.json")):
        recipe = load_json(path)
        validate_recipe(recipe, path)
        if recipe["slug"] in slugs:
            raise ValueError(f"Duplicitný slug: {recipe['slug']}")
        slugs.add(recipe["slug"])
        recipe["_path"] = str(path.relative_to(ROOT))
        recipes.append(recipe)
    return recipes


def load_template(name: str) -> str:
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def render(template: str, context: dict[str, Any]) -> str:
    output = template
    for key, value in context.items():
        output = output.replace("{{" + key + "}}", str(value))
    unresolved = sorted(set(re.findall(r"{{([a-zA-Z0-9_]+)}}", output)))
    if unresolved:
        raise ValueError(f"Nevyplnené premenné šablóny: {', '.join(unresolved)}")
    return output


def header_html(config: dict[str, Any], base: str, active: str) -> str:
    links = [
        ("home", f"{base}/", "Recepty"),
        ("add", f"{base}/pridat/", "Pridať recept"),
    ]
    nav = "".join(
        f'<a class="{"is-active" if active == key else ""}" href="{url}">{label}</a>'
        for key, url, label in links
    )
    return f'''<header class="site-header">
      <div class="header-inner shell">
        <a class="brand" href="{base}/" aria-label="Domovská stránka">
          <span class="brand-mark">⌁</span><strong>{escape(config['title'])}</strong>
        </a>
        <nav class="desktop-nav" aria-label="Hlavná navigácia">{nav}</nav>
        <div class="header-actions"><a class="button button-primary" href="{base}/pridat/">+ Pridať</a></div>
      </div>
    </header>'''


def bottom_nav_html(base: str, active: str) -> str:
    items = [
        ("home", f"{base}/", "⌂", "Domov"),
        ("home", f"{base}/#recepty", "▦", "Recepty"),
        ("add", f"{base}/pridat/", "+", "Pridať"),
        ("shopping", f"{base}/#recepty", "☑", "Zoznam"),
    ]
    return '<nav class="bottom-nav" aria-label="Mobilná navigácia">' + "".join(
        f'<a class="{"is-active" if active == key else ""}" href="{url}"><span>{icon}</span><span>{label}</span></a>'
        for key, url, icon, label in items
    ) + "</nav>"


def base_page(config: dict[str, Any], base: str, *, active: str, page_title: str,
              description: str, content: str, body_class: str = "", head_extra: str = "") -> str:
    return render(load_template("base.html"), {
        "base": base,
        "description": escape(description),
        "page_title": escape(page_title),
        "head_extra": head_extra,
        "body_class": body_class,
        "header": header_html(config, base, active),
        "content": content,
        "bottom_nav": bottom_nav_html(base, active),
        "footer_text": escape(config.get("footerText", config["title"])),
    })


def recipe_card(recipe: dict[str, Any], base: str) -> str:
    categories = recipe.get("categories", [])
    tags = "".join(f'<span class="tag">{escape(tag)}</span>' for tag in categories[:3])
    ingredients = " ".join(str(item.get("name", "")) for item in recipe.get("ingredients", []))
    search_text = " ".join([recipe["title"], recipe.get("description", ""), *categories, ingredients])
    category_data = "|".join(categories)
    url = f"{base}/recepty/{escape(recipe['slug'])}/"
    image = asset_url(recipe.get("image", ""), base)
    return f'''<article class="recipe-card" data-search="{escape(search_text)}" data-categories="{escape(category_data)}">
      <a class="recipe-card-image-link" href="{url}">
        <img class="recipe-card-image" src="{escape(image)}" alt="{escape(recipe['title'])}" loading="lazy" onerror="this.src='{base}/assets/images/fallback.svg'">
      </a>
      <button class="favorite-button" type="button" data-favorite="{escape(recipe['slug'])}" aria-label="Pridať medzi obľúbené">♡</button>
      <div class="recipe-card-body">
        <h3 class="recipe-card-title"><a href="{url}">{escape(recipe['title'])}</a></h3>
        <p class="recipe-card-description">{escape(recipe.get('description', ''))}</p>
        <div class="recipe-card-meta"><span>◷ {escape(recipe.get('totalMinutes', '?'))} min</span><span>♙ {escape(recipe.get('servings', '?'))} porcie</span></div>
        <div class="recipe-card-tags">{tags}</div>
      </div>
    </article>'''


def build_home(config: dict[str, Any], recipes: list[dict[str, Any]], base: str) -> str:
    published = [r for r in recipes if r["status"] == "published"]
    published.sort(key=lambda r: (not bool(r.get("featured")), r["title"].casefold()))
    categories = sorted({category for recipe in published for category in recipe.get("categories", [])}, key=str.casefold)
    chips = ['<button class="category-chip is-active" type="button" data-category="all">Všetky</button>']
    chips.extend(
        f'<button class="category-chip" type="button" data-category="{escape(category)}">{escape(category.capitalize())}</button>'
        for category in categories
    )
    label = "1 recept" if len(published) == 1 else f"{len(published)} receptov"
    content = render(load_template("home.html"), {
        "base": base,
        "home_title": escape(config["homeTitle"]),
        "home_intro": escape(config["homeIntro"]),
        "category_chips": "".join(chips),
        "recipe_cards": "".join(recipe_card(recipe, base) for recipe in published),
        "recipe_count_label": label,
    })
    return base_page(
        config, base, active="home", page_title=config["title"],
        description=config["description"], content=content, body_class="home-page"
    )


def ingredient_html(item: dict[str, Any], index: int) -> str:
    amount = item.get("amount")
    amount_text = format_amount(amount)
    unit = escape(item.get("unit", ""))
    amount_attr = f' data-base-amount="{escape(amount)}"' if amount not in (None, "") else ""
    note = f'<small>{escape(item["note"])}</small>' if item.get("note") else ""
    return f'''<li class="ingredient-item">
      <input type="checkbox" id="ingredient-{index}" aria-label="Označiť ingredienciu">
      <span class="ingredient-amount"><span{amount_attr}>{amount_text}</span> {unit}</span>
      <label class="ingredient-name" for="ingredient-{index}">{escape(item.get('name', ''))}{note}</label>
    </li>'''


def step_html(step: Any) -> str:
    if isinstance(step, str):
        text, timer = step, None
    else:
        text, timer = step.get("text", ""), step.get("timerMinutes")
    timer_html = f'<span class="step-timer">◷ {escape(timer)} min</span>' if timer else ""
    return f'<li class="step-item"><div><p>{escape(text)}</p>{timer_html}</div></li>'


def recipe_json_ld(recipe: dict[str, Any], base: str) -> str:
    image = asset_url(recipe.get("image", ""), base)
    data = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": recipe["title"],
        "description": recipe.get("description", ""),
        "image": image,
        "recipeYield": f"{recipe.get('servings', '')} porcie",
        "totalTime": f"PT{recipe.get('totalMinutes', 0)}M",
        "recipeCategory": recipe.get("categories", []),
        "recipeIngredient": [
            " ".join(part for part in [format_amount(i.get("amount")), str(i.get("unit", "")), str(i.get("name", "")), str(i.get("note", ""))] if part).strip()
            for i in recipe.get("ingredients", [])
        ],
        "recipeInstructions": [
            {"@type": "HowToStep", "text": step if isinstance(step, str) else step.get("text", "")}
            for step in recipe.get("steps", [])
        ],
    }
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def build_recipe(config: dict[str, Any], recipe: dict[str, Any], base: str) -> str:
    categories = recipe.get("categories", [])
    meta = [f'<span class="meta-chip">◷ {escape(recipe.get("totalMinutes", "?"))} min</span>',
            f'<span class="meta-chip">♙ {escape(recipe.get("servings", "?"))} porcie</span>']
    meta.extend(f'<span class="meta-chip">{escape(category)}</span>' for category in categories[:3])

    notes = recipe.get("notes") or []
    notes_section = ""
    if notes:
        notes_section = '<section class="recipe-notes"><span class="eyebrow">Tipy</span><h2>Poznámky</h2>' + "".join(f'<p>{escape(note)}</p>' for note in notes) + "</section>"

    source = recipe.get("source") or {}
    source_parts = []
    if source.get("author"):
        source_parts.append(escape(source["author"]))
    if source.get("url"):
        source_parts.append(f'<a href="{escape(source["url"])}" target="_blank" rel="noreferrer">Pôvodný odkaz</a>')
    source_section = ""
    if source_parts:
        source_section = '<section class="recipe-source"><span class="eyebrow">Pôvod</span><h2>Zdroj receptu</h2><p>' + " · ".join(source_parts) + "</p></section>"

    content = render(load_template("recipe.html"), {
        "base": base,
        "slug": escape(recipe["slug"]),
        "servings": escape(recipe["servings"]),
        "image_src": escape(asset_url(recipe.get("image", ""), base)),
        "image_alt": escape(recipe["title"]),
        "primary_category": escape(categories[0].capitalize() if categories else "Recept"),
        "title": escape(recipe["title"]),
        "recipe_description": escape(recipe.get("description", "")),
        "meta_chips": "".join(meta),
        "ingredients": "".join(ingredient_html(item, index) for index, item in enumerate(recipe["ingredients"])),
        "steps": "".join(step_html(step) for step in recipe["steps"]),
        "notes_section": notes_section,
        "source_section": source_section,
    })
    return base_page(
        config, base, active="home", page_title=f"{recipe['title']} · {config['title']}",
        description=recipe.get("description", config["description"]), content=content,
        body_class="recipe-detail-page", head_extra=recipe_json_ld(recipe, base)
    )


def github_url(repo: str, suffix: str) -> str:
    return f"https://github.com/{repo}/{suffix}" if repo and "YOUR_GITHUB" not in repo else "#"


def build_add_page(config: dict[str, Any], base: str) -> str:
    repo = config.get("repository", "")
    configured = bool(repo and "YOUR_GITHUB" not in repo)
    content = render(load_template("add.html"), {
        "issue_url": github_url(repo, "issues/new?template=import-recipe.yml"),
        "manual_url": github_url(repo, "edit/main/content/recipe-template.json"),
        "theme_url": github_url(repo, "edit/main/site/assets/theme.css"),
        "issue_hint": "Najprv nastavte repository v site/config.json." if not configured else "Prihlásenie prebehne cez váš GitHub účet.",
    })
    return base_page(
        config, base, active="add", page_title=f"Pridať recept · {config['title']}",
        description="Import alebo ručné pridanie receptu", content=content, body_class="add-recipe-page"
    )


def write_page(relative_path: str, contents: str) -> None:
    destination = DIST_DIR / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(contents, encoding="utf-8")


def main() -> int:
    try:
        config = load_json(SITE_DIR / "config.json")
        recipes = load_recipes()
        base = get_base_path()

        if DIST_DIR.exists():
            shutil.rmtree(DIST_DIR)
        DIST_DIR.mkdir(parents=True)
        shutil.copytree(ASSET_DIR, DIST_DIR / "assets")

        write_page("index.html", build_home(config, recipes, base))
        write_page("pridat/index.html", build_add_page(config, base))
        for recipe in recipes:
            if recipe["status"] == "published" or os.environ.get("INCLUDE_DRAFTS") == "1":
                write_page(f"recepty/{recipe['slug']}/index.html", build_recipe(config, recipe, base))

        # GitHub Pages should serve the same page for unknown routes.
        shutil.copyfile(DIST_DIR / "index.html", DIST_DIR / "404.html")
        (DIST_DIR / ".nojekyll").write_text("", encoding="utf-8")
        print(f"Hotovo: {len(recipes)} receptov, výstup v {DIST_DIR}")
        return 0
    except Exception as exc:
        print(f"CHYBA: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
