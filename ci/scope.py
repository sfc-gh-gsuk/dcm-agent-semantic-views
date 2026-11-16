"""Team scope for the CI scripts, read from dcm/manifest.yml (templating).

    database      templating.defaults.database      e.g. DCM_DEMO
    schema_base   templating.defaults.schema_base   e.g. SALES_AI
    env_suffix    templating.configurations.<TARGET>.env_suffix

CI only reads or changes objects in <database>.<schema_base><env_suffix>.
"""
import os

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MANIFEST = os.path.join(ROOT, "dcm", "manifest.yml")


def _templating():
    with open(MANIFEST) as f:
        return (yaml.safe_load(f) or {}).get("templating") or {}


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
