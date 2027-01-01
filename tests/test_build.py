"""Tests for the data checks in scripts/build.py. Run: python -m unittest discover -s tests"""

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build  # noqa: E402

GOOD = """
[[section]]
name = "British Sign Language"
abbr = "BSL"

  [[section.resource]]
  name = "LumoTV"
  url = "https://lumotv.co.uk/"
  note = "formerly BSL Zone"
  description = "TV programmes made in BSL."
  types = ["media"]
  last_reviewed = 2026-12-22
"""


def toml_value(value: object) -> str:
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()  # a TOML date or date-time, without quotes
    # A JSON string is also a valid TOML basic string.
    return json.dumps(value, ensure_ascii=False)


def resource(**fields: object) -> str:
    values = {
        "name": "Site",
        "url": "https://example.org/",
        "description": "Things.",
        "types": ["dictionary"],
        "last_reviewed": dt.date(2026, 12, 22),
    } | fields
    values = {k: v for k, v in values.items() if v is not None}  # pass None to leave a field out
    lines = "\n".join(f"  {k} = {toml_value(v)}" for k, v in values.items())
    return f"\n  [[section.resource]]\n{lines}\n"


def section(*resources: str, name: str = "German Sign Language", extra: str = "") -> str:
    return f'\n[[section]]\nname = "{name}"\n{extra}' + "".join(resources or (resource(),))


class ValidateTest(unittest.TestCase):
    def errors(self, text: str) -> str:
        with self.assertRaises(build.BuildError) as ctx:
            build.validate(text)
        return str(ctx.exception)

    def test_good_file_passes(self):
        sections, warnings = build.validate(GOOD)
        self.assertEqual(len(sections), 1)
        self.assertEqual(warnings, [])

    def test_real_data_passes(self):
        build.validate((build.ROOT / "data" / "resources.toml").read_text(encoding="utf-8"))

    def test_unknown_keys(self):
        msg = self.errors(GOOD.replace("description =", "descripton ="))
        self.assertIn("unknown key 'descripton'", msg)
        self.assertIn("missing 'description'", msg)
        self.assertIn("unknown key 'abrv'", self.errors(GOOD.replace("abbr =", "abrv =")))

    def test_duplicate_urls(self):
        text = section(resource(url="https://Example.org/x/"), resource(url="https://example.org/x"), name="A")
        self.assertIn("already listed under A › Site", self.errors(text))

    def test_url_scheme(self):
        self.assertIn("must start with https://", self.errors(section(resource(url="ftp://x.org/"))))
        self.assertIn("must start with https://", self.errors(section(resource(url="example.org"))))
        self.assertIn("has a space", self.errors(section(resource(url="https://x.org/a b"))))
        self.assertIn("must start with https://", self.errors(section(resource(url="http://x.org/"))))

    def test_description_format(self):
        self.assertIn("capital letter", self.errors(section(resource(description="things."))))
        self.assertIn("end with a period", self.errors(section(resource(description="Things"))))

    def test_note_and_name(self):
        self.assertIn("note has parentheses", self.errors(section(resource(note="(old)"))))
        self.assertIn("name has a ']'", self.errors(section(resource(name="A]B"))))

    def test_native_abbr_comma(self):
        self.assertIn("abbr has a ','", self.errors(section(name="X Sign Language", extra='abbr = "A, B"\n')))

    def test_last_reviewed(self):
        sections, _ = build.validate(section(resource(last_reviewed=dt.date(2026, 12, 22))))
        self.assertEqual(sections[0].resources[0].last_reviewed, dt.date(2026, 12, 22))
        self.assertIn("must be a date", self.errors(section(resource(last_reviewed="2026-12-22"))))
        self.assertIn("must be a date", self.errors(section(resource(last_reviewed=dt.datetime(2026, 12, 22, 10)))))
        self.assertIn("in the future", self.errors(section(resource(last_reviewed=dt.date(2999, 1, 1)))))
        self.assertIn("missing 'last_reviewed'", self.errors(section(resource(last_reviewed=None))))

    def test_line_break(self):
        self.assertIn("line break", self.errors(section(resource(description="Line\none."))))

    def test_duplicate_headings_and_labels(self):
        self.assertIn("same heading", self.errors(section(name="German Sign Language") + section(name="German Sign Language")))
        self.assertIn("same sign language tag", self.errors(section(name="General resources") + section(name="General links")))

    def test_collects_every_error(self):
        msg = self.errors(section(resource(description="lower"), resource(url="ftp://y.org/")))
        self.assertIn("capital letter", msg)
        self.assertIn("end with a period", msg)
        self.assertIn("must start with https://", msg)


class TypesTest(unittest.TestCase):
    def errors(self, text: str) -> str:
        with self.assertRaises(build.BuildError) as ctx:
            build.validate(text)
        return str(ctx.exception)

    def test_types_are_read(self):
        sections, _ = build.validate(section(resource(types=["dictionary", "course"])))
        self.assertEqual(sections[0].resources[0].types, ["dictionary", "course"])

    def test_bad_types(self):
        self.assertIn("unknown type 'dictionnary'", self.errors(section(resource(types=["dictionnary"]))))
        self.assertIn("non-empty list", self.errors(section(resource(types=[]))))
        self.assertIn("non-empty list", self.errors(section(resource(types="dictionary"))))
        self.assertIn("same type twice", self.errors(section(resource(types=["media", "media"]))))
        self.assertIn("missing 'types'", self.errors(section(resource(types=None))))


class TagTest(unittest.TestCase):
    def test_sign_language_tags(self):
        self.assertEqual(build.Section("German Sign Language", "Deutsche Gebärdensprache", "DGS").tag, "German (DGS)")
        self.assertEqual(build.Section("Hungarian Sign Language", "Magyar jelnyelv").tag, "Hungarian")
        self.assertEqual(build.Section("General resources").tag, "general")
        self.assertEqual(build.Section("Multilingual dictionaries").tag, "multilingual")

    def test_right_to_left_abbreviation_is_isolated(self):
        israeli = build.Section("Israeli Sign Language", abbr='שס"י')
        self.assertEqual(israeli.tag_html, 'Israeli (<bdi>שס&quot;י</bdi>)')


class SiteTest(unittest.TestCase):
    def test_site_has_tags_sections_and_cards(self):
        sections, _ = build.validate(
            section(resource(types=["dictionary"]), name="General resources")
            + section(resource(url="https://example.org/2", types=["corpus", "research"]), extra='abbr = "DGS"\n')
        )
        page = build.render_site(sections, dt.date(2026, 12, 31))
        self.assertIn('data-dim="type" data-v="corpus"', page)
        self.assertNotIn('data-v="media"', page)  # only types in use get a tag
        self.assertIn('data-dim="lang" data-v="general-resources"', page)
        self.assertIn('>German (<bdi>DGS</bdi>)</button>', page)
        self.assertIn('id="german-sign-language-dgs"', page)
        self.assertIn('data-types="corpus research"', page)


class AnchorTest(unittest.TestCase):
    def test_github_anchor(self):
        german = build.Section("German Sign Language", "Deutsche Gebärdensprache", "DGS")
        self.assertEqual(german.github_anchor, "german-sign-language-deutsche-gebärdensprache-dgs")

    def test_github_anchor_keeps_combining_marks(self):
        azerbaijani = build.Section("Azerbaijani Sign Language", "Azərbaycan İşarət Dili")
        self.assertEqual(azerbaijani.github_anchor, "azerbaijani-sign-language-azərbaycan-i\u0307şarət-dili")


class CheckTest(unittest.TestCase):
    def test_stale_readme_fails_with_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, readme = Path(tmp, "resources.toml"), Path(tmp, "README.md")
            data.write_text(GOOD, encoding="utf-8")
            readme.write_text(build.render_readme(build.validate(GOOD)[0]), encoding="utf-8")
            self.assertEqual(build.check(data, readme), 1)

            data.write_text(GOOD.replace("TV programmes", "Films"), encoding="utf-8")
            with self.assertRaises(build.BuildError) as ctx:
                build.check(data, readme)
            self.assertIn("out of date", str(ctx.exception))
            self.assertIn("+* [LumoTV]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
