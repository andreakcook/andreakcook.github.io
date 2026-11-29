"""Set each repo's GitHub topic tags from portfolio.json.

Run after the repos exist on GitHub:
    python3 scripts/sync_topics.py            # show what would change
    python3 scripts/sync_topics.py --apply    # write the topics

Uses the gh CLI token for the manifest owner (gh auth token --user <owner>). If gh still
knows the account by an older login name, set "gh_account" in portfolio.json to that name.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MANIFEST = Path(__file__).resolve().parent.parent / "portfolio.json"


TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")


def owner_env(owner: str) -> dict[str, str]:
    result = subprocess.run(["gh", "auth", "token", "--user", owner], capture_output=True, text=True)
    if result.returncode != 0 or not result.stdout.strip():
        raise SystemExit(f"gh is not signed in as {owner}. Run: gh auth login (as {owner}), then retry.")
    return {**os.environ, "GH_TOKEN": result.stdout.strip()}


def gh_api(env: dict[str, str], *args: str, body: str | None = None) -> str:
    result = subprocess.run(["gh", "api", *args], input=body, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"gh api {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the topics to GitHub")
    args = parser.parse_args()
    data = json.loads(MANIFEST.read_text())
    owner = data["owner"]
    env = owner_env(data.get("gh_account", owner))
    failures = 0
    for entry in data["repos"]:
        name = f"{owner}/{entry['repo']}"
        wanted = sorted(entry["topics"])
        bad = [t for t in wanted if not TOPIC.fullmatch(t)]
        if bad or len(wanted) > 20:
            print(f"fail {name}: invalid topics {bad} or more than 20", file=sys.stderr)
            failures += 1
            continue
        try:
            current = sorted(json.loads(gh_api(env, f"repos/{name}/topics"))["names"])
            if current == wanted:
                print(f"ok   {name}")
                continue
            print(f"set  {name}: {', '.join(wanted)}")
            if args.apply:
                gh_api(env, "-X", "PUT", f"repos/{name}/topics", "--input", "-", body=json.dumps({"names": wanted}))
        except RuntimeError as error:
            print(f"fail {name}: {error}", file=sys.stderr)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
