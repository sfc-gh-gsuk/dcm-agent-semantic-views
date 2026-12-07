"""Sync Studio-saved YAML in cortex_project/ into DCM definition files.

cortex_project/ is the only source; the files written here are generated. CI runs --all so
every generated file is rebuilt from cortex_project/ on each PR:
    SNOWFLAKE_CONNECTION=default python ci/sync_studio.py --all      # every artifact (CI)
    SNOWFLAKE_CONNECTION=default python ci/sync_studio.py            # only changed vs origin/main

For each artifact listed in cortex_project/cortex-project.yaml it calls
DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT (validates the YAML, applies it to DEV, returns
DCM text) and writes the result:
  semantic_view -> replaces the matching DEFINE SEMANTIC VIEW statement under
                   dcm/sources/definitions/ (or creates <schema>/<name>.sql)
  agent         -> dcm/post_deploy_agents/<NAME>.yaml (deployed by ci/deploy_agents.py)
A YAML file in cortex_project/ that isn't listed in the manifest fails the sync.
A hand edit to a generated file is overwritten and a warning goes into the PR comment (--report).
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

import snowflake.connector
import yaml

import scope

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CORTEX_DIR = "cortex_project"
MANIFEST = f"{CORTEX_DIR}/cortex-project.yaml"
DEFINITIONS = "dcm/sources/definitions"
AGENTS_DIR = "dcm/post_deploy_agents"
PROC = "DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT"
# Studio writes this manifest and its spellings vary (agent entries come back as cortex_agent);
# map them to the kinds the proc understands. Artifact types only: environments come from scope.
KINDS = {"semantic_view": "semantic_view", "agent": "agent", "cortex_agent": "agent"}


def resolve(a, src, studio_schema):
    """(kind, target object). The key under targets: is Studio's own label (default, dev, ...)
    and isn't used: take the only target, or the one saved in the studio target's schema."""
    kind = KINDS.get(str(a.get("type", "")).strip().lower())
    if not kind:
        raise SystemExit(f"{src}: unsupported artifact type {a.get('type')!r} "
                         f"(expected one of {', '.join(KINDS)}); add it to KINDS in ci/sync_studio.py")
    objects = [t["object"] for t in (a.get("targets") or {}).values() if (t or {}).get("object")]
    if len(objects) > 1:
        objects = [o for o in objects if o.upper().rsplit(".", 1)[0] == studio_schema.upper()]
    if len(objects) != 1:
        raise SystemExit(f"{src}: needs exactly one target object in {studio_schema} "
                         f"(studio_target in ci/environments.yml) in {MANIFEST}")
    return kind, objects[0]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def changed_paths(base):
    out = git("diff", "--name-only", f"{base}...HEAD", "--", CORTEX_DIR, "dcm")
    return {p.strip() for p in out.splitlines() if p.strip()}


def hand_edited(base, rel, head_text):
    """True if the PR changed a file that already existed on the base branch."""
    merge_base = git("merge-base", base, "HEAD").strip()
    try:
        base_text = git("show", f"{merge_base}:{rel}")
    except subprocess.CalledProcessError:
        return False  # new or moved file
    return base_text != head_text


def statement_end(text, start):
    """Index just past the ';' ending the statement at `start` (skips quotes, $$, -- comments)."""
    i, n = start, len(text)
    while i < n:
        c = text[i]
        if c == "'":
            i += 1
            while i < n:
                if text[i] == "'" and text[i + 1:i + 2] == "'":
                    i += 2
                elif text[i] == "'":
                    break
                else:
                    i += 1
        elif text.startswith("$$", i):
            j = text.find("$$", i + 2)
            i = n if j < 0 else j + 1
        elif text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif c == ";":
            return i + 1
        i += 1
    raise ValueError("Unterminated statement")


def define_pattern(fqn):
    parts = [re.escape(p) for p in fqn.split(".")]
    return re.compile(r"DEFINE\s+SEMANTIC\s+VIEW\s+" + r"\s*\.\s*".join(parts) + r"(?![A-Za-z0-9_$])",
                      re.IGNORECASE)


def write_semantic_view(ddl, templated_fqn, base, warnings):
    pattern = define_pattern(templated_fqn)
    hits = []
    for path in sorted(glob.glob(os.path.join(ROOT, DEFINITIONS, "**", "*.sql"), recursive=True)):
        with open(path) as f:
            text = f.read()
        for m in pattern.finditer(text):
            hits.append((path, text, m.start()))
    if len(hits) > 1:
        raise SystemExit(f"{templated_fqn} is defined more than once: " + ", ".join(os.path.relpath(h[0], ROOT) for h in hits))

    if hits:
        path, text, start = hits[0]
        end = statement_end(text, start)
        new_text = text[:start] + ddl.rstrip() + text[end:]
    else:
        _, schema, name = templated_fqn.split(".")
        folder = schema.replace("{{env_suffix}}", "").lower()
        path = os.path.join(ROOT, DEFINITIONS, folder, f"{name.lower()}.sql")
        text, new_text = "", ddl
    return write_if_changed(path, text, new_text, base, warnings)


def write_if_changed(path, old, new, base, warnings):
    rel = os.path.relpath(path, ROOT)
    if old == new:
        return rel, False
    if hand_edited(base, rel, old):
        warnings.append(f"`{rel}` was also edited in this PR; overwritten from the Studio YAML.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(new)
    return rel, True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="origin/main", help="git ref to diff against")
    p.add_argument("--all", action="store_true", help="sync every artifact, not just changed ones")
    p.add_argument("--report", help="write a markdown summary here (PR comment)")
    args = p.parse_args()

    manifest_path = os.path.join(ROOT, MANIFEST)
    if not os.path.exists(manifest_path):
        print(f"No {MANIFEST}; nothing to sync.")
        return 0
    with open(manifest_path) as f:
        artifacts = (yaml.safe_load(f) or {}).get("artifacts") or []
    listed = {os.path.normpath(a["path"]) for a in artifacts}
    on_disk = {os.path.relpath(p, os.path.join(ROOT, CORTEX_DIR))
               for p in glob.glob(os.path.join(ROOT, CORTEX_DIR, "**", "*.yaml"), recursive=True)}
    unlisted = sorted(on_disk - listed - {os.path.basename(MANIFEST)})
    if unlisted:
        raise SystemExit(f"Not listed in {MANIFEST}, so they would never deploy: "
                         + ", ".join(f"{CORTEX_DIR}/{p}" for p in unlisted))
    changed = changed_paths(args.base)
    sync_all = args.all or MANIFEST in changed
    todo = [a for a in artifacts if sync_all or f"{CORTEX_DIR}/{a['path']}" in changed]
    if not todo:
        print("No changed Studio artifacts.")
        return 0

    conn = snowflake.connector.connect(
        connection_name=os.getenv("SNOWFLAKE_CONNECTION", "default"),
        role=os.getenv("SNOWFLAKE_ROLE", "DCM_DEPLOYER"),
    )
    cur = conn.cursor()
    studio = scope.studio_target()
    studio_schema, suffix = scope.schema(studio), scope.env_suffix(studio)
    rows, warnings = [], []
    for a in todo:
        src = f"{CORTEX_DIR}/{a['path']}"
        kind, target = resolve(a, src, studio_schema)
        with open(os.path.join(ROOT, src)) as f:
            yaml_text = f.read()
        try:
            cur.execute(f"CALL {PROC}(%s, %s, %s, %s)", (kind, yaml_text, target, suffix))
        except snowflake.connector.errors.ProgrammingError as e:
            raise SystemExit(f"{src}: {e.msg}")
        out = json.loads(cur.fetchone()[0])

        if kind == "semantic_view":
            db, schema, name = out["target_object"].split(".")
            templated = f"{db}.{re.sub(re.escape(suffix) + '$', '', schema, flags=re.IGNORECASE)}{{{{env_suffix}}}}.{name}"
            dest, wrote = write_semantic_view(out["ddl"], templated, args.base, warnings)
        elif kind == "agent":
            name = out["target_object"].split(".")[-1]
            path = os.path.join(ROOT, AGENTS_DIR, f"{name}.yaml")
            old = open(path).read() if os.path.exists(path) else ""
            dest, wrote = write_if_changed(path, old, out["ddl"], args.base, warnings)
        else:
            raise SystemExit(f"{src}: unsupported artifact type {kind}")
        rows.append((src, kind, dest, "updated" if wrote else "no change"))
        print(f"{src} -> {dest}: {'updated' if wrote else 'no change'}")

    lines = ["## Studio YAML sync", "| artifact | type | DCM file | result |", "|---|---|---|---|"]
    lines += [f"| `{s}` | {k} | `{d}` | {r} |" for s, k, d, r in rows]
    lines += [f"\n> Warning: {w}" for w in warnings]
    report = "\n".join(lines) + "\n"
    for w in warnings:
        print(f"WARNING: {w}")
    if args.report:
        with open(args.report, "w") as f:
            f.write(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
