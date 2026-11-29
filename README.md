# andreakcook.github.io

Portfolio for Andrea K. Cook, published with GitHub Pages at https://andreakcook.github.io. Visitors can filter every build by stack, sector, pinned and live demo.

## One list runs everything

`portfolio.json` is the single source of truth: one entry per build, with its question, a short description, lane, stack, sector, GitHub topics, test count, optional live demo path and pin order (up to six).

`python3 scripts/build.py` turns it into:

- the generated blocks in `index.html` (facts, seat map, the six pins, filters, every card, the stack line)
- the GitHub profile page, `../andreakcook/README.md`
- the "At a glance" block at the top of each repo's README (live demo, stack, tests, link back here)
- banner copies in `assets/img/` from each repo's `docs/images/banner.png`

`python3 scripts/build.py --check` changes nothing and exits 1 if any output is out of date.

`python3 scripts/sync_topics.py --apply` sets each repo's GitHub topic tags from the same list, once the repos are on GitHub.

## Adding a build

1. Put the repo next to this one (`../<repo>`), with a bold question line near the top of its README and, if it has one, `docs/images/banner.png`.
2. Add its entry to `portfolio.json`. Set `"demo"` to a file path inside the repo, `""` for the repo's own `index.html`, or `null` for none.
3. Run `python3 scripts/build.py`, then commit this repo, the profile repo and the new repo.
4. On GitHub: turn on Pages for the new repo if it has a demo, then run `python3 scripts/sync_topics.py --apply`.

The build refuses a manifest with a missing field, an unknown lane, a demo file that does not exist, an invalid topic, or more than six pins.

## Files

- `index.html`: the page; text outside the `<!-- gen:... -->` markers is written by hand
- `assets/site.css`: styles (palette and type match the personal banner kit in `../_brand/`)
- `assets/filter.js`: the filter chips (rows combine with AND, chips in a row with OR)
- `assets/img/`: banners, diagrams and screenshots

## Not published

`_preview/` holds local review screenshots. Jekyll skips folders that start with an underscore, and `_config.yml` excludes it explicitly. Do not add a `.nojekyll` file, or `_preview/` would be published.

Copyright 2026 Andrea K. Cook. All rights reserved.
