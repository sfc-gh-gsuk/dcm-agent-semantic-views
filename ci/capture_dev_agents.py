"""Capture agent edits made in the Snowsight UI (Agent Studio) in DEV back into the repo.

Run by .github/workflows/pr.yml before deploy_agents.py; also runnable locally:
    SNOWFLAKE_CONNECTION=default python ci/capture_dev_agents.py

Scope: every agent in the DEV schema from dcm/manifest.yml (ci/scope.py), nothing else.
A UI edit is anything newer than the last version CI committed (comment matches CI_COMMENT):
  1. the LIVE version (a UI draft, not yet published), if it differs from that CI version, else
  2. the newest published version without a CI comment, committed after that CI version.
The spec is written to dcm/post_deploy_agents/<NAME>.yaml with the DEV schema templated
as <% env_suffix %>, so the merge promotes it to PROD. Comparing with the last CI version
(not the repo file) keeps a PR's own YAML edit from being overwritten by the old DEV spec.
"""
import argparse
import json
import os
import re
import subprocess
import sys

import snowflake.connector
import yaml

import scope

ROOT = scope.ROOT
AGENTS_DIR = "dcm/post_deploy_agents"
PLACEHOLDER = "<% env_suffix %>"
CI_COMMENT = re.compile(r"^(pr-\d+-|main-|ci/)")
HEADER = """\
# Agent spec deployed by ci/deploy_agents.py (file name = agent name).
# <% env_suffix %> is replaced with _DEV or '' at deploy time.
# UI edits to the DEV agent are written back here by ci/capture_dev_agents.py.
"""


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def prune(obj):
    """Drop empty dicts/lists (the UI adds "orchestration": {} and "skills": [])."""
    if isinstance(obj, dict):
        out = {k: prune(v) for k, v in obj.items()}
        return {k: v for k, v in out.items() if v not in ({}, [], None)}
    if isinstance(obj, list):
        return [prune(v) for v in obj]
    return obj


def versions(cur, fqn):
    cur.execute(f"SHOW VERSIONS IN AGENT {fqn}")
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    live = next((r for r in rows if not r["name"]), None)
    named = sorted((r for r in rows if r["name"]), key=lambda r: r["created_on"])
    return live, named


def ui_edit(live, named):
    """(label, spec) of the newest UI edit, or None."""
    ci = [r for r in named if CI_COMMENT.match(r["comment"] or "")]
    last_ci = ci[-1] if ci else None
    base = prune(json.loads(last_ci["agent_spec"])) if last_ci else None
    after = [r for r in named if last_ci is None or r["created_on"] > last_ci["created_on"]]
    ui = [r for r in after if not CI_COMMENT.match(r["comment"] or "")]
    published = ui[-1] if ui else None
    newest = prune(json.loads(published["agent_spec"])) if published else base
    # LIVE is newer than any published version, so a draft on top of it wins
    if live and prune(json.loads(live["agent_spec"])) != newest:
        return "LIVE (draft)", live["agent_spec"]
    if published and newest != base:
        return published["name"], published["agent_spec"]
    return None


def templated_yaml(spec_json, dev_schema, templated_schema):
    spec = prune(json.loads(spec_json))
    text = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=1000)
    return HEADER + re.sub(rf"(?<![A-Za-z0-9_$]){re.escape(dev_schema)}(?![A-Za-z0-9_$])",
                           templated_schema, text)


def same_spec(file_text, new_text):
    def load(t):
        return prune(yaml.safe_load(t.replace(PLACEHOLDER, "_DEV")) or {})
    return load(file_text) == load(new_text)


def hand_edited(base, rel, text):
    try:
        merge_base = git("merge-base", base, "HEAD").strip()
        return git("show", f"{merge_base}:{rel}") != text
    except subprocess.CalledProcessError:
        return False


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="origin/main", help="git ref, to warn when the PR also edited the file")
    p.add_argument("--report", help="append a markdown summary here (PR comment)")
    args = p.parse_args()

    dev = scope.schema("DEV")                      # DCM_DEMO.SALES_AI_DEV
    dev_schema = dev.split(".")[1]                 # SALES_AI_DEV
    templated = f"{scope.schema_base()}{PLACEHOLDER}"  # SALES_AI<% env_suffix %>

    conn = snowflake.connector.connect(
        connection_name=os.getenv("SNOWFLAKE_CONNECTION", "default"),
        role=os.getenv("SNOWFLAKE_ROLE", "DCM_DEPLOYER"),
    )
    cur = conn.cursor()
    cur.execute(f"SHOW AGENTS IN SCHEMA {dev}")
    names = [r[1] for r in cur.fetchall()]

    rows, warnings = [], []
    for name in names:
        fqn = f"{dev}.{name}"
        edit = ui_edit(*versions(cur, fqn))
        rel = f"{AGENTS_DIR}/{name}.yaml"
        path = os.path.join(ROOT, rel)
        if not edit:
            rows.append((name, "-", rel, "no UI edit"))
            continue
        label, spec_json = edit
        new = templated_yaml(spec_json, dev_schema, templated)
        if "$$" in new:
            raise SystemExit(f"{fqn} {label}: spec contains $$, which deploy_agents.py cannot quote")
        old = open(path).read() if os.path.exists(path) else ""
        if old and same_spec(old, new):
            rows.append((name, label, rel, "already in repo"))
            continue
        if old and hand_edited(args.base, rel, old):
            warnings.append(f"`{rel}` was also edited in this PR; overwritten by the DEV UI edit ({label}).")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(new)
        rows.append((name, label, rel, "captured" if old else "captured (new file)"))

    lines = [f"## DEV agent capture (`{dev}`)", "| agent | UI edit | file | result |", "|---|---|---|---|"]
    lines += [f"| {n} | {l} | `{r}` | {res} |" for n, l, r, res in rows] or ["| (none) | | | |"]
    lines += [f"\n> Warning: {w}" for w in warnings]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.report:
        with open(args.report, "a") as f:
            f.write(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
