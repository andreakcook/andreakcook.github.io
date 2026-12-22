# andreakcook.github.io

Portfolio for Andrea K. Cook, published with GitHub Pages at https://andreakcook.github.io. Visitors can filter every build by stack, sector and live demo.

## One list runs everything

`portfolio.json` is the single source of truth: one entry per build, with its question, a short description, lane, outcome, stack, sector, GitHub topics, test count, optional live demo path and pin order (up to six). The `outcomes` list names the three groups the site sorts builds into, and one build per outcome can carry a `feature` block taken from its README.

`python3 scripts/build.py` turns it into:

- the generated blocks in `index.html` (link preview tags, evidence line, outcome list, filters, the outcome groups with every build, the About paragraph with its link to the full bio, the stack line)
- one page per feature build, `<repo>.html`, written whole from `_templates/build-page.html`
- the About page, `about.html`, written whole from `_templates/about-page.html`
- the GitHub profile page, `../andreakcook/README.md`
- the "At a glance" block at the top of each repo's README (live demo, stack, tests, link back here)
- banner copies in `assets/img/` from each repo's `docs/images/banner.png`

`python3 scripts/build.py --check` changes nothing and exits 1 if any output is out of date.

`python3 scripts/sync_topics.py --apply` sets each repo's GitHub topic tags from the same list, once the repos are on GitHub.

## Feature builds and build pages

A `feature` block gives a build a summary on the home page and its own page, `<repo>.html`. Every string in it comes from the repo's README or docs, shortened only.

| Field | Required | What it holds |
| --- | --- | --- |
| `decisions` | yes | exactly three design decisions, each a `lead` and a `text` |
| `rollout` | yes | three to five lines on what the sample build leaves for a rollout |
| `rollout_label` | no | heading over the rollout lines; defaults to "What a rollout adds" |
| `results` | no | one to three figures, each a `value` and a short `label` |
| `results_label` | no | heading over the figures; defaults to "From the sample run" |
| `table` | no | a table from the README: a `label`, `columns`, and `rows` of strings, one cell per column |

The decision and the "What I built" text come from the build's own `question` and `what` fields.

The home page summary shows the decision, the figures, what was built, the "How it works" diagram, the facts and the links. The build page carries everything: the same opening, the lead exhibit, the design decisions, the diagram, the table, the remaining exhibits, the rollout lines, the links and a pager to the next and previous feature builds. When two remaining exhibits sit side by side, a tall screenshot is cropped to its top and opens whole in the viewer.

`feature.table` renders as a real HTML table with a caption and a sideways scroll on narrow screens. The first column names each row and the rest are figures. The last row is set as the total, and a row whose figures are all "0" is set apart.

The top bar and footer on a build page are copied from `index.html` on every build, so they are edited in one place. The link preview tags on every page point at `assets/img/og-portfolio.png`, and the build reads that file's size for the width and height tags.

## The bio

The top-level `bio` in `portfolio.json` holds the approved bio once: `short` is the paragraph in the home page's About block, `long` is the list of paragraphs on `about.html`, and `summary` is the opening sentence of `short`, shown under her name when the About page is shared as a link. The build refuses a missing `bio`, a blank `short`, a `summary` that is not the opening of `short` word for word, or a `long` with fewer than two paragraphs.

## Adding a build

1. Put the repo next to this one (`../<repo>`), with a bold question line near the top of its README and, if it has one, `docs/images/banner.png`.
2. Add its entry to `portfolio.json`. Set `"demo"` to a file path inside the repo, `""` for the repo's own `index.html`, or `null` for none. A build shown on the site also needs an `"outcome"` id.
3. Run `python3 scripts/build.py`, then commit this repo, the profile repo and the new repo.
4. On GitHub: turn on Pages for the new repo if it has a demo, then run `python3 scripts/sync_topics.py --apply`.

The build refuses a manifest with a missing field, an unknown lane or outcome, a shown build with no outcome, a second feature in one outcome, an empty optional label, a table whose rows do not match its columns, a demo file that does not exist, an invalid topic, or more than six pins.

## Files

- `index.html`: the home page; text outside the `<!-- gen:... -->` markers is written by hand
- `<repo>.html`: one generated page per feature build; edit `portfolio.json` or the shell, never these files
- `_templates/build-page.html`: the shell for build pages; its contact strip is written by hand
- `about.html`: the generated About page; edit the `bio` in `portfolio.json` or the shell, never this file
- `_templates/about-page.html`: the shell for the About page; its name, title, portrait and contact strip are written by hand
- `assets/site.css`: styles (palette and type match the personal banner kit in `../_brand/`)
- `assets/filter.js`: the filter chips (rows combine with AND, chips in a row with OR) and the empty state that clears them
- `assets/viewer.js`: opens an exhibit full size and steps through the exhibits of one build
- `assets/img/`: banners, diagrams, screenshots, the portrait and the link preview image

## Not published

`_preview/` holds local review screenshots and `_templates/` holds the build page shell. Jekyll skips folders that start with an underscore, and `_config.yml` excludes both explicitly. Do not add a `.nojekyll` file, or both would be published.

Copyright 2026 Andrea K. Cook. All rights reserved.
