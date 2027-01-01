# Sign Language Resources

A curated list of free online resources about sign languages around the world: dictionaries, courses, corpora, research and media in sign language, grouped by sign language. It is published as a GitHub README and as a website.

Readers are sign language learners, native signers, interpreters and researchers. Some don't read English as a first language, so plain, accurate descriptions matter more than polish.

## Where the list lives

- `data/resources.toml` is the single source of truth. `README.md` and the website (`templates/index.html` → `site/`) are generated from it by `scripts/build.py`.
- Never edit `README.md` by hand: the next build overwrites it. To change the intro or layout, edit `templates/README.template.md` or `templates/index.html`.
- The fields (`name`, `url`, `note`, `description`, `types`, `last_reviewed`; for sections `name`, `native`, `abbr`) and the allowed types are described in `CONTRIBUTING.md`. Give every new entry its `types`, chosen from what you checked on the live site.
- After changing the data, run `python scripts/build.py` (Python 3.11+, no packages), then `python scripts/build.py --check`. Commit `data/resources.toml` together with the regenerated `README.md`. Don't commit `site/`.
- After changing `scripts/build.py`, run the tests: `python -m unittest discover -s tests`. CI runs `--check` and the tests on every pull request.

## Adding, checking or removing a resource

- The inclusion criteria are in `CONTRIBUTING.md`. That file is the source of truth: read it, don't work from memory.
- Check any new or questioned link with the `check-resource` skill before adding or changing its entry.
- When you check a resource and its entry is still accurate, set `last_reviewed` to today's date (a TOML date, no quotes). Give new entries today's date too.
- Never remove or hide an entry without asking first, even if the link looks dead or fails a criterion. Report it and wait.
- If asked to hide an entry (for example, the site is down for now), comment it out in `data/resources.toml` instead of deleting it, with a comment above it saying when and why it was hidden. If it's the only entry in its section, comment out the whole section.

## Writing entries

- Section headings are built from the section fields as `name (native, abbr)`, e.g. `German Sign Language (Deutsche Gebärdensprache, DGS)`. Put the English name in `name`.
- `name` is the site's own name (it becomes the link text). Extra information about the name goes in `note`, which is shown in parentheses after the link, e.g. `note = "formerly BSL Zone"`.
- The description says what the site offers, not what it is called. Don't repeat or translate the name ("The ISL Corpus Project" says nothing).
- A good description gives: what it offers, a notable feature or its size, and who runs it if that helps trust (a university, a national body). One sentence: long enough to cover those, no longer.
- If the description starts with a letter, capitalise it (starting with a number or symbol, e.g. "+3,000 signs", is fine). End with a period.
- Only state what you've checked on the live site (sizes, features, who runs it). Don't copy marketing claims.
- Capitalise "Deaf" for the community and culture ("Deaf culture", "Deaf people").

## Working rules

- Create a branch before changing anything. Never commit or push to `main`.
- Keep dependencies minimal: prefer the Python standard library, and ask before adding a package or a new tool.
- Make small, focused commits, one logical change each (e.g. adding a link and restyling descriptions go in separate commits).
- Keep content changes (`data/resources.toml` and the regenerated `README.md`) and code changes (`scripts/`, `templates/`, `tests/`, workflows) in separate commits.
- Ask before large or sweeping edits to existing entries; propose the changes first.
