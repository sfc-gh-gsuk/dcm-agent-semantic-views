# AGENTS.md

Rules for AI assistants (Cortex Code, Cursor, Claude Code) working in this repo. Read `README.md` for the
full flow; the playbooks below cover the common changes.

## The three rules

1. **Edit only `cortex_project/`.** Semantic views live in `cortex_project/semantic_views/*.sv.yaml`, agents in
   `cortex_project/agents/*.agent.yaml`. That YAML is what Semantic View Studio and Agent Studio save.
2. **List every artifact in `cortex_project/cortex-project.yaml`**, with `type` and a DEV target object
   (`DCM_DEMO.SALES_AI_DEV.<NAME>`). An unlisted YAML file fails the sync. Studio rewrites this file; take its
   spellings as standard (`type: cortex_agent`, any key under `targets:`). The sync ignores the target key and
   uses the target object in the studio target's schema. If Studio writes a new `type` spelling, add it to
   `KINDS` in `ci/sync_studio.py`; don't edit the manifest back.
3. **Never hand-edit generated files:** `dcm/sources/definitions/sales/semantic.sql` and
   `dcm/post_deploy_agents/*.yaml`. CI regenerates them from `cortex_project/` on every PR and overwrites edits.

## What you can edit by hand

| File | What it holds |
|---|---|
| `dcm/sources/definitions/sales/infra.sql` | Schema, tables, stage (DCM `DEFINE`, `{{env_suffix}}` templating) |
| `dcm/post_deploy.sql` | Seed data and `EVAL_QUESTIONS` rows (`<% env_suffix %>` templating, run by `snow sql -D`) |
| `dcm/manifest.yml` | Targets (DCM project, `env_suffix`) and the team scope (`database`, `schema_base`) |
| `ci/environments.yml` | `studio_target` and which branch deploys which target; set at initial setup |
| `evals/sales_agent_eval.yaml` | Eval metrics config |
| `ci/`, `.github/` | CI scripts and workflows |

## Conventions

- **Two templating styles, never mixed:** DCM definitions use Jinja `{{env_suffix}}`; `post_deploy.sql` and
  agent YAML use `<% env_suffix %>`. In `cortex_project/` write DEV names (`SALES_AI_DEV`); the sync templates them.
- **Scope:** CI only touches `<database>.<schema_base><env_suffix>` from `dcm/manifest.yml`, plus PR clones
  `<schema_base>_PR_<n>`. Read targets, suffixes and the branch map through `ci/scope.py`; never hard-code an
  environment or schema name in a script or workflow.
- **Agents are versioned, never recreated:** `ci/deploy_agents.py` updates the live version and commits a new one.
- **Snowflake CLI:** use `snow` 3.17+ (`snow dcm` needs it).
- **Never commit** keys (`*.p8`, `*.pem`), tokens or `.env` files.

## Checking your work

A PR runs: sync, `snow dcm raw-analyze` (DEV + target) and a `plan` preview of the target, then clones the
target schema to `<schema_base>_PR_<n>` and deploys, seeds, deploys agents, runs the verified-query check
(fails on error or zero rows) and agent evals (fail below 0.75) in that clone. The target is
`ci/environments.yml` `branches.<base branch>`. The same steps can be run locally; see "Run it manually" in
`README.md`.

## How the pipeline fits together

```
cortex_project/*.yaml ──ci/sync_studio.py --all──► generated DCM files ──bot commit──► fresh PR run
  (source)               (proc SYNC_STUDIO_ARTIFACT:   semantic.sql, post_deploy_agents/*.yaml
                          validate, apply to DEV,
                          template SALES_AI_DEV)
PR run:   raw-analyze (DEV, target) + plan (target) → clone target → deploy clone → post_deploy.sql
          → deploy_agents.py → check_vqrs.py → run_evals.py   (all in <schema_base>_PR_<n>)
PR close: pr-cleanup.yml drops the clone and its DCM project
push:     deploy.yml: plan + deploy branches.<branch> → post_deploy.sql → deploy_agents.py
```

| CI file | Role |
|---|---|
| `ci/sql/sync_studio_artifact.sql` | Python proc: YAML → applied to the studio target → returns DCM text |
| `ci/sync_studio.py` | Calls the proc per artifact, writes generated files, fails on unlisted YAML |
| `ci/scope.py` | Branch → target, suffixes, PR clone names; CLI used by the workflows |
| `ci/deploy_agents.py` | One agent per `dcm/post_deploy_agents/<NAME>.yaml`; MODIFY LIVE + COMMIT |
| `.github/workflows/pr.yml`, `deploy.yml`, `pr-cleanup.yml` | PR checks, branch deploy, PR clone cleanup |

## How to add a new semantic view

1. Create it in Semantic View Studio against DEV (`DCM_DEMO.SALES_AI_DEV`), or write
   `cortex_project/semantic_views/<NAME>.sv.yaml` by hand in the same format.
2. Add to `cortex-project.yaml`:
   ```yaml
     - path: semantic_views/<NAME>.sv.yaml
       type: semantic_view
       targets:
         default:
           object: DCM_DEMO.SALES_AI_DEV.<NAME>
   ```
3. Give it at least one verified query; the VQR check runs every one and fails on zero rows.
4. Push. The bot creates `dcm/sources/definitions/sales_ai/<name>.sql` (or replaces an existing
   `DEFINE SEMANTIC VIEW` for that name). To pick the folder, commit a stub file with the `DEFINE` header first.
5. To let the agent use it, add a `cortex_analyst_text_to_sql` tool and `tool_resources` entry in the agent YAML.

## How to add a new agent

1. Create it in Agent Studio in DEV, or write `cortex_project/agents/<NAME>.agent.yaml` (agent spec YAML).
2. Add to `cortex-project.yaml` with `type: cortex_agent` and target `dev: object: DCM_DEMO.SALES_AI_DEV.<NAME>`
   (Agent Studio writes this when it saves).
   The target name becomes the generated file name and the agent name in PROD.
3. Push. The bot writes `dcm/post_deploy_agents/<NAME>.yaml`; `deploy_agents.py` deploys every file there.
4. Evals only cover `SALES_AGENT` (hard-coded in `ci/run_evals.py` and `evals/sales_agent_eval.yaml`).
   For a second agent, add an eval config and a loop, or it ships without an eval gate.

## How to add an environment (e.g. UAT)

1. `dcm/manifest.yml`: add a target (`UAT:` with `project_name: DCM_DEMO.PROJECTS.AGENT_SV_DEMO_UAT`,
   `templating_config: UAT`) and `configurations.UAT.env_suffix: '_UAT'`.
2. Create the DCM project once: `snow dcm create -c <conn> --target UAT` (from `dcm/`).
3. `ci/environments.yml`: map the branch, `branches: { uat: UAT }`.
4. GitHub: create environment `UAT` (or map another name in `github_environments`) and protect the `uat` branch with the PR check.
   PRs into `uat` now test in a clone of `SALES_AI_UAT`; pushes to `uat` deploy it.

## How to add an eval question

Add a row to the `EVAL_QUESTIONS` insert in `dcm/post_deploy.sql`: `INPUT_QUERY` plus an
`EXPECTED_OUTPUT` JSON with `ground_truth_output`. It is reloaded on every deploy.

## Snowflake objects

| Object | Notes |
|---|---|
| `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_DEV` / `_PROD` | DCM projects, owner `DCM_DEPLOYER` |
| `DCM_DEMO.PROJECTS.SALES_AI_PR_<n>`, `DCM_DEMO.SALES_AI_PR_<n>` | Per-PR DCM project and clone; created by `pr.yml`, dropped by `pr-cleanup.yml` |
| `DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT` | Sync proc; not DCM-managed. Recreate with `ci/sql/sync_studio_artifact.sql` |
| `DCM_DEMO.SALES_AI_DEV.*`, `DCM_DEMO.SALES_AI.*` | DEV / PROD: `SALES`, `EVAL_QUESTIONS`, `EVAL_STAGE`, `SALES_SV`, `SALES_AGENT` |
| `DCM_DEPLOYER`, `CI_DCM_USER`, `COMPUTE_WH` | Deploy role, CI service user (key pair), warehouse |

## Gotchas

- **Pinned default in PROD fails the deploy.** Setting a default version in Snowsight pins it. CI commits the
  new version, then fails with `DEFAULT is pinned`. Fix: `ALTER AGENT ... SET DEFAULT_VERSION = 'LAST'`
  (quoted). Outside branch targets (DEV, PR clones) `deploy_agents.py` resets the pin automatically.
- **A PR clone needs its own DCM project.** Deploying the clone through the target's project makes that
  project plan DROPs for every object in the real target (tested). Cloning also skips agents, and cloned
  semantic views still point at the source schema until the PR deploy redefines them.
- **The sync applies to the studio target before deploy.** The proc creates/alters the DEV object during the
  sync step, so a broken YAML fails there, before any commit.
- **Re-runs:** the DCM alias and eval run name include `GITHUB_RUN_ATTEMPT`; without it a re-run collides.
- **Bot commits need `SFE_BOT_TOKEN`.** Pushes made with `GITHUB_TOKEN` don't start a new workflow run.
- **`DEFINE AGENT` isn't enabled** on this account, which is why agents go through `deploy_agents.py`.
- **Snowsight adds empty fields** (`orchestration: {}`, `skills: []`); `deploy_agents.py` ignores them when
  deciding whether the spec changed.
