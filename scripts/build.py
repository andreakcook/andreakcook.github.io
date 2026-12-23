"""Build every portfolio surface from portfolio.json.

One source of truth, six outputs:
  1. index.html   the generated blocks between <!-- gen:NAME --> markers
  2. <repo>.html  one whole page per feature build, from _templates/build-page.html
  3. about.html   the long bio, from _templates/about-page.html
  4. assets/img   banner images copied from each sibling repo
  5. ../andreakcook/README.md   the GitHub profile page
  6. ../<repo>/README.md        the "At a glance" block in each repo

Adding a build: add one entry to portfolio.json, then run
    python3 scripts/build.py
Run with --check to fail (exit 1) if any output is out of date, without writing.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import struct
import sys
from pathlib import Path
from typing import NamedTuple

SITE = Path(__file__).resolve().parent.parent
ROOT = SITE.parent
MANIFEST = SITE / "portfolio.json"
PAGE_SHELL = SITE / "_templates" / "build-page.html"
ABOUT_SHELL = SITE / "_templates" / "about-page.html"
ABOUT_PAGE = "about.html"
SITE_URL = "https://andreakcook.com"
PREVIEW_IMAGE = "assets/img/og-portfolio.png"

STACK_GROUPS = {
    "Salesforce": {"Salesforce", "Apex", "Flow", "Validation rules", "Lightning Web Components"},
    "Microsoft": {"Azure", "Entra ID", "Microsoft Graph", "SharePoint", "Power BI", "DAX",
                  "Power Platform", "Dataverse", "Power Automate", "Outlook", "Excel",
                  "Azure SQL Database", "T-SQL"},
    "Claude and MCP": {"Claude", "Claude Code", "MCP"},
    "Python": {"Python", "pytest"},
}

# The Stack strip, most important first: the platforms a buyer chooses, then what is built on
# them, then the languages underneath. Every tool used by a listed build, or by a version
# folded into its card, must appear here.
STACK_ORDER = [
    "Power Platform", "Azure", "Salesforce", "Python", "Claude", "Power BI", "Dataverse", "MCP",
    "Power Automate", "Apex", "Flow", "SQL Server", "Azure SQL Database", "SharePoint", "Entra ID", "T-SQL",
    "DAX", "C#", "Power Query", "Node", "PowerShell",
]

MAX_DECISION_WORDS = 32
MAX_RESULT_LABEL_WORDS = 6
MIN_TABLE_COLUMNS = 2
MIN_TABLE_ROWS = 2
MIN_BIO_PARAGRAPHS = 2
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ManifestError(ValueError):
    """Raised when portfolio.json is missing a field or names something that does not exist."""


def load_manifest() -> dict:
    try:
        data = json.loads(MANIFEST.read_text())
        data["lanes"], data["outcomes"], data["repos"], data["owner"], data["bio"]
    except json.JSONDecodeError as error:
        raise ManifestError(f"portfolio.json is not valid JSON: {error}") from error
    except KeyError as error:
        raise ManifestError(f"portfolio.json is missing the top-level key {error}") from error
    lane_ids = {lane["id"] for lane in data["lanes"]}
    pins = []
    for entry in data["repos"]:
        for field in ("repo", "title", "lane", "question", "what", "stack", "sector", "topics"):
            if not entry.get(field):
                raise ManifestError(f"{entry.get('repo', '?')}: missing '{field}'")
        if entry["lane"] not in lane_ids:
            raise ManifestError(f"{entry['repo']}: unknown lane '{entry['lane']}'")
        if not (ROOT / entry["repo"]).is_dir():
            raise ManifestError(f"{entry['repo']}: no folder at {ROOT / entry['repo']}")
        demo = entry.get("demo")
        if demo and not (ROOT / entry["repo"] / demo).is_file():
            raise ManifestError(f"{entry['repo']}: demo file not found: {demo}")
        if demo == "" and not (ROOT / entry["repo"] / "index.html").is_file():
            raise ManifestError(f"{entry['repo']}: demo is the repo root but there is no index.html")
        for topic in entry["topics"]:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", topic):
                raise ManifestError(f"{entry['repo']}: topic '{topic}' is not a valid GitHub topic")
        if len(entry["topics"]) > 20:
            raise ManifestError(f"{entry['repo']}: GitHub allows at most 20 topics")
        if "stack_label" in entry and not (isinstance(entry["stack_label"], str) and entry["stack_label"].strip()):
            raise ManifestError(f"{entry['repo']}: 'stack_label' must be a non-empty string")
        if "models" in entry and not (isinstance(entry["models"], list) and all(isinstance(m, str) for m in entry["models"])):
            raise ManifestError(f"{entry['repo']}: 'models' must be a list of names")
        if entry.get("status") not in STATUS_LABELS:
            raise ManifestError(f"{entry['repo']}: 'status' must be one of {', '.join(STATUS_LABELS)}")
        if not (isinstance(entry.get("status_note"), str) and entry["status_note"].strip()):
            raise ManifestError(f"{entry['repo']}: missing 'status_note'")
        if entry.get("demo_kind", "live") not in ("live", "walkthrough"):
            raise ManifestError(f"{entry['repo']}: 'demo_kind' must be 'live' or 'walkthrough'")
        if "site" in entry and not isinstance(entry["site"], bool):
            raise ManifestError(f"{entry['repo']}: 'site' must be true or false")
        if entry.get("site") is False and "pin" in entry:
            raise ManifestError(f"{entry['repo']}: a pinned build cannot be hidden from the site")
        for other in entry.get("also", []):
            if not (isinstance(other, dict) and other.get("repo") and other.get("label")):
                raise ManifestError(f"{entry['repo']}: each 'also' item needs 'repo' and 'label'")
        if "pin" in entry:
            pins.append(entry["pin"])
    by_repo = {e["repo"]: e for e in data["repos"]}
    for entry in data["repos"]:
        for other in entry.get("also", []):
            twin = by_repo.get(other["repo"])
            if twin is None:
                raise ManifestError(f"{entry['repo']}: 'also' names {other['repo']}, which is not in the manifest")
            if twin.get("site", True):
                raise ManifestError(f"{other['repo']}: folded into {entry['repo']}'s card, so set \"site\": false")
    if sorted(pins) != list(range(1, len(pins) + 1)) or len(pins) > 6:
        raise ManifestError(f"pins must be 1..n with n <= 6, got {sorted(pins)}")
    check_outcomes(data)
    check_bio(data["bio"])
    return data


def filled(value: object) -> bool:
    """True for text with something in it. Page copy comes straight from the manifest, so a blank would show."""
    return isinstance(value, str) and bool(value.strip())


def check_bio(bio: object) -> None:
    """The About block and the About page print the bio as it stands, so every part must be real text.
    The summary is the About page's link preview, so it must be the bio's own opening, word for word."""
    if not isinstance(bio, dict):
        raise ManifestError("bio: must be an object with 'summary', 'short' and 'long'")
    if not filled(bio.get("short")):
        raise ManifestError("bio: 'short' must be a non-empty string")
    if not filled(bio.get("summary")):
        raise ManifestError("bio: 'summary' must be a non-empty string")
    if not bio["short"].startswith(bio["summary"]):
        raise ManifestError("bio: 'summary' must be the opening of 'short', word for word")
    paragraphs = bio.get("long")
    if not (isinstance(paragraphs, list) and len(paragraphs) >= MIN_BIO_PARAGRAPHS and all(filled(p) for p in paragraphs)):
        raise ManifestError(f"bio: 'long' must be a list of at least {MIN_BIO_PARAGRAPHS} non-empty paragraphs")


def check_outcomes(data: dict) -> None:
    """The site groups its builds by outcome, so every shown build needs one, every outcome needs a
    build, and an outcome can lead with only one feature."""
    ids = []
    for outcome in data["outcomes"]:
        for field in ("id", "n", "title"):
            if not (isinstance(outcome, dict) and filled(outcome.get(field))):
                raise ManifestError(f"each outcome needs 'id', 'n' and 'title', got {outcome}")
        if not re.fullmatch(r"[a-z][a-z0-9-]*", outcome["id"]):
            raise ManifestError(f"outcome id '{outcome['id']}' must be lowercase letters, digits and hyphens")
        ids.append(outcome["id"])
    if len(set(ids)) != len(ids):
        raise ManifestError(f"outcome ids must be unique, got {ids}")
    features: dict[str, str] = {}
    for entry in data["repos"]:
        repo, on_site = entry["repo"], entry.get("site", True)
        if "outcome" in entry and entry["outcome"] not in ids:
            raise ManifestError(f"{repo}: unknown outcome '{entry['outcome']}'")
        if on_site and "outcome" not in entry:
            raise ManifestError(f"{repo}: shown on the site, so it needs an 'outcome'")
        if on_site:
            check_story(entry)
        if "feature" not in entry:
            continue
        if not on_site:
            raise ManifestError(f"{repo}: a feature build cannot be hidden from the site")
        check_feature(entry)
        if entry["outcome"] in features:
            raise ManifestError(
                f"{repo}: outcome '{entry['outcome']}' already has a feature, {features[entry['outcome']]}")
        features[entry["outcome"]] = repo
    for outcome_id in ids:
        if not any(r.get("outcome") == outcome_id for r in shown(data)):
            raise ManifestError(f"outcome '{outcome_id}' has no build shown on the site")


def check_story(entry: dict) -> None:
    """Every solution on the site tells the same story, for a business owner and a technical reader:
    the problem, what was in the way, what was built, and what leaders can do now."""
    story = entry.get("story")
    if not (isinstance(story, dict) and all(filled(story.get(part)) for part in ("problem", "obstacle", "outcome"))):
        raise ManifestError(f"{entry['repo']}: shown on the site, so 'story' needs 'problem', 'obstacle' and 'outcome'")


def check_feature(entry: dict) -> None:
    """A feature gets a page of its own, so its extra content has to be complete and short enough to scan."""
    repo, feature = entry["repo"], entry["feature"]
    if not isinstance(feature, dict):
        raise ManifestError(f"{repo}: 'feature' must be an object")
    if repo == "index":
        raise ManifestError("a feature's page is named after its repo, so a feature repo cannot be called 'index'")
    decisions = feature.get("decisions")
    if not (isinstance(decisions, list) and len(decisions) == 3):
        raise ManifestError(f"{repo}: a feature needs exactly 3 'decisions'")
    for decision in decisions:
        if not (isinstance(decision, dict) and filled(decision.get("lead")) and filled(decision.get("text"))):
            raise ManifestError(f"{repo}: each decision needs 'lead' and 'text'")
        if len(decision["text"].split()) > MAX_DECISION_WORDS:
            raise ManifestError(
                f"{repo}: decision '{decision['lead']}' runs past {MAX_DECISION_WORDS} words")
    rollout = feature.get("rollout")
    if not (isinstance(rollout, list) and 3 <= len(rollout) <= 5 and all(filled(line) for line in rollout)):
        raise ManifestError(f"{repo}: a feature needs 3 to 5 'rollout' lines")
    for field in ("rollout_label", "results_label"):
        check_optional_label(repo, feature, field)
    if "results" in feature:
        check_results(repo, feature["results"])
    if "table" in feature:
        check_table(repo, feature["table"])


def check_optional_label(repo: str, feature: dict, field: str) -> None:
    """A label a feature may override. Leaving it out is fine; a blank one would print an empty heading."""
    if field in feature and not filled(feature[field]):
        raise ManifestError(f"{repo}: '{field}' must be a non-empty string")


def check_table(repo: str, table: object) -> None:
    """A table exhibit is copied from the build's README, so it has to arrive as a complete grid:
    a label, column heads, and rows that each fill every column."""
    if not (isinstance(table, dict) and filled(table.get("label"))):
        raise ManifestError(f"{repo}: 'table' must be an object with a 'label'")
    columns, rows = table.get("columns"), table.get("rows")
    if not (isinstance(columns, list) and len(columns) >= MIN_TABLE_COLUMNS and all(filled(c) for c in columns)):
        raise ManifestError(f"{repo}: 'table' needs at least {MIN_TABLE_COLUMNS} 'columns', each a non-empty string")
    if not (isinstance(rows, list) and len(rows) >= MIN_TABLE_ROWS):
        raise ManifestError(f"{repo}: 'table' needs at least {MIN_TABLE_ROWS} 'rows'")
    for row in rows:
        if not (isinstance(row, list) and len(row) == len(columns) and all(filled(cell) for cell in row)):
            raise ManifestError(f"{repo}: each table row needs {len(columns)} non-empty strings, got {row}")


def check_results(repo: str, results: object) -> None:
    """Results are figures the repo's own README states, shown large, so each needs a value and a short label."""
    if not (isinstance(results, list) and 1 <= len(results) <= 3):
        raise ManifestError(f"{repo}: 'results' must hold 1 to 3 figures")
    for result in results:
        if not (isinstance(result, dict) and filled(result.get("value")) and filled(result.get("label"))):
            raise ManifestError(f"{repo}: each result needs 'value' and 'label'")
        if len(result["label"].split()) > MAX_RESULT_LABEL_WORDS:
            raise ManifestError(
                f"{repo}: result label '{result['label']}' runs past {MAX_RESULT_LABEL_WORDS} words")


def is_live(entry: dict) -> bool:
    """A demo counts as live unless the entry marks it as a screenshot walkthrough."""
    return entry.get("demo") is not None and entry.get("demo_kind") != "walkthrough"


def repo_url(owner: str, repo: str) -> str:
    return f"https://github.com/{owner}/{repo}"


def demo_url(owner: str, entry: dict) -> str | None:
    demo = entry.get("demo")
    if demo is None:
        return None
    return f"https://{owner}.github.io/{entry['repo']}/{demo}"


def stack_groups(entry: dict) -> list[str]:
    """Filter groups come from what the repo runs plus any system it models (see 'models')."""
    names = set(entry["stack"]) | set(entry.get("models", []))
    return [group for group, members in STACK_GROUPS.items() if members & names]


def stack_display(entry: dict) -> list[str]:
    """What the card and README show. 'stack_label' replaces the list when a repo models
    a system it does not run, so the label never implies the modeled tools ship in the repo."""
    label = entry.get("stack_label")
    return [label] if label else list(entry["stack"])


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ---------- site ----------

def esc(text: str) -> str:
    return html.escape(text, quote=True)


MAX_VISUALS = 2


def caption_from(stem: str) -> str:
    words = re.sub(r"^\d+-", "", stem).replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def visuals(entry: dict) -> list[tuple[Path, str, str, str]]:
    """Pick each card's pictures: listed ones, else numbered screenshots, else the how-it-works diagram.

    Each is (file, kind, caption, origin). A listed visual may name a third item, its origin, when
    the picture comes from somewhere other than the repo itself (for example the running system)."""
    images = ROOT / entry["repo"] / "docs" / "images"
    if entry.get("visuals"):
        picked = []
        for item in entry["visuals"]:
            file_name, caption = item[0], item[1]
            origin = item[2] if len(item) > 2 else "from the repo"
            source = images / file_name
            if not source.is_file():
                raise ManifestError(f"{entry['repo']}: visual not found: docs/images/{file_name}")
            picked.append((source, "Diagram" if file_name.startswith("loop") else "Screenshot", caption, origin))
        return picked
    shots = sorted(p for p in images.glob("[0-9]*.png")) if images.is_dir() else []
    if shots:
        return [(p, "Screenshot", caption_from(p.stem), "from the repo") for p in shots[:MAX_VISUALS]]
    loop = images / "loop.png"
    return [(loop, "Diagram", "How it works", "from the repo")] if loop.is_file() else []


def visual_target(entry: dict, source: Path) -> str:
    return f"vis-{entry['repo']}-{source.stem}.png"


STATUS_LABELS = ("In production", "Working demo", "Reference design", "Sample dataset")


def evidence_line(entry: dict) -> str:
    bits = []
    if entry.get("tests"):
        bits.append(f"{entry['tests']} automated tests")
    if entry.get("org_tests"):
        bits.append("Apex tests run in-org")
    return "; ".join(bits)


def folded(entry: dict, by_repo: dict[str, dict]) -> list[tuple[dict, str]]:
    """The builds folded into this card ("also"), each with its label, e.g. "Microsoft Power Platform version"."""
    return [(by_repo[o["repo"]], o["label"]) for o in entry.get("also", [])]


class Exhibit(NamedTuple):
    """One picture on a card: the build it comes from, its file, and how the card describes it."""
    entry: dict
    source: Path
    kind: str
    caption: str
    origin: str


def png_size(source: Path) -> tuple[int, int]:
    """Pixel width and height from the PNG's IHDR header, so every exhibit <img> reserves its
    space before the picture loads and the cards do not jump."""
    try:
        with source.open("rb") as handle:
            header = handle.read(24)
    except OSError as error:
        raise ManifestError(f"{source.relative_to(ROOT)}: cannot be read: {error}") from error
    if len(header) == 24 and header.startswith(PNG_SIGNATURE) and header[12:16] == b"IHDR":
        width, height = struct.unpack(">II", header[16:24])
        if width and height:
            return width, height
    raise ManifestError(f"{source.relative_to(ROOT)}: not a readable PNG")


def exhibits(entry: dict, extras: list[tuple[dict, str]]) -> list[Exhibit]:
    """Every picture on a card: the build's own, then each folded twin's with the twin's label in
    its caption, so merging twins never loses a visual."""
    found = [Exhibit(entry, *visual) for visual in visuals(entry)]
    for twin, label in extras:
        found += [Exhibit(twin, source, kind, f"{label}: {caption}", origin)
                  for source, kind, caption, origin in visuals(twin)]
    return found


def shot_html(title: str, number: int, exhibit: Exhibit) -> str:
    """One numbered exhibit as a link to the full-size picture. assets/viewer.js opens it in place;
    without JavaScript it is still an ordinary link."""
    target = esc(visual_target(exhibit.entry, exhibit.source))
    width, height = png_size(exhibit.source)
    return (
        f'<a class="shot" href="assets/img/{target}"><span class="label">Exhibit {number}</span>'
        f"<strong>{esc(exhibit.caption)}</strong>"
        f'<img src="assets/img/{target}" width="{width}" height="{height}" loading="lazy" '
        f'alt="{esc(title)}: {esc(exhibit.caption)}.">'
        f'<span class="src">Source: {exhibit.kind.lower()} {esc(exhibit.origin)}</span></a>'
    )


def numbered_shots(title: str, found: list[Exhibit]) -> list[str]:
    """Exhibits as links, numbered in the order given, so the viewer's Previous and Next follow the page."""
    return [shot_html(title, number, exhibit) for number, exhibit in enumerate(found, start=1)]


def more_html(shots: list[str]) -> str:
    """Exhibits past the first sit behind one disclosure, so a card stays short until the reader asks."""
    noun = "exhibit" if len(shots) == 1 else "exhibits"
    return f'<details class="more"><summary>{len(shots)} more {noun}</summary>{"".join(shots)}</details>'


def filter_attrs(family: list[dict]) -> str:
    """The data-* attributes assets/filter.js matches on. A card that folds in a twin matches for either build."""
    attrs = {
        "data-stack": " ".join(sorted({slug(g) for e in family for g in stack_groups(e)})),
        "data-sector": " ".join(sorted({slug(s) for e in family for s in e["sector"]})),
        "data-demo": "yes" if any(is_live(e) for e in family) else "no",
    }
    return " ".join(f'{k}="{esc(v)}"' for k, v in attrs.items())


def card_tests(entry: dict, extras: list[tuple[dict, str]]) -> int:
    """The tests a card states: the build's own plus every folded twin's. The page total adds these up,
    so the figure at the top always equals the cards below it."""
    return entry.get("tests", 0) + sum(twin.get("tests", 0) for twin, _ in extras)


def facts_html(entry: dict, extras: list[tuple[dict, str]]) -> str:
    """The facts table: status, what it is built with, each folded twin, and the test evidence."""
    rows = [
        ("Status", f'<strong>{esc(entry["status"])}</strong>. {esc(entry["status_note"])}'),
        ("Built with", esc(", ".join(stack_display(entry)))),
    ]
    for twin, label in extras:
        rows.append(("Also built", f'<strong>{esc(label)}</strong>. {esc(", ".join(stack_display(twin)))}. '
                                   f'{esc(twin["status_note"])}'))
    evidence = evidence_line({**entry, "tests": card_tests(entry, extras)})
    if evidence:
        rows.append(("Evidence", esc(evidence)))
    facts = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows)
    return f'<dl class="facts">{facts}</dl>'


def links_html(owner: str, entry: dict, extras: list[tuple[dict, str]], first: str = "") -> str:
    """Live demos first, then code, for the build and every folded twin, so merging twins never loses a link.
    'first' is a link that goes ahead of them all: a feature summary's way to its own page."""
    links = [first] if first else []
    url = demo_url(owner, entry)
    if url:
        links.append(f'<a class="btn live" href="{esc(url)}">{esc(entry.get("demo_label", "Try it live"))}</a>')
    for twin, label in extras:
        twin_url = demo_url(owner, twin)
        if twin_url:
            links.append(f'<a class="btn live" href="{esc(twin_url)}">{esc(twin.get("demo_label", "Try it live"))} ({esc(label)})</a>')
    links.append(f'<a class="btn" href="{esc(repo_url(owner, entry["repo"]))}">View the code</a>')
    for twin, label in extras:
        links.append(f'<a class="btn" href="{esc(repo_url(owner, twin["repo"]))}">Code: {esc(label)}</a>')
    return f'<div class="links">{"".join(links)}</div>'


def card_html(owner: str, entry: dict, by_repo: dict[str, dict]) -> str:
    """One build as a report-style card: question, answer, a facts table, numbered exhibits.

    A card can fold in other builds ("also"): their screenshots, live demos and code links all
    stay on the card, so merging twins never loses a visual or a demo."""
    extras = folded(entry, by_repo)
    family = [entry] + [twin for twin, _ in extras]
    shots = numbered_shots(entry["title"], exhibits(entry, extras))
    parts = [
        f'<article id="card-{entry["repo"]}" class="card" {filter_attrs(family)}>',
        '  <div class="body">',
        '    <div class="text">',
        f'    <div class="over"><span class="repo">{esc(entry["repo"])}</span></div>',
        f'    <h4>{esc(entry["title"])}</h4>',
        f'    <span class="k">The question</span><p class="q">{esc(entry["question"])}</p>',
        f"    {facts_html(entry, extras)}",
        "    </div>",
    ]
    if shots:
        parts.append('    <div class="exhibits">')
        parts.append(f"      {shots[0]}")
        if len(shots) > 1:
            parts.append(f"      {more_html(shots[1:])}")
        parts.append("    </div>")
    parts += [f"    {story_html(entry)}", f"    {links_html(owner, entry, extras)}", "  </div>", "</article>"]
    return "\n".join(parts)


def feature_order(found: list[Exhibit]) -> tuple[list[Exhibit], list[Exhibit], list[Exhibit]]:
    """Split a feature's exhibits for its own page into the one shown large, the how-it-works diagram
    shown at full width, and the rest. Exhibits are numbered in this order, so the viewer's Previous
    and Next follow the page."""
    lead, later = found[:1], found[1:]
    diagram = [exhibit for exhibit in later if exhibit.kind == "Diagram"][:1]
    rest = [exhibit for exhibit in later if exhibit not in diagram]
    return lead, diagram, rest


def summary_exhibit(found: list[Exhibit]) -> list[Exhibit]:
    """The one picture a feature summary leads with: the how-it-works diagram, or the first exhibit
    when a build has no diagram. A list, so a build with no pictures shows none."""
    diagrams = [exhibit for exhibit in found if exhibit.kind == "Diagram"]
    return (diagrams or found)[:1]


def page_name(entry: dict) -> str:
    """A feature build's own page sits at the site root, named after its repo."""
    return f"{entry['repo']}.html"


def label_html(text: str, tag: str) -> str:
    """The small label over a section. On a build page it is an h2, so the page has an outline a screen
    reader can step through; inside a home page card, which already sits under headings, it is a span."""
    return f'<{tag} class="k">{esc(text)}</{tag}>'


def ask_html(entry: dict, tag: str = "span") -> str:
    """The decision a feature build answers. The summary and the build page both lead with it."""
    return f'<div class="ask">{label_html("The decision", tag)}<p class="q">{esc(entry["question"])}</p></div>'


def story_html(entry: dict, tag: str = "span") -> str:
    """The solution's story in four labeled steps. Cards, summaries and build pages all tell it the same way."""
    story = entry["story"]
    steps = (
        ("The business problem", story["problem"]),
        ("What gets in the way", story["obstacle"]),
        ("The solution", entry["what"]),
        ("What leaders can do now", story["outcome"]),
    )
    blocks = "".join(f'<div class="step">{label_html(label, tag)}<p class="what">{esc(text)}</p></div>' for label, text in steps)
    return f'<div class="four-steps">{blocks}</div>'


def results_html(feature: dict, tag: str = "span") -> str:
    """The figures the build's README states, set large near the top of a feature. 'results_label' names
    the README section they come from when they describe the build itself and not a sample run."""
    label = feature.get("results_label", "From the sample run")
    figures = "".join(
        f'<div><dt>{esc(result["label"])}</dt><dd>{esc(result["value"])}</dd></div>'
        for result in feature["results"]
    )
    return f'<div class="figures">{label_html(label, tag)}<dl class="results">{figures}</dl></div>'


def decisions_html(feature: dict) -> str:
    """Three design decisions as a numbered list; the stylesheet draws the numbers."""
    items = "".join(
        f'<li><strong>{esc(decision["lead"])}</strong> <span>{esc(decision["text"])}</span></li>'
        for decision in feature["decisions"]
    )
    return f'<div>{label_html("Design decisions", "h2")}<ol class="decisions">{items}</ol></div>'


def rollout_html(feature: dict) -> str:
    """What the sample build leaves for a rollout. 'rollout_label' names the section of the repo's own
    docs the lines come from when it has no rollout list, so the heading never claims more than its source."""
    label = feature.get("rollout_label", "What a rollout adds")
    items = "".join(f"<li>{esc(line)}</li>" for line in feature["rollout"])
    return f'<div class="rollout">{label_html(label, "h2")}<ul>{items}</ul></div>'


def table_row_html(row: list[str]) -> str:
    """One table row: the first cell names it, the rest are its figures. A row whose figures are all
    zero is the proof that nothing is left over, so it is marked for the stylesheet to set apart."""
    marker = ' class="nil"' if all(cell == "0" for cell in row[1:]) else ""
    cells = "".join(f"<td>{esc(cell)}</td>" for cell in row[1:])
    return f'<tr{marker}><th scope="row">{esc(row[0])}</th>{cells}</tr>'


def table_html(entry: dict) -> str:
    """The table a build's README states, as a real table so it can be read by row and column. The
    last row is the total the others bridge to, so it goes in the footer. The wrapper scrolls sideways
    on a narrow screen, and takes focus so a keyboard can scroll it too."""
    table = entry["feature"]["table"]
    caption_id = f"table-{entry['repo']}"
    heads = "".join(f'<th scope="col">{esc(column)}</th>' for column in table["columns"])
    body = "".join(table_row_html(row) for row in table["rows"][:-1])
    return (
        f'<div class="tabled"><div class="scroll" role="region" aria-labelledby="{caption_id}" tabindex="0">'
        f'<table><caption id="{caption_id}">{esc(table["label"])}</caption>'
        f"<thead><tr>{heads}</tr></thead><tbody>{body}</tbody>"
        f'<tfoot>{table_row_html(table["rows"][-1])}</tfoot></table></div>'
        '<p class="src">Source: repo README</p></div>'
    )


def gallery_html(shots: list[str]) -> str:
    """The exhibits a build page has not shown yet, all open in a grid. One on its own is marked, so
    the stylesheet can sit it beside the rollout panel and not leave half a row empty."""
    classes = "gallery solo" if len(shots) == 1 else "gallery"
    return f'<div class="{classes}">{label_html("Evidence", "h2")}<div class="shots">{"".join(shots)}</div></div>'


def feature_html(owner: str, entry: dict, by_repo: dict[str, dict], flip: bool) -> str:
    """The build an outcome leads with, as a summary: the decision, the figures, what was built, the
    facts and the how-it-works diagram. The depth (design decisions, every other exhibit, the rollout)
    is on the build's own page, which the title and the first button open.

    It stays an <article class="card"> so the filters and the exhibit viewer treat it like any other
    build. 'flip' mirrors the two columns, so consecutive outcomes do not look alike."""
    feature = entry["feature"]
    extras = folded(entry, by_repo)
    family = [entry] + [twin for twin, _ in extras]
    shots = numbered_shots(entry["title"], summary_exhibit(exhibits(entry, extras)))
    page = esc(page_name(entry))
    classes = "card feature flip" if flip else "card feature"
    parts = [
        f'<article id="card-{entry["repo"]}" class="{classes}" {filter_attrs(family)}>',
        '  <div class="body">',
        '    <header class="intro">',
        f'      <div class="over"><span class="repo">{esc(entry["repo"])}</span></div>',
        f'      <h4><a href="{page}">{esc(entry["title"])}</a></h4>',
        "    </header>",
        f"    {ask_html(entry)}",
    ]
    if "results" in feature:
        parts.append(f"    {results_html(feature)}")
    parts += [f"    {story_html(entry)}", f"    {facts_html(entry, extras)}"]
    parts += [f'    <div class="lead">{shot}</div>' for shot in shots]
    read = f'<a class="btn solid" href="{page}">See the solution</a>'
    parts += [f"    {links_html(owner, entry, extras, first=read)}", "  </div>", "</article>"]
    return "\n".join(parts)


def page_intro_html(entry: dict, outcome: dict) -> str:
    """The band a build page opens with: the way back, the outcome the build belongs to, the title as
    the page's one h1, then the decision beside the figures."""
    feature = entry["feature"]
    brief = ask_html(entry, "h2") + (results_html(feature, "h2") if "results" in feature else "")
    return "\n".join([
        '  <header class="build-head">',
        '    <div class="wrap">',
        '      <nav class="trail" aria-label="Breadcrumb">',
        '        <a class="back" href="index.html#work">All work</a>',
        f'        <a class="group" href="index.html#outcome-{outcome["id"]}">'
        f'<span class="n">{esc(outcome["n"])}</span><span class="t">{esc(outcome["title"])}</span></a>',
        "      </nav>",
        f'      <h1>{esc(entry["title"])}</h1>',
        f'      <div class="brief">{brief}</div>',
        "    </div>",
        "  </header>",
    ])


def page_article_html(owner: str, entry: dict, by_repo: dict[str, dict], outcome: dict) -> str:
    """One feature build in depth: what was built beside its first exhibit, the design decisions, the
    how-it-works diagram, the README table, every other exhibit, the rollout and the links.

    All of it sits in one <article class="card">, because assets/viewer.js steps through the exhibits
    of the card a picture belongs to."""
    feature = entry["feature"]
    extras = folded(entry, by_repo)
    lead, diagram, rest = feature_order(exhibits(entry, extras))
    shots = numbered_shots(entry["title"], lead + diagram + rest)
    shown_first = len(lead) + len(diagram)
    parts = [
        '<article class="card build">',
        page_intro_html(entry, outcome),
        '  <div class="sheet">',
        '    <div class="wrap">',
        f'      {story_html(entry, "h2")}',
        '      <div class="overview">',
        f'        <div class="text">{facts_html(entry, extras)}</div>',
    ]
    parts += [f'        <div class="exhibits">{shot}</div>' for shot in shots[:len(lead)]]
    parts += ["      </div>", f"      {decisions_html(feature)}"]
    parts += [f'      <div>{shot}</div>' for shot in shots[len(lead):shown_first]]
    if "table" in feature:
        parts.append(f"      {table_html(entry)}")
    if rest:
        parts.append(f"      {gallery_html(shots[shown_first:])}")
    parts += [f"      {rollout_html(feature)}", f"      {links_html(owner, entry, extras)}",
              "    </div>", "  </div>", "</article>"]
    return "\n".join(parts)


def pager_link(side: str, label: str, build: dict) -> str:
    """One step of the pager: which way it goes, and the title of the build it opens."""
    return (f'<a class="{side}" href="{esc(page_name(build))}"><span class="label">{label}</span>'
            f'<strong>{esc(build["title"])}</strong></a>')


def pager_html(builds: list[dict], position: int) -> str:
    """The way on from a build page: the feature builds either side of this one, in outcome order,
    and back to all work. The order wraps at both ends, so every page offers both directions."""
    links = ['<a class="all btn" href="index.html#work">All work</a>']
    if len(builds) > 1:
        previous, following = builds[position - 1], builds[(position + 1) % len(builds)]
        links = [pager_link("prev", "Previous solution", previous), *links, pager_link("next", "Next solution", following)]
    return f'<nav class="pager" aria-label="Solutions"><div class="wrap">{"".join(links)}</div></nav>'


def preview_meta() -> str:
    """The link-preview tags every page shares. The size is read from the image itself, so the tags
    cannot drift from the file, and a missing image stops the build."""
    width, height = png_size(SITE / PREVIEW_IMAGE)
    return "\n".join([
        '<meta property="og:type" content="website">',
        f'<meta property="og:image" content="{SITE_URL}/{PREVIEW_IMAGE}">',
        f'<meta property="og:image:width" content="{width}">',
        f'<meta property="og:image:height" content="{height}">',
        '<meta name="twitter:card" content="summary_large_image">',
    ])


def head_html(title: str, summary: str, page: str, share_title: str | None = None) -> str:
    """The head tags that differ from page to page: the title, the address, and a link preview
    that carries the page's own summary. A shared link shows the page title unless the page
    names a share title that reads better on its own."""
    url = f"{SITE_URL}/{page}"
    title, summary, share_title = esc(title), esc(summary), esc(share_title or title)
    return "\n".join([
        f"<title>{title} | Andrea K. Cook</title>",
        f'<meta name="description" content="{summary}">',
        f'<link rel="canonical" href="{url}">',
        f'<meta property="og:title" content="{share_title}">',
        f'<meta property="og:description" content="{summary}">',
        f'<meta property="og:url" content="{url}">',
        preview_meta(),
    ])


def page_head_html(entry: dict) -> str:
    """A build page's link preview carries the build's question."""
    return head_html(entry["title"], entry["question"], page_name(entry))


def home_block(index_text: str, tag: str, css_class: str) -> str:
    """The top bar and the footer are written by hand once, on the home page. Build pages reuse them
    with the in-page links pointed back at the home page, so the two can never drift apart."""
    found = re.search(rf'<{tag} class="{css_class}">.*?</{tag}>', index_text, re.S)
    if not found:
        raise ManifestError(f'index.html: no <{tag} class="{css_class}"> to reuse on the build pages')
    return found.group(0).replace('href="#', 'href="index.html#')


def shown(data: dict) -> list[dict]:
    """Builds listed on the site and profile. "site": false keeps a repo public on GitHub, with its
    own README glance block, but leaves it off the card list."""
    return [r for r in data["repos"] if r.get("site", True)]


def site_stack(data: dict) -> list[str]:
    """Every tool used by a listed build or by a version folded into its card, in STACK_ORDER."""
    by_repo = {r["repo"]: r for r in data["repos"]}
    tools = set()
    for r in shown(data):
        tools.update(r["stack"])
        for twin, _ in folded(r, by_repo):
            tools.update(twin["stack"])
    unplaced = sorted(tools - set(STACK_ORDER))
    if unplaced:
        raise ManifestError(f"add to STACK_ORDER in scripts/build.py: {', '.join(unplaced)}")
    return [s for s in STACK_ORDER if s in tools]


def plural(count: int, noun: str) -> str:
    return noun if count == 1 else f"{noun}s"


def outcome_builds(data: dict, outcome_id: str) -> list[dict]:
    """An outcome's builds in page order: its feature first, then the rest, most finished status first."""
    builds = [r for r in shown(data) if r["outcome"] == outcome_id]
    return sorted(builds, key=lambda r: ("feature" not in r, STATUS_LABELS.index(r["status"]), r["title"]))


def outcome_html(owner: str, outcome: dict, builds: list[dict], by_repo: dict[str, dict], alternate: bool) -> str:
    """One outcome as a group of work: its title, a summary of its feature build, then its other
    builds as cards. Every second group sits on a sand band with its feature mirrored, so the groups
    do not all look the same."""
    cards = [build for build in builds if "feature" not in build]
    block = [
        f'<div class="outcome{" band" if alternate else ""}" id="outcome-{outcome["id"]}">',
        '  <div class="wrap">',
        '    <header class="outcome-head">',
        f'      <span class="num" aria-hidden="true">{esc(outcome["n"])}</span>',
        f'      <h3>{esc(outcome["title"])}</h3>',
        f'      <span class="tally">{len(builds)} {plural(len(builds), "solution")}</span>',
        "    </header>",
    ]
    block += [feature_html(owner, build, by_repo, flip=alternate) for build in builds if "feature" in build]
    if cards:
        block.append('    <div class="cards">')
        block += [card_html(owner, build, by_repo) for build in cards]
        block.append("    </div>")
    block += ["  </div>", "</div>"]
    return "\n".join(block)


def build_site_blocks(data: dict) -> dict[str, str]:
    owner = data["owner"]
    repos = shown(data)
    by_repo = {r["repo"]: r for r in data["repos"]}
    grouped = [(outcome, outcome_builds(data, outcome["id"])) for outcome in data["outcomes"]]
    total_tests = sum(card_tests(r, folded(r, by_repo)) for r in repos)
    demos = sum(1 for r in repos if is_live(r))

    evidence = "\n".join(
        f"<li><b>{count:,}</b> {label}</li>"
        for count, label in (
            (len(repos), f'{plural(len(repos), "solution")} you can open'),
            (demos, plural(demos, "live demo")),
            (total_tests, plural(total_tests, "automated test")),
        )
    )

    outcome_items = "\n".join(
        f'<li><a href="#outcome-{outcome["id"]}"><span class="n">{esc(outcome["n"])}</span>'
        f'<span class="t">{esc(outcome["title"])}</span>'
        f'<span class="c">{len(builds)} {plural(len(builds), "solution")}</span></a></li>'
        for outcome, builds in grouped
    )

    stack_chips = "".join(
        f'<button type="button" class="chip" data-filter="stack" data-value="{slug(g)}" aria-pressed="false">{esc(g)}</button>'
        for g in STACK_GROUPS
    )
    sectors = sorted({s for r in repos for s in r["sector"]})
    sector_chips = "".join(
        f'<button type="button" class="chip" data-filter="sector" data-value="{slug(s)}" aria-pressed="false">{esc(s)}</button>'
        for s in sectors
    )
    filters = (
        '<div class="filters" role="group" aria-label="Filter the solutions">\n'
        '  <div class="row"><span class="label">Show</span>'
        '<button type="button" class="chip" data-filter="demo" data-value="yes" aria-pressed="false">Live demo</button></div>\n'
        f'  <div class="row"><span class="label">Stack</span>{stack_chips}</div>\n'
        f'  <div class="row"><span class="label">Sector</span>{sector_chips}</div>\n'
        '  <p class="count" aria-live="polite"></p>\n'
        '  <div class="empty" hidden><p>No solutions match.</p>'
        '<button type="button" class="clear">Clear filters</button></div>\n'
        '</div>'
    )

    work = "\n\n".join(
        outcome_html(owner, outcome, builds, by_repo, alternate=position % 2 == 1)
        for position, (outcome, builds) in enumerate(grouped)
    )

    stack_list = "".join(f"<li>{esc(s)}</li>" for s in site_stack(data))

    return {
        "preview": preview_meta(),
        "about": "\n".join([
            f'        <p class="story">{esc(data["bio"]["short"])}</p>',
            f'        <p class="full"><a class="btn" href="{ABOUT_PAGE}">Full bio</a></p>',
        ]),
        "evidence": evidence,
        "outcomes": outcome_items,
        "filters": filters,
        "work": work,
        "stack": stack_list,
    }


def feature_builds(data: dict) -> list[tuple[dict, dict]]:
    """Every feature build with its outcome, in outcome order: the order the build pages step through."""
    return [(build, outcome) for outcome in data["outcomes"]
            for build in outcome_builds(data, outcome["id"]) if "feature" in build]


def read_shell(shell: Path) -> str:
    try:
        return shell.read_text()
    except OSError as error:
        raise ManifestError(f"{shell.relative_to(SITE)}: cannot be read: {error}") from error


def shared_blocks(index_text: str) -> dict[str, str]:
    """The top bar and the footer every other page borrows from the home page."""
    return {"top": home_block(index_text, "header", "top"), "foot": home_block(index_text, "footer", "foot dark")}


def about_page(data: dict, index_text: str) -> dict[Path, str]:
    """The About page: the shell in _templates/about-page.html with the long bio from the manifest,
    under the same top bar and footer as every other page. A shared link shows her name over the
    bio's opening sentence."""
    bio = data["bio"]
    blocks = {
        "head": head_html("About", bio["summary"], ABOUT_PAGE, share_title="Andrea K. Cook"),
        **shared_blocks(index_text),
        "bio": "\n".join(f"      <p>{esc(paragraph)}</p>" for paragraph in bio["long"]),
    }
    return {SITE / ABOUT_PAGE: replace_blocks(read_shell(ABOUT_SHELL), blocks, ABOUT_SHELL.name)}


def build_pages(data: dict, index_text: str) -> dict[Path, str]:
    """One whole page per feature build: the shell in _templates/build-page.html with its blocks
    filled. The card and exhibit pieces are the ones the home page uses, so the two cannot disagree."""
    shell = read_shell(PAGE_SHELL)
    owner = data["owner"]
    by_repo = {r["repo"]: r for r in data["repos"]}
    features = feature_builds(data)
    builds = [build for build, _ in features]
    shared = shared_blocks(index_text)
    pages: dict[Path, str] = {}
    for position, (build, outcome) in enumerate(features):
        blocks = {
            "head": page_head_html(build),
            **shared,
            "build": page_article_html(owner, build, by_repo, outcome) + "\n" + pager_html(builds, position),
        }
        pages[SITE / page_name(build)] = replace_blocks(shell, blocks, PAGE_SHELL.name)
    return pages


def replace_blocks(text: str, blocks: dict[str, str], where: str) -> str:
    for name, body in blocks.items():
        pattern = re.compile(rf"(<!-- gen:{name} -->)(.*?)(<!-- /gen:{name} -->)", re.S)
        if not pattern.search(text):
            raise ManifestError(f"{where}: marker <!-- gen:{name} --> not found")
        text = pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text, count=1)
    return text


# ---------- READMEs ----------

def glance_block(owner: str, entry: dict) -> str:
    bits = []
    url = demo_url(owner, entry)
    if url:
        prefix = "See the walkthrough" if entry.get("demo_kind") == "walkthrough" else "Try it live"
        bits.append(f"**{prefix}:** [{entry.get('demo_label', 'open the demo')}]({url})")
    bits.append("**Stack:** " + " · ".join(stack_display(entry)))
    if entry.get("tests"):
        org = ", plus Apex tests that run in a Salesforce org" if entry.get("org_tests") else ""
        bits.append(f"**Tests:** {entry['tests']} passing{org}")
    bits.append(f"**More solutions:** [{owner}.github.io](https://{owner}.github.io)")
    return "<!-- portfolio:glance -->\n**At a glance**\n\n" + "  \n".join(bits) + "\n<!-- /portfolio:glance -->"


def with_glance(readme: str, block: str, repo: str) -> str:
    pattern = re.compile(r"<!-- portfolio:glance -->.*?<!-- /portfolio:glance -->", re.S)
    if pattern.search(readme):
        updated = pattern.sub(lambda _m: block, readme, count=1)
        return re.sub(r"(<!-- /portfolio:glance -->)\n*", r"\1\n\n", updated, count=1)
    question = re.search(r"^\*\*[^\n]*\?[^\n]*\*\*[ \t]*$", readme, re.M)
    if not question:
        raise ManifestError(f"{repo}: README has no bold question line to anchor the glance block")
    insert_at = question.end()
    return readme[:insert_at] + "\n\n" + block + readme[insert_at:]


def profile_readme(data: dict) -> str:
    owner = data["owner"]
    pinned = sorted((r for r in shown(data) if "pin" in r), key=lambda r: r["pin"])
    lines = [
        "![Andrea K. Cook: I build inside the systems you already own.](images/banner.png)",
        "",
        "I build data foundations and AI tools for growing businesses and nonprofits: getting data from "
        "separate systems into one clear picture, then building and running the tools that put it to work.",
        "",
        f"**See every solution, filter by stack or sector, and try the live demos:** [{owner}.github.io](https://{owner}.github.io)",
        "",
        "## Start here",
        "",
        "| | Solution | The question it answers |",
        "| --- | --- | --- |",
    ]
    for r in pinned:
        lines.append(f"| {r['pin']} | [{r['title']}]({repo_url(owner, r['repo'])}) | {r['question']} |")
    lines += ["", "## Four kinds of work", ""]
    for lane in data["lanes"]:
        items = sorted((r for r in shown(data) if r["lane"] == lane["id"]), key=lambda r: (r.get("pin", 99), r["title"]))
        lines.append(f"**{lane['title']}.** {lane['blurb']}")
        lines.append("")
        if items:
            for r in items:
                demo = demo_url(owner, r)
                kind = "walkthrough" if r.get("demo_kind") == "walkthrough" else "live demo"
                live = f" · [{kind}]({demo})" if demo else ""
                also = "".join(f" · also [{twin['repo']}]({repo_url(owner, twin['repo'])}) ({label})"
                               for twin, label in folded(r, {e["repo"]: e for e in data["repos"]}))
                lines.append(f"- [{r['repo']}]({repo_url(owner, r['repo'])}): {r['question']}{live}{also}")
        else:
            lines.append("- Coming next.")
        lines.append("")
    lines += [
        "## Stack",
        "",
        " · ".join(site_stack(data)),
        "",
        "## Contact",
        "",
        "[LinkedIn: linkedin.com/in/andreakcook](https://www.linkedin.com/in/andreakcook)",
        "",
        "<sub>This page is generated from "
        f"[portfolio.json](https://github.com/{owner}/{owner}.github.io/blob/main/portfolio.json).</sub>",
        "",
    ]
    return "\n".join(lines)


# ---------- main ----------

def plan_writes(data: dict) -> dict[Path, str]:
    owner = data["owner"]
    writes: dict[Path, str] = {}
    index = SITE / "index.html"
    writes[index] = replace_blocks(index.read_text(), build_site_blocks(data), "index.html")
    writes.update(build_pages(data, writes[index]))
    writes.update(about_page(data, writes[index]))
    writes[ROOT / owner / "README.md"] = profile_readme(data)
    for entry in data["repos"]:
        readme = ROOT / entry["repo"] / "README.md"
        writes[readme] = with_glance(readme.read_text(), glance_block(owner, entry), entry["repo"])
    return writes


def copy_banners(data: dict, check: bool) -> list[str]:
    missing = []
    for entry in data["repos"]:
        source = ROOT / entry["repo"] / "docs" / "images" / "banner.png"
        target = SITE / "assets" / "img" / f"banner-{entry['repo']}.png"
        if source.exists() and (not target.exists() or source.read_bytes() != target.read_bytes()):
            missing.append(target.name)
            if not check:
                shutil.copyfile(source, target)
        for visual, _kind, _caption, _origin in visuals(entry):
            target = SITE / "assets" / "img" / visual_target(entry, visual)
            if not target.exists() or visual.read_bytes() != target.read_bytes():
                missing.append(target.name)
                if not check:
                    shutil.copyfile(visual, target)
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report stale outputs without writing")
    args = parser.parse_args()
    try:
        data = load_manifest()
        stale_banners = copy_banners(data, args.check)
        writes = plan_writes(data)
    except ManifestError as error:
        print(f"portfolio build failed: {error}", file=sys.stderr)
        return 2
    stale = [p for p, text in writes.items() if not p.exists() or p.read_text() != text]
    if args.check:
        for p in stale:
            print(f"out of date: {p.relative_to(ROOT)}")
        for name in stale_banners:
            print(f"out of date: assets/img/{name}")
        return 1 if (stale or stale_banners) else 0
    for p in stale:
        p.write_text(writes[p])
    print(f"wrote {len(stale)} files, copied {len(stale_banners)} banners, {len(data['repos'])} builds in the manifest")
    return 0


if __name__ == "__main__":
    sys.exit(main())
