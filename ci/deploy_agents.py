"""Deploy agent specs from dcm/post_deploy_agents/*.yaml, keeping agents stateful.

Existing agent  -> ALTER AGENT ... MODIFY LIVE VERSION SET SPECIFICATION (full replace),
                   then COMMIT (new immutable VERSION$N, comment = --comment) and
                   ADD LIVE VERSION FROM LAST. Skipped if the spec equals the LAST version.
                   Unversioned callers get DEFAULT. A pinned DEFAULT (e.g. from publishing
                   in Snowsight) is reset to 'LAST' outside branch targets (studio target, PR
                   clones), so they serve the repo spec; in a branch target (ci/environments.yml
                   branches, e.g. PROD) it fails the deploy instead of silently serving the old spec.
                   Roll back with: ALTER AGENT <fqn> SET DEFAULT_VERSION = 'VERSION$N'
Missing agent, or --force-recreate -> CREATE OR REPLACE AGENT.

    python ci/deploy_agents.py --env-suffix=_PR_12 --comment pr-12-abc1234
    python ci/deploy_agents.py --env-suffix= --comment main-abc1234 [--force-recreate]
"""
import argparse
import glob
import json
import os
import sys

import snowflake.connector
import yaml

import scope

AGENTS_DIR = os.path.join(scope.ROOT, "dcm", "post_deploy_agents")
PLACEHOLDER = "<% env_suffix %>"


def describe(cur, fqn):
    cur.execute(f"DESCRIBE AGENT {fqn}")
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


def prune(obj):
    """Drop empty dicts/lists (Snowsight adds "orchestration": {} and "skills": [])."""
    if isinstance(obj, dict):
        out = {k: prune(v) for k, v in obj.items()}
        return {k: v for k, v in out.items() if v not in ({}, [], None)}
    if isinstance(obj, list):
        return [prune(v) for v in obj]
    return obj


def versions(cur, fqn):
    """(LIVE row or None, named versions oldest first) from SHOW VERSIONS IN AGENT."""
    cur.execute(f"SHOW VERSIONS IN AGENT {fqn}")
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    live = next((r for r in rows if not r["name"]), None)
    named = sorted((r for r in rows if r["name"]), key=lambda r: r["created_on"])
    return live, named


def unchanged(cur, fqn, spec):
    """True if the spec equals the LAST committed version and LIVE has no other edits."""
    live, named = versions(cur, fqn)
    if not named:
        return False
    want = prune(yaml.safe_load(spec) or {})
    return (prune(json.loads(named[-1]["agent_spec"])) == want
            and (live is None or prune(json.loads(live["agent_spec"])) == want))


def check_default(cur, fqn, reset_pin):
    aliases = json.loads(describe(cur, fqn)["aliases"] or "{}")
    if aliases.get("DEFAULT") == aliases.get("LAST"):
        return ""
    if reset_pin:
        cur.execute(f"ALTER AGENT {fqn} SET DEFAULT_VERSION = 'LAST'")
        return f"; DEFAULT was pinned to {aliases.get('DEFAULT')}, reset to LAST"
    raise SystemExit(
        f"{fqn}: LAST is {aliases.get('LAST')} but DEFAULT is pinned to {aliases.get('DEFAULT')}, "
        f"so callers still get the old spec. Promote with: "
        f"ALTER AGENT {fqn} SET DEFAULT_VERSION = 'LAST'")


def alter_and_commit(cur, fqn, spec, comment):
    modify = f"ALTER AGENT {fqn} MODIFY LIVE VERSION SET SPECIFICATION = $${spec}$$"
    try:
        cur.execute(modify)
    except snowflake.connector.errors.ProgrammingError:
        # No LIVE version (e.g. committed in Agent Studio without opening a new one)
        cur.execute(f"ALTER AGENT {fqn} ADD LIVE VERSION FROM LAST")
        cur.execute(modify)
    cur.execute(f"ALTER AGENT {fqn} COMMIT COMMENT = %s", (comment,))
    cur.execute(f"ALTER AGENT {fqn} ADD LIVE VERSION FROM LAST")
    return json.loads(describe(cur, fqn)["aliases"] or "{}").get("LAST")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--env-suffix", required=True, help="target suffix, e.g. _PR_12, or empty for PROD")
    p.add_argument("--force-recreate", action="store_true")
    p.add_argument("--comment", default="ci/deploy_agents.py", help="commit comment, e.g. git sha")
    args = p.parse_args()
    reset_pin = args.env_suffix not in {scope.env_suffix(t) for t in scope.branch_targets()}
    schema = f"{scope.database()}.{scope.schema_base()}{args.env_suffix}"

    files = sorted(glob.glob(os.path.join(AGENTS_DIR, "*.yaml")))
    if not files:
        print(f"No agent specs in {AGENTS_DIR}")
        return 0

    conn = snowflake.connector.connect(
        connection_name=os.getenv("SNOWFLAKE_CONNECTION", "default"),
        role=os.getenv("SNOWFLAKE_ROLE", "DCM_DEPLOYER"),
    )
    cur = conn.cursor()
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0].upper()
        fqn = f"{schema}.{name}"
        with open(path) as f:
            spec = f.read().replace(PLACEHOLDER, args.env_suffix)
        if "$$" in spec:
            raise SystemExit(f"{path}: spec must not contain $$")

        cur.execute(f"SHOW AGENTS LIKE %s IN SCHEMA {schema}", (name,))
        exists = cur.fetchone() is not None
        if exists and not args.force_recreate:
            if unchanged(cur, fqn, spec):
                action = "unchanged, no new version"
            else:
                action = f"altered, committed {alter_and_commit(cur, fqn, spec, args.comment)}"
            action += check_default(cur, fqn, reset_pin)
        else:
            cur.execute(f"CREATE OR REPLACE AGENT {fqn} "
                        f"COMMENT = 'Managed by ci/deploy_agents.py from dcm/post_deploy_agents/{os.path.basename(path)}' "
                        f"FROM SPECIFICATION $${spec}$$")
            action = "recreated (forced)" if exists else "created"
        print(f"{fqn}: {action}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
