"""Deploy agent specs from dcm/post_deploy_agents/*.yaml, keeping agents stateful.

Existing agent  -> ALTER AGENT ... MODIFY LIVE VERSION SET SPECIFICATION (full replace),
                   then COMMIT (new immutable VERSION$N, comment = --comment) and
                   ADD LIVE VERSION FROM LAST. Unversioned callers get DEFAULT, which
                   follows the newest commit unless pinned; a pinned DEFAULT fails the
                   deploy instead of silently serving the old spec.
                   Roll back with: ALTER AGENT <fqn> SET DEFAULT_VERSION = 'VERSION$N'
Missing agent, or --force-recreate -> CREATE OR REPLACE AGENT.

    python ci/deploy_agents.py --env-suffix=_DEV --comment pr-12-abc1234
    python ci/deploy_agents.py --env-suffix= --comment main-abc1234 [--force-recreate]
"""
import argparse
import glob
import json
import os
import sys

import snowflake.connector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AGENTS_DIR = os.path.join(ROOT, "dcm", "post_deploy_agents")
DB, SCHEMA_BASE = "DCM_DEMO", "SALES_AI"
PLACEHOLDER = "<% env_suffix %>"


def describe(cur, fqn):
    cur.execute(f"DESCRIBE AGENT {fqn}")
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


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

    aliases = json.loads(describe(cur, fqn)["aliases"] or "{}")
    if aliases.get("DEFAULT") != aliases.get("LAST"):
        raise SystemExit(
            f"{fqn}: committed {aliases.get('LAST')} but DEFAULT is pinned to {aliases.get('DEFAULT')}, "
            f"so callers still get the old spec. Promote with: "
            f"ALTER AGENT {fqn} SET DEFAULT_VERSION = '{aliases.get('LAST')}'")
    return aliases.get("LAST")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--env-suffix", required=True, help="_DEV or empty for PROD")
    p.add_argument("--force-recreate", action="store_true")
    p.add_argument("--comment", default="ci/deploy_agents.py", help="commit comment, e.g. git sha")
    args = p.parse_args()
    schema = f"{SCHEMA_BASE}{args.env_suffix}"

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
        fqn = f"{DB}.{schema}.{name}"
        with open(path) as f:
            spec = f.read().replace(PLACEHOLDER, args.env_suffix)
        if "$$" in spec:
            raise SystemExit(f"{path}: spec must not contain $$")

        cur.execute(f"SHOW AGENTS LIKE %s IN SCHEMA {DB}.{schema}", (name,))
        exists = cur.fetchone() is not None
        if exists and not args.force_recreate:
            version = alter_and_commit(cur, fqn, spec, args.comment)
            action = f"altered, committed {version}"
        else:
            cur.execute(f"CREATE OR REPLACE AGENT {fqn} "
                        f"COMMENT = 'Managed by ci/deploy_agents.py from dcm/post_deploy_agents/{os.path.basename(path)}' "
                        f"FROM SPECIFICATION $${spec}$$")
            action = "recreated (forced)" if exists else "created"
        print(f"{fqn}: {action}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
