"""Build every portfolio surface from portfolio.json.

One source of truth, four outputs:
  1. index.html   the generated blocks between <!-- gen:NAME --> markers
  2. assets/img   banner images copied from each sibling repo
  3. ../andreakcook/README.md   the GitHub profile page
  4. ../<repo>/README.md        the "At a glance" block in each repo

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
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
ROOT = SITE.parent
MANIFEST = SITE / "portfolio.json"

STACK_GROUPS = {
    "Salesforce": {"Salesforce", "Apex", "Flow", "Validation rules", "Lightning Web Components"},
    "Microsoft": {"Azure", "Entra ID", "Microsoft Graph", "SharePoint", "Power BI", "DAX",
                  "Power Platform", "Dataverse", "Power Automate", "Outlook", "Excel",
                  "Azure SQL Database", "T-SQL"},
    "Claude and MCP": {"Claude", "Claude Code", "MCP"},
    "Python": {"Python", "pytest"},
}


class ManifestError(ValueError):
    """Raised when portfolio.json is missing a field or names something that does not exist."""


def load_manifest() -> dict:
    try:
        data = json.loads(MANIFEST.read_text())
        data["lanes"], data["repos"], data["owner"]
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
    return data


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


def card_html(owner: str, entry: dict, pin_total: int, by_repo: dict[str, dict] | None = None) -> str:
    """One build as a report-style card: question, answer, a facts table, numbered exhibits.

    A card can fold in other builds ("also"): their screenshots, live demos and code links all
    stay on the card, so merging twins never loses a visual or a demo."""
    extras = folded(entry, by_repo or {})
    family = [entry] + [twin for twin, _ in extras]
    attrs = {
        "data-stack": " ".join(sorted({slug(g) for e in family for g in stack_groups(e)})),
        "data-sector": " ".join(sorted({slug(s) for e in family for s in e["sector"]})),
        "data-pinned": "yes" if "pin" in entry else "no",
        "data-demo": "yes" if any(is_live(e) for e in family) else "no",
    }
    attr_text = " ".join(f'{k}="{esc(v)}"' for k, v in attrs.items())
    parts = [f'<article class="card" {attr_text}>', '  <div class="body">']
    pinned = (
        f'<span class="pinned">Pinned · {entry["pin"]:02d} of {pin_total:02d}</span>' if "pin" in entry else ""
    )
    parts.append(f'    <div class="over"><span class="repo">{esc(entry["repo"])}</span>{pinned}</div>')
    parts.append(f'    <h4>{esc(entry["title"])}</h4>')
    parts.append(f'    <span class="k">The question</span><p class="q">{esc(entry["question"])}</p>')
    parts.append(f'    <span class="k">What it shows</span><p class="what">{esc(entry["what"])}</p>')
    rows = [
        ("Status", f'<strong>{esc(entry["status"])}</strong>. {esc(entry["status_note"])}'),
        ("Built with", esc(", ".join(stack_display(entry)))),
    ]
    for twin, label in extras:
        rows.append(("Also built", f'<strong>{esc(label)}</strong>. {esc(", ".join(stack_display(twin)))}. '
                                   f'{esc(twin["status_note"])}'))
    tests = sum(e.get("tests", 0) for e in family)
    evidence = evidence_line({**entry, "tests": tests})
    if evidence:
        rows.append(("Evidence", esc(evidence)))
    facts = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows)
    parts.append(f'    <dl class="facts">{facts}</dl>')
    exhibits = [(entry, source, kind, caption, origin) for source, kind, caption, origin in visuals(entry)]
    for twin, label in extras:
        exhibits += [(twin, source, kind, f"{label}: {caption}", origin) for source, kind, caption, origin in visuals(twin)]
    for number, (owner_entry, source, kind, caption, origin) in enumerate(exhibits, start=1):
        target = visual_target(owner_entry, source)
        parts.append(
            f'    <a class="shot" href="assets/img/{esc(target)}"><span class="label">Exhibit {number}</span>'
            f"<strong>{esc(caption)}</strong>"
            f'<img src="assets/img/{esc(target)}" loading="lazy" alt="{esc(entry["title"])}: {esc(caption)}.">'
            f'<span class="src">Source: {kind.lower()} {esc(origin)}</span></a>'
        )
    links = []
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
    parts.append(f'    <div class="links">{"".join(links)}</div>')
    parts.append("  </div>")
    parts.append("</article>")
    return "\n".join(parts)


def shown(data: dict) -> list[dict]:
    """Builds listed on the site and profile. "site": false keeps a repo public on GitHub, with its
    own README glance block, but leaves it off the card list."""
    return [r for r in data["repos"] if r.get("site", True)]


def build_site_blocks(data: dict) -> dict[str, str]:
    owner = data["owner"]
    repos = shown(data)
    by_lane = {lane["id"]: [r for r in repos if r["lane"] == lane["id"]] for lane in data["lanes"]}
    total_tests = sum(r.get("tests", 0) for r in repos)
    demos = sum(1 for r in repos if is_live(r))

    facts = (
        f'<li><b>{len(repos)}</b><span>Working repos</span></li>\n'
        f'<li><b>{demos}</b><span>Live demos</span></li>\n'
        f'<li><b>{total_tests:,}</b><span>Automated tests</span></li>'
    )

    seat_items = []
    for lane in data["lanes"]:
        count = len(by_lane[lane["id"]])
        label = f"{count} repo{'s' if count != 1 else ''}" if count else "Coming next"
        seat_items.append(
            f'<li><a href="#lane-{lane["id"]}"><span class="n">{lane["n"]}</span>'
            f'<span class="t">{esc(lane["title"])}</span><span class="c">{label}</span></a></li>'
        )

    pinned = sorted((r for r in repos if "pin" in r), key=lambda r: r["pin"])
    pin_items = "\n".join(
        f'<li><a href="#card-{r["repo"]}"><span class="n">{r["pin"]:02d}</span>'
        f'<span class="t">{esc(r["title"])}</span><span class="c">{esc(r["question"])}</span></a></li>'
        for r in pinned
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
        '<div class="filters" role="group" aria-label="Filter the builds">\n'
        '  <div class="row"><span class="label">Show</span>'
        '<button type="button" class="chip" data-filter="pinned" data-value="yes" aria-pressed="false">Pinned</button>'
        '<button type="button" class="chip" data-filter="demo" data-value="yes" aria-pressed="false">Live demo</button></div>\n'
        f'  <div class="row"><span class="label">Stack</span>{stack_chips}</div>\n'
        f'  <div class="row"><span class="label">Sector</span>{sector_chips}</div>\n'
        '  <p class="count" aria-live="polite"></p>\n'
        '</div>'
    )

    lanes_html = []
    pin_total = sum(1 for r in repos if "pin" in r)
    for lane in data["lanes"]:
        items = sorted(by_lane[lane["id"]], key=lambda r: (r.get("pin", 99), r["title"]))
        block = [
            f'<div class="lane" id="lane-{lane["id"]}">',
            '  <div class="lane-head">',
            f'    <div class="num" aria-hidden="true">{lane["n"]}</div>',
            f'    <div><h3>{esc(lane["title"])}</h3>',
            f'    <p>{esc(lane["blurb"])}</p></div>',
            "  </div>",
        ]
        if items:
            block.append('  <div class="cards">')
            for entry in items:
                block.append(card_html(owner, entry, pin_total, {r["repo"]: r for r in data["repos"]}).replace('<article class="card"', f'<article id="card-{entry["repo"]}" class="card"', 1))
            block.append("  </div>")
        elif lane.get("next"):
            block.append(f'  <div class="next"><span class="label">Coming next</span><p>{lane["next"]}</p></div>')
        block.append("</div>")
        lanes_html.append("\n".join(block))

    all_stack = []
    for r in repos:
        for s in r["stack"]:
            if s not in all_stack:
                all_stack.append(s)
    stack_list = "".join(f"<li>{esc(s)}</li>" for s in all_stack)

    return {
        "facts": facts,
        "seatmap": "\n".join(seat_items),
        "pins": pin_items,
        "filters": filters,
        "lanes": "\n\n".join(lanes_html),
        "stack": stack_list,
    }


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
    bits.append(f"**More builds:** [{owner}.github.io](https://{owner}.github.io)")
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
        f"**See every build, filter by stack or sector, and try the live demos:** [{owner}.github.io](https://{owner}.github.io)",
        "",
        "## Start here",
        "",
        "| | Build | The question it answers |",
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
    stack = []
    for r in shown(data):
        for s in r["stack"]:
            if s not in stack:
                stack.append(s)
    lines += [
        "## Stack",
        "",
        " · ".join(stack),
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
