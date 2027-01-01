"""Build README.md and the static website from data/resources.toml.

data/resources.toml is the single source of truth for the list of resources.
README.md is generated from it (with templates/README.template.md) and stays
committed so GitHub shows the list; the website goes to site/.

Usage:
  python scripts/build.py [--data data/resources.toml] [--readme README.md] [--out site]
  python scripts/build.py --check   # validate the data and fail if README.md is stale; writes nothing
"""

import argparse
import datetime as dt
import difflib
import html
import os
import re
import shutil
import subprocess
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE_TEMPLATE = ROOT / "templates" / "index.html"
SITE_FONTS = ROOT / "templates" / "fonts"  # copied to site/fonts
README_TEMPLATE = ROOT / "templates" / "README.template.md"

REPO_URL = "https://github.com/isaranga/Sign-Language-Resources"
# Where the "Suggest a resource" button points: a Google Form, so people
# without a GitHub account can suggest links.
SUGGEST_URL = "https://forms.gle/qR2L4hmBKVZ6utrB7"
CRITERIA_URL = f"{REPO_URL}/blob/main/CONTRIBUTING.md"

SECTION_FIELDS = {"name": True, "native": False, "abbr": False}
RESOURCE_FIELDS = {"name": True, "url": True, "description": True, "note": False}
# Date fields, written as TOML dates without quotes: last_reviewed = 2026-12-22.
RESOURCE_DATE_FIELDS = {"last_reviewed": True}
# What kind of resource an entry is (required): `types = ["dictionary", "course"]`. Only these
# values are accepted, so a typo fails the check instead of making a new tag on the
# website. The site lists the type tags in this order.
RESOURCE_TYPES = ("articles", "corpus", "course", "dictionary", "media", "organisation", "practice", "research")
# Keys allowed in a table besides its string fields.
SECTION_KEYS = set(SECTION_FIELDS) | {"resource"}
RESOURCE_KEYS = set(RESOURCE_FIELDS) | set(RESOURCE_DATE_FIELDS) | {"types"}


@dataclass
class Resource:
    name: str
    url: str
    description: str
    note: str = ""  # stored without parentheses, e.g. "formerly BSL Zone"
    last_reviewed: dt.date | None = None  # when someone last checked the link and its entry (required in the data)
    types: list[str] = field(default_factory=list)  # values from RESOURCE_TYPES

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
        # GitHub keeps combining marks, which \w doesn't match: "İ" lowercases to "i" plus a combining dot.
        kept = (c for c in self.title.lower() if re.match(r"[\w\- ]", c) or unicodedata.category(c).startswith("M"))
        return "".join(kept).replace(" ", "-")

    @property
    def short_label(self) -> str:
        """'German' for 'German Sign Language', else the first word ('General' for 'General resources')."""
        suffix = " sign language"
        if self.name.lower().endswith(suffix):
            return self.name[: -len(suffix)]
        return self.name.split()[0]

    @property
    def is_sign_language(self) -> bool:
        return self.name.lower().endswith(" sign language")

    @property
    def tag(self) -> str:
        """Sign language tag on the website: 'German (DGS)', 'Hungarian', or 'general' for a section
        that isn't one sign language, such as 'General resources'."""
        if not self.is_sign_language:
            return self.short_label.lower()
        return f"{self.short_label} ({self.abbr})" if self.abbr else self.short_label

    @property
    def tag_html(self) -> str:
        """The tag as HTML, with the abbreviation isolated so a right-to-left one keeps its brackets in place."""
        if self.is_sign_language and self.abbr:
            return f"{e(self.short_label)} (<bdi>{e(self.abbr)}</bdi>)"
        return e(self.tag)


class BuildError(Exception):
    pass


def _read_fields(
    table: object, spec: dict[str, bool], allowed: set[str], where: str, errors: list[str]
) -> dict[str, str]:
    if not isinstance(table, dict):
        errors.append(f"  {where}: expected a table")
        return {}
    for key in table:
        if key not in allowed:
            errors.append(f"  {where}: unknown key '{key}' (allowed: {', '.join(sorted(allowed))})")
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
        elif "\n" in value or "\r" in value:
            errors.append(f"  {where}: '{key}' has a line break")
        else:
            values[key] = value
    return values


def _read_dates(
    table: dict, spec: dict[str, bool], where: str, errors: list[str]
) -> dict[str, dt.date]:
    values = {}
    # A day of slack, so a date written in a time zone ahead of the checker's still passes.
    latest = dt.date.today() + dt.timedelta(days=1)
    for key, required in spec.items():
        if key not in table:
            if required:
                errors.append(f"  {where}: missing '{key}'")
            continue
        value = table[key]
        # A TOML date-time is also a dt.date (subclass), so rule it out explicitly.
        if not isinstance(value, dt.date) or isinstance(value, dt.datetime):
            errors.append(f"  {where}: '{key}' must be a date like 2026-12-22, written without quotes")
        elif value > latest:
            errors.append(f"  {where}: '{key}' is in the future ({value.isoformat()})")
        else:
            values[key] = value
    return values


def _read_types(table: dict, where: str, errors: list[str]) -> list[str]:
    if "types" not in table:
        errors.append(f"  {where}: missing 'types'")
        return []
    value = table["types"]
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        errors.append(f'  {where}: \'types\' must be a non-empty list of strings, like ["dictionary"]')
        return []
    unknown = [v for v in value if v not in RESOURCE_TYPES]
    if unknown:
        errors.append(
            f"  {where}: unknown type {', '.join(repr(v) for v in unknown)} "
            f"(allowed: {', '.join(RESOURCE_TYPES)})"
        )
    if len(set(value)) != len(value):
        errors.append(f"  {where}: 'types' lists the same type twice")
    return value


def _url_key(url: str) -> str:
    """Form of a URL used to spot duplicates: host lowercased, trailing '/' ignored."""
    parts = urlparse(url)
    return parts._replace(netloc=parts.netloc.lower()).geturl().rstrip("/")


def _check_url(url: str, where: str, errors: list[str]) -> None:
    if any(ch.isspace() for ch in url):
        errors.append(f"  {where}: url has a space in it")
        return
    parts = urlparse(url)
    if parts.scheme != "https" or not parts.netloc:
        errors.append(f"  {where}: url must start with https:// (got '{url}')")


def _check_resource(r: Resource, where: str, errors: list[str]) -> None:
    if "]" in r.name:
        errors.append(f"  {where}: name has a ']', which breaks the Markdown link")
    if r.description[0].islower():
        # Only a starting letter must be a capital: "+3,000 signs." is fine.
        errors.append(f"  {where}: description must start with a capital letter, not a lowercase one")
    if not r.description.endswith("."):
        errors.append(f"  {where}: description must end with a period")
    if r.note.startswith("(") or r.note.endswith(")"):
        errors.append(f"  {where}: note has parentheses; leave them out, the build adds them")


def _check_section(s: Section, where: str, errors: list[str]) -> None:
    for key in ("native", "abbr"):
        if "," in getattr(s, key):
            errors.append(f"  {where}: {key} has a ',', which breaks the heading's (native, abbr) split")


def validate(text: str) -> tuple[list[Section], list[str]]:
    """Parse and check resources.toml. Returns the sections and any warnings.

    Raises BuildError listing every problem found, not just the first.
    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise BuildError(f"resources.toml isn't valid TOML: {exc}") from exc

    errors: list[str] = []
    warnings: list[str] = []
    if set(data) != {"section"} or not isinstance(data["section"], list):
        raise BuildError("resources.toml must contain only [[section]] tables at the top level.")

    sections: list[Section] = []
    seen_urls: dict[str, str] = {}
    for i, raw in enumerate(data["section"], start=1):
        fields = _read_fields(raw, SECTION_FIELDS, SECTION_KEYS, f"section {i}", errors)
        section = Section(**fields) if "name" in fields else None
        where = section.title if section else f"section {i}"
        if section:
            _check_section(section, where, errors)
        raw_resources = raw.get("resource", []) if isinstance(raw, dict) else []
        if not isinstance(raw_resources, list) or not raw_resources:
            errors.append(f"  {where}: has no [[section.resource]] entries")
            continue
        for j, raw_resource in enumerate(raw_resources, start=1):
            name = raw_resource.get("name") if isinstance(raw_resource, dict) else None
            r_where = f"{where} › {name}" if isinstance(name, str) else f"{where} › resource {j}"
            r_fields = _read_fields(raw_resource, RESOURCE_FIELDS, RESOURCE_KEYS, r_where, errors)
            r_dates = (
                _read_dates(raw_resource, RESOURCE_DATE_FIELDS, r_where, errors)
                if isinstance(raw_resource, dict)
                else {}
            )
            r_types = _read_types(raw_resource, r_where, errors) if isinstance(raw_resource, dict) else []
            if "url" in r_fields:
                url = r_fields["url"]
                _check_url(url, r_where, errors)
                key = _url_key(url)
                if key in seen_urls:
                    errors.append(f"  {r_where}: url is already listed under {seen_urls[key]}")
                else:
                    seen_urls[key] = r_where
            if all(k in r_fields for k, req in RESOURCE_FIELDS.items() if req):
                resource = Resource(**r_fields, **r_dates, types=r_types)
                _check_resource(resource, r_where, errors)
                if section:
                    section.resources.append(resource)
        if section:
            sections.append(section)

    for attr, what in (("title", "heading"), ("slug", "anchor"), ("tag", "sign language tag")):
        seen: dict[str, str] = {}
        for s in sections:
            value = getattr(s, attr)
            if value in seen:
                errors.append(f"  {s.title}: same {what} '{value}' as {seen[value]}")
            else:
                seen[value] = s.title

    if errors:
        raise BuildError("Problems in resources.toml:\n" + "\n".join(errors))
    return sections, warnings


def load_data(text: str) -> list[Section]:
    sections, warnings = validate(text)
    report_warnings(warnings)
    return sections


def report_warnings(warnings: list[str]) -> None:
    if not warnings:
        return
    print("Warnings in resources.toml:\n" + "\n".join(warnings), file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # Shown as annotations on the pull request.
        for w in warnings:
            print(f"::warning file=data/resources.toml::{w.strip()}")


def last_updated(data: Path) -> dt.date:
    """Date of the last commit touching the data file, i.e. when the list last changed."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", data.name],
            cwd=data.parent,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except OSError as exc:
        raise BuildError(f"Couldn't run git to find the last-updated date: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        raise BuildError(f"git log failed for {data}: {exc.stderr.strip()}") from exc
    if not out:
        raise BuildError(f"{data} has no commits, so there's no last-updated date.")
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


def _tag_button(dim: str, value: str, label_html: str, pressed: bool = False) -> str:
    return (
        f'<button type="button" class="tag" data-dim="{dim}" data-v="{e(value)}" '
        f'aria-pressed="{str(pressed).lower()}">{label_html}</button>'
    )


def render_type_tags(sections: list[Section]) -> str:
    used = {t for s in sections for r in s.resources for t in r.types}
    buttons = [_tag_button("type", "all", "all", pressed=True)]
    buttons += [_tag_button("type", t, e(t)) for t in RESOURCE_TYPES if t in used]
    return "\n            ".join(buttons)


def render_language_tags(sections: list[Section]) -> str:
    """One tag per section, in the order of the sections on the page."""
    buttons = [_tag_button("lang", "all", "all", pressed=True)]
    buttons += [_tag_button("lang", s.slug, s.tag_html) for s in sections]
    return "\n            ".join(buttons)


def render_card(r: Resource, s: Section) -> str:
    note = f' <span class="note">{e(r.note_text)}</span>' if r.note else ""
    tags = "".join(f'<button type="button" class="t" data-v="{e(t)}">{e(t)}</button>' for t in r.types)
    return f"""\
          <li class="card" data-lang="{e(s.slug)}" data-types="{e(' '.join(r.types))}">
            <h3 class="head"><a class="name" href="{e(r.url)}">{e(r.name)}</a>{note} <span class="host">{e(r.domain)}</span></h3>
            <p class="desc">{e(r.description)}</p>
            <div class="tags">{tags}</div>
          </li>"""


def render_sections(sections: list[Section]) -> str:
    out = []
    for s in sections:
        cards = "\n".join(render_card(r, s) for r in s.resources)
        out.append(f"""\
      <section class="grp" id="{e(s.slug)}">
        <h2>{e(s.title)}</h2>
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
            "{{type_tags}}": render_type_tags(sections),
            "{{language_tags}}": render_language_tags(sections),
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

    page = render_site(sections, last_updated(data))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    shutil.copytree(SITE_FONTS, out_dir / "fonts", dirs_exist_ok=True)
    return sum(len(s.resources) for s in sections)


def check(data: Path, readme: Path) -> int:
    """Validate the data and compare README.md with what the build would write. Writes nothing."""
    sections = load_data(data.read_text(encoding="utf-8"))
    expected = render_readme(sections)
    # Render the site too, so a broken site template fails the check. The date
    # doesn't matter here, and a shallow CI clone has no history to read it from.
    render_site(sections, dt.date.today())

    current = readme.read_text(encoding="utf-8") if readme.exists() else ""
    if current != expected:
        diff = difflib.unified_diff(
            current.splitlines(keepends=True),
            expected.splitlines(keepends=True),
            fromfile=f"{readme.name} (committed)",
            tofile=f"{readme.name} (from {data.name})",
        )
        raise BuildError(
            f"{readme.name} is out of date with {data.name}. "
            "Run `python scripts/build.py` and commit the regenerated README.md.\n\n"
            + "".join(diff)
        )
    return sum(len(s.resources) for s in sections)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "resources.toml")
    parser.add_argument("--readme", type=Path, default=ROOT / "README.md")
    parser.add_argument("--out", type=Path, default=ROOT / "site")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the data and fail if README.md is stale; writes nothing",
    )
    args = parser.parse_args()
    try:
        if args.check:
            total = check(args.data, args.readme)
        else:
            total = build(args.data, args.readme, args.out)
    except BuildError as exc:
        sys.exit(f"{'Check' if args.check else 'Build'} failed.\n{exc}")
    if args.check:
        print(f"OK: {total} resources are valid and {args.readme.name} is up to date.")
    else:
        print(f"Wrote {args.readme} and {args.out / 'index.html'} with {total} resources.")


if __name__ == "__main__":
    main()
