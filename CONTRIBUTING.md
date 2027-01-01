# Contributing

Suggestions for new resources are welcome! Please read the criteria below before suggesting a link.

## Inclusion criteria

A resource is listed if it meets all of the following:

1. **About or in sign language.** Resources primarily about sign language or Deaf culture, or primarily presented in sign language. General sites with only incidental sign language content are not included.
2. **Reference, educational, or media content.** Dictionaries, courses, corpora, and research, as well as media produced in sign language (TV, film, news, performance), including resources run by individuals. Personal blogs, vlogs, social media accounts, channels or playlists on video platforms (such as YouTube), and opinion pieces are not included. Websites that embed videos hosted on those platforms are fine.
3. **Free to use.** The core content is free, with no paywall. A free sign-up is fine; one that requires payment details or institutional access is not. Optional paid features and ads are acceptable, but not sites mainly selling courses or services.
4. **Substantial and functional.** It has enough content to be genuinely useful for its purpose now. Small single-purpose tools qualify if they do their job fully. No placeholders, "coming soon" pages, or largely empty projects.
5. **Reliable.** The site loads and its main features work. 

Resources may be in any language.

Resources that stop meeting these criteria, including links that stay broken, will be removed.

## Suggesting or reporting a resource

Fill in [this form](https://forms.gle/qR2L4hmBKVZ6utrB7) (no GitHub account needed) or [open a new issue](https://github.com/isaranga/Sign-Language-Resources/issues/new) to suggest a resource, or to report one that is broken or no longer meets the criteria.

When suggesting through an issue, include:
* the link
* which sign language it covers (or "general")
* a short description of what it offers
* the language of the site, if not English
* whether significant features require payment or sign-up

## Editing the list

The list lives in [`data/resources.toml`](data/resources.toml). `README.md` and the website are both generated from it, so don't edit `README.md` by hand: your change would be overwritten.

To add a resource, add it under its section, in the order it should appear:

```toml
  [[section.resource]]
  name = "LumoTV"                      # the site's own name
  url = "https://lumotv.co.uk/"
  note = "formerly BSL Zone"           # optional, shown in parentheses after the name
  description = "TV programmes made in BSL (dramas, documentaries, entertainment, etc.)."
  types = ["media"]                    # one or more, from the list below
  last_reviewed = 2026-12-22           # the day you checked the link and its entry, without quotes
```

When you check an existing resource and its entry is still accurate, update its `last_reviewed` date.

`types` says what the resource offers. On the website each type is a tag that readers click to filter the list. Use one or more of:

* `articles`: reading about sign languages or Deaf culture
* `corpus`: recorded signing collected for study
* `course`: lessons for learners
* `dictionary`: look up signs
* `media`: TV, news, films or other cultural works in sign language
* `organisation`: a professional or official body
* `practice`: drills, quizzes or flashcards
* `research`: research groups, surveys and lexical databases

On the website each section is also a sign language tag: its name without "Sign Language", plus `abbr` in brackets if it has one, e.g. `German (DGS)`. Sections that aren't one sign language get their first word in lowercase, e.g. `general` for "General resources".

A new sign language gets a new section. `native` and `abbr` are optional, and the heading is built as `name (native, abbr)`:

```toml
[[section]]
name = "German Sign Language"
native = "Deutsche Gebärdensprache"
abbr = "DGS"
```

Then run `python scripts/build.py` (Python 3.11 or newer, no packages needed) and commit `data/resources.toml` together with the regenerated `README.md`.

The build checks the data and lists every problem it finds: unknown or missing fields, a type that isn't in the list above, a `last_reviewed` that isn't a date (or is in the future), a URL that is already listed, a link that doesn't start with `https://`, or a description that starts with a lowercase letter or doesn't end with a period. Every pull request runs `python scripts/build.py --check`, which fails if the data has a problem or `README.md` wasn't regenerated. You can run it yourself before you commit.
