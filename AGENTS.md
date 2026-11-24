# AGENTS.md

Rules for AI assistants (Cortex Code, Cursor, Claude Code) working in this repo. Read `README.md` for the
full flow; the project skill in `.claude/skills/dcm-agent-semantic-views/` has the step-by-step playbooks.

## The three rules

1. **Edit only `cortex_project/`.** Semantic views live in `cortex_project/semantic_views/*.sv.yaml`, agents in
   `cortex_project/agents/*.agent.yaml`. That YAML is what Semantic View Studio and Agent Studio save.
2. **List every artifact in `cortex_project/cortex-project.yaml`**, with `type` and a DEV target object
   (`DCM_DEMO.SALES_AI_DEV.<NAME>`). An unlisted YAML file fails the sync.
3. **Never hand-edit generated files:** `dcm/sources/definitions/sales/semantic.sql` and
   `dcm/post_deploy_agents/*.yaml`. CI regenerates them from `cortex_project/` on every PR and overwrites edits.

## What you can edit by hand

| File | What it holds |
|---|---|
| `dcm/sources/definitions/sales/infra.sql` | Schema, tables, stage (DCM `DEFINE`, `{{env_suffix}}` templating) |
| `dcm/post_deploy.sql` | Seed data and `EVAL_QUESTIONS` rows (`<% env_suffix %>` templating, run by `snow sql -D`) |
| `dcm/manifest.yml` | DEV/PROD targets and the team scope (`database`, `schema_base`) |
| `evals/sales_agent_eval.yaml` | Eval metrics config |
| `ci/`, `.github/` | CI scripts and workflows |

## Conventions

- **Two templating styles, never mixed:** DCM definitions use Jinja `{{env_suffix}}`; `post_deploy.sql` and
  agent YAML use `<% env_suffix %>`. In `cortex_project/` write DEV names (`SALES_AI_DEV`); the sync templates them.
- **Scope:** CI only touches `<database>.<schema_base><env_suffix>` from `dcm/manifest.yml`. Read it through
  `ci/scope.py`, don't hard-code schema names in new scripts.
- **Agents are versioned, never recreated:** `ci/deploy_agents.py` updates the live version and commits a new one.
- **Snowflake CLI:** use `snow` 3.17+ (`snow dcm` needs it).
- **Never commit** keys (`*.p8`, `*.pem`), tokens or `.env` files.

## Checking your work

A PR runs: sync, `snow dcm raw-analyze` and `plan` (DEV + PROD), DEV deploy, seed, agent deploy, the
verified-query check (fails on error or zero rows) and agent evals (fail below 0.75). The same steps can be run
locally; see "Run it manually" in `README.md`.
