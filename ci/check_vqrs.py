"""Run every verified query (VQR) of every semantic view in a schema; fail on error or zero rows.

Used by .github/workflows/pr.yml after the PR deploy (--schema = the PR's clone); also runnable
locally against the studio target:
    SNOWFLAKE_CONNECTION=default python ci/check_vqrs.py
VQRs are read back from the deployed views (SYSTEM$READ_YAML_FROM_SEMANTIC_VIEW), so this
tests what DCM actually deployed, not the repo text.
"""
import argparse
import os
import sys

import snowflake.connector
import yaml

import scope


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--schema", help="DB.SCHEMA to check (default: studio_target's schema)")
    args = p.parse_args()
    args.schema = args.schema or scope.schema(scope.studio_target())

    conn = snowflake.connector.connect(
        connection_name=os.getenv("SNOWFLAKE_CONNECTION", "default"),
        role=os.getenv("SNOWFLAKE_ROLE", "DCM_DEPLOYER"),
    )
    cur = conn.cursor()
    cur.execute(f"SHOW SEMANTIC VIEWS IN SCHEMA {args.schema}")
    names = [row[1] for row in cur.fetchall()]
    if not names:
        print(f"No semantic views in {args.schema}")
        return 1

    lines = ["### Verified query check", "| semantic view | VQR | rows | result |", "|---|---|---|---|"]
    failed = False
    for name in names:
        fqn = f"{args.schema}.{name}"
        cur.execute("SELECT SYSTEM$READ_YAML_FROM_SEMANTIC_VIEW(%s)", (fqn,))
        vqrs = (yaml.safe_load(cur.fetchone()[0]) or {}).get("verified_queries") or []
        for v in vqrs:
            try:
                cur.execute(v["sql"])
                n = len(cur.fetchall())
                result = "PASS" if n > 0 else "FAIL (zero rows)"
            except snowflake.connector.errors.ProgrammingError as e:
                n, result = 0, f"FAIL ({e.msg.splitlines()[0]})"
            failed |= result != "PASS"
            lines.append(f"| {name} | {v['name']} | {n} | {result} |")

    report = "\n".join(lines)
    print(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
