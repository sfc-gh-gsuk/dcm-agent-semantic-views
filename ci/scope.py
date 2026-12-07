"""Team scope for the CI scripts, read from dcm/manifest.yml (templating, targets) and
ci/environments.yml (which branch deploys which target).

    database      templating.defaults.database      e.g. DCM_DEMO
    schema_base   templating.defaults.schema_base   e.g. SALES_AI
    env_suffix    templating.configurations.<TARGET>.env_suffix
    branches      ci/environments.yml branches.<branch> -> TARGET

CI only reads or changes objects in <database>.<schema_base><env_suffix>; a PR uses
<database>.<schema_base>_PR_<number>, a clone of its base branch's target.

The workflows read values from the CLI (key=value lines for $GITHUB_OUTPUT):
    python ci/scope.py branch main          # push to main: what to deploy
    python ci/scope.py pr main 12           # PR #12 into main: clone source + PR scope
    python ci/scope.py studio               # where Studio saves (sync target)
"""
import os
import sys

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MANIFEST = os.path.join(ROOT, "dcm", "manifest.yml")
ENVIRONMENTS = os.path.join(ROOT, "ci", "environments.yml")
PR_INFIX = "_PR_"


def _load(path):
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _templating():
    return _load(MANIFEST).get("templating") or {}


def database():
    return _templating()["defaults"]["database"]


def schema_base():
    return _templating()["defaults"]["schema_base"]


def env_suffix(target):
    t = _templating()
    conf = (t.get("configurations") or {}).get(target) or {}
    return conf.get("env_suffix", t["defaults"].get("env_suffix", ""))


def schema(target):
    """Fully qualified schema for a target, e.g. DCM_DEMO.SALES_AI_DEV."""
    return f"{database()}.{schema_base()}{env_suffix(target)}"


def _check_target(target, where):
    targets = _load(MANIFEST).get("targets") or {}
    if target not in targets:
        raise SystemExit(f"{where} names target {target!r}, which is not in dcm/manifest.yml targets "
                         f"({', '.join(targets)}). Add it there or fix ci/environments.yml.")
    return targets[target]


def studio_target():
    target = _load(ENVIRONMENTS).get("studio_target")
    if not target:
        raise SystemExit("ci/environments.yml: set studio_target (the target Studio saves to).")
    _check_target(target, "ci/environments.yml studio_target")
    return target


def target_for_branch(branch):
    """Target a branch deploys to, or None if the branch isn't mapped in ci/environments.yml."""
    target = (_load(ENVIRONMENTS).get("branches") or {}).get(branch)
    if target:
        _check_target(target, f"ci/environments.yml branches.{branch}")
    return target


def branch_targets():
    """Every target a branch deploys to (protected: CI never resets their agent pins)."""
    return set((_load(ENVIRONMENTS).get("branches") or {}).values())


def github_environment(target):
    """GitHub environment a target's deploy job runs in (default: the target's own name)."""
    return (_load(ENVIRONMENTS).get("github_environments") or {}).get(target, target)


def pr_suffix(number):
    return f"{PR_INFIX}{int(number)}"


def pr_project(number):
    """Per-PR DCM project, next to the target projects. A PR must not deploy through a target's
    own project: that project would then plan DROPs for every object in the real target."""
    project = _check_target(studio_target(), "studio_target")["project_name"]
    container = project.rsplit(".", 1)[0]
    return f"{container}.{schema_base()}{pr_suffix(number)}"


def is_pr_schema(fq_schema):
    """Guard for cleanup: only <database>.<schema_base>_PR_<n> may be dropped."""
    prefix = f"{database()}.{schema_base()}{PR_INFIX}".upper()
    return fq_schema.upper().startswith(prefix) and fq_schema[len(prefix):].isdigit()


def _cli(argv):
    cmd = argv[0] if argv else ""
    if cmd == "studio":
        t = studio_target()
        out = {"target": t, "env_suffix": env_suffix(t), "schema": schema(t)}
    elif cmd == "branch" and len(argv) == 2:
        t = target_for_branch(argv[1])
        out = {"deploy": "false"} if not t else {
            "deploy": "true", "target": t, "env_suffix": env_suffix(t), "schema": schema(t),
            "github_environment": github_environment(t)}
    elif cmd == "pr" and len(argv) == 3:
        t = target_for_branch(argv[1])
        suffix = pr_suffix(argv[2])
        out = {"deploy": "false"} if not t else {
            "deploy": "true", "target": t, "target_schema": schema(t),
            "env_suffix": suffix, "schema": f"{database()}.{schema_base()}{suffix}",
            "project": pr_project(argv[2])}
    else:
        raise SystemExit("usage: scope.py studio | branch <branch> | pr <base-branch> <pr-number>")
    if out.get("deploy") == "false":
        print(f"Branch {argv[1]!r} is not mapped in ci/environments.yml branches; nothing to deploy.",
              file=sys.stderr)
    for k, v in out.items():
        print(f"{k}={v}")


if __name__ == "__main__":
    _cli(sys.argv[1:])
