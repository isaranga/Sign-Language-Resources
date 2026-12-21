"""Build README.md and the static website from data/resources.toml.

data/resources.toml is the single source of truth for the list of resources.
README.md is generated from it (with templates/README.template.md) and stays
committed so GitHub shows the list; the website goes to site/.

Usage: python scripts/build.py [--data data/resources.toml] [--readme README.md] [--out site]
"""

import argparse
import datetime as dt
import html
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE_TEMPLATE = ROOT / "templates" / "index.html"
README_TEMPLATE = ROOT / "templates" / "README.template.md"

REPO_URL = "https://github.com/isaranga/Sign-Language-Resources"
# Where the "Suggest a resource" button points: a Google Form, so people
# without a GitHub account can suggest links.
SUGGEST_URL = "https://forms.gle/qR2L4hmBKVZ6utrB7"
CRITERIA_URL = f"{REPO_URL}/blob/main/CONTRIBUTING.md"

SECTION_FIELDS = {"name": True, "native": False, "abbr": False}
RESOURCE_FIELDS = {"name": True, "url": True, "description": True, "note": False}


@dataclass
class Resource:
    name: str
    url: str
    description: str
    note: str = ""  # stored without parentheses, e.g. "formerly BSL Zone"

    @property
    def domain(self) -> str:
        host = urlparse(self.url).netloc
        return host.removeprefix("www.")

    @property
    def note_text(self) -> str:
        return f"({self.note})" if self.note else ""


@dataclass
class Section:
    name: str
    native: str = ""
    abbr: str = ""
    resources: list[Resource] = field(default_factory=list)

    @property
    def title(self) -> str:
        """Heading, e.g. 'German Sign Language (Deutsche Gebärdensprache, DGS)'."""
        extra = ", ".join(part for part in (self.native, self.abbr) if part)
        return f"{self.name} ({extra})" if extra else self.name

    @property
    def slug(self) -> str:
        """Anchor and filter id on the website."""
        return re.sub(r"[^\w]+", "-", self.title.lower()).strip("-")

    @property
    def github_anchor(self) -> str:
        """The anchor GitHub gives this heading in README.md."""
        return re.sub(r"[^\w\- ]", "", self.title.lower()).replace(" ", "-")

    @property
    def short_label(self) -> str:
        """Filter button text: 'German' for 'German Sign Language', else the first word."""
        suffix = " sign language"
        if self.name.lower().endswith(suffix):
            return self.name[: -len(suffix)]
        return self.name.split()[0]


class BuildError(Exception):
    pass


def _read_fields(table: object, spec: dict[str, bool], where: str, errors: list[str]) -> dict[str, str]:
    if not isinstance(table, dict):
        errors.append(f"  {where}: expected a table")
        return {}
    values = {}
    for key, required in spec.items():
        if key not in table:
            if required:
                errors.append(f"  {where}: missing '{key}'")
            continue
        value = table[key]
        if not isinstance(value, str) or not value.strip():
            errors.append(f"  {where}: '{key}' must be a non-empty string")
        elif value != value.strip():
            errors.append(f"  {where}: '{key}' has leading or trailing spaces")
        else:
            values[key] = value
    return values


def load_data(text: str) -> list[Section]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise BuildError(f"resources.toml isn't valid TOML: {exc}") from exc

    errors: list[str] = []
    if set(data) != {"section"} or not isinstance(data["section"], list):
        raise BuildError("resources.toml must contain only [[section]] tables at the top level.")

    sections: list[Section] = []
    for i, raw in enumerate(data["section"], start=1):
        fields = _read_fields(raw, SECTION_FIELDS, f"section {i}", errors)
        section = Section(**fields) if "name" in fields else None
        where = f"section {i} ({section.title})" if section else f"section {i}"
        raw_resources = raw.get("resource", []) if isinstance(raw, dict) else []
        if not isinstance(raw_resources, list) or not raw_resources:
            errors.append(f"  {where}: has no [[section.resource]] entries")
            continue
        for j, raw_resource in enumerate(raw_resources, start=1):
            name = raw_resource.get("name") if isinstance(raw_resource, dict) else None
            r_where = f"{where} › {name}" if isinstance(name, str) else f"{where} › resource {j}"
            r_fields = _read_fields(raw_resource, RESOURCE_FIELDS, r_where, errors)
            if section and all(k in r_fields for k, req in RESOURCE_FIELDS.items() if req):
                section.resources.append(Resource(**r_fields))
        if section:
            sections.append(section)

    if errors:
        raise BuildError("Problems in resources.toml:\n" + "\n".join(errors))
    return sections


def last_updated(readme: Path) -> dt.date:
    """Date of the last commit touching README.md."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", readme.name],
            cwd=readme.parent,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except OSError as exc:
        raise BuildError(f"Couldn't run git to find the last-updated date: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        raise BuildError(f"git log failed for {readme}: {exc.stderr.strip()}") from exc
    if not out:
        raise BuildError(f"{readme} has no commits, so there's no last-updated date.")
    return dt.date.fromisoformat(out)


def fill(template: str, replacements: dict[str, str]) -> str:
    for key, value in replacements.items():
        template = template.replace(key, value)
    if leftover := re.findall(r"\{\{\w+\}\}", template):
        raise BuildError(f"Unfilled template placeholders: {leftover}")
    return template


# README.md


def render_readme_line(r: Resource) -> str:
    note = f" {r.note_text}" if r.note else ""
    return f"* [{r.name}]({r.url}){note} - {r.description}"


def render_readme(sections: list[Section]) -> str:
    contents = "\n".join(f"* [{s.title}](#{s.github_anchor})" for s in sections)
    body = "\n\n".join(
        "\n".join([f"## {s.title}", *(render_readme_line(r) for r in s.resources)])
        for s in sections
    )
    template = README_TEMPLATE.read_text(encoding="utf-8")
    return fill(template, {"{{contents}}": contents, "{{sections}}": body})


# Website


def e(text: str) -> str:
    return html.escape(text, quote=True)


def render_filters(sections: list[Section]) -> str:
    buttons = ['<button type="button" class="chip" data-filter="all" aria-pressed="true">All</button>']
    for s in sections:
        buttons.append(
            f'<button type="button" class="chip" data-filter="{e(s.slug)}" '
            f'aria-pressed="false" title="{e(s.title)}">{e(s.short_label)}</button>'
        )
    return "\n        ".join(buttons)


def render_card(r: Resource) -> str:
    note = f' <span class="note">{e(r.note_text)}</span>' if r.note else ""
    search = e(f"{r.name} {r.note_text} {r.description} {r.domain}".lower())
    return f"""\
          <li class="card" data-search="{search}">
            <a href="{e(r.url)}">
              <span class="card-name">{e(r.name)}</span>{note}
              <span class="card-desc">{e(r.description)}</span>
              <span class="card-domain">{e(r.domain)}</span>
            </a>
          </li>"""


def render_sections(sections: list[Section]) -> str:
    out = []
    for s in sections:
        count = len(s.resources)
        cards = "\n".join(render_card(r) for r in s.resources)
        out.append(f"""\
      <section class="lang" id="{e(s.slug)}" data-section="{e(s.slug)}">
        <h2>{e(s.title)} <span class="count">{count} link{'s' if count != 1 else ''}</span></h2>
        <ul class="cards">
{cards}
        </ul>
      </section>""")
    return "\n".join(out)


def render_site(sections: list[Section], updated: dt.date) -> str:
    total = sum(len(s.resources) for s in sections)
    return fill(
        SITE_TEMPLATE.read_text(encoding="utf-8"),
        {
            "{{filters}}": render_filters(sections),
            "{{sections}}": render_sections(sections),
            "{{total}}": str(total),
            "{{updated_iso}}": updated.isoformat(),
            "{{updated}}": f"{updated.day} {updated:%B %Y}",
            "{{suggest_url}}": e(SUGGEST_URL),
            "{{criteria_url}}": e(CRITERIA_URL),
            "{{repo_url}}": e(REPO_URL),
        },
    )


def build(data: Path, readme: Path, out_dir: Path) -> int:
    sections = load_data(data.read_text(encoding="utf-8"))
    readme.write_text(render_readme(sections), encoding="utf-8")

    page = render_site(sections, last_updated(readme))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    return sum(len(s.resources) for s in sections)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "resources.toml")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    parser.add_argument("--out", type=Path, default=ROOT / "site")
    args = parser.parse_args()
    try:
        total = build(args.data, args.readme, args.out)
    except BuildError as exc:
        sys.exit(f"Build failed.\n{exc}")
    print(f"Wrote {args.readme} and {args.out / 'index.html'} with {total} resources.")


if __name__ == "__main__":
    main()
