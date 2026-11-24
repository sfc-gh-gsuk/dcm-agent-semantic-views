---
name: dcm-agent-semantic-views
description: Project skill for the DCM agent + semantic view GitOps demo. Use when adding or changing a semantic view or Cortex Agent in cortex_project/, editing cortex-project.yaml, adding eval questions, debugging the PR sync bot, deploy_agents.py, pinned default versions, verified query (VQR) checks, or DCM plan/deploy failures in this repo.
---

# dcm-agent-semantic-views

## Purpose

A semantic view and a Cortex Agent are edited in Snowsight Studio (git-backed workspace), saved as YAML in
`cortex_project/`, and deployed DEV (per PR) then PROD (on merge) by GitHub Actions. CI turns the Studio
YAML into DCM files, so nobody hand-writes `DEFINE` SQL or agent specs.

## Architecture

```
cortex_project/*.yaml ──ci/sync_studio.py --all──► generated DCM files ──bot commit──► fresh PR run
  (source)               (proc SYNC_STUDIO_ARTIFACT:   semantic.sql, post_deploy_agents/*.yaml
                          validate, apply to DEV,
                          template SALES_AI_DEV)
PR run:   raw-analyze + plan (DEV, PROD) → deploy DEV → post_deploy.sql → deploy_agents.py → check_vqrs.py → run_evals.py
merge:    plan + deploy PROD → post_deploy.sql → deploy_agents.py (env_suffix '')
```

## Key Files

| File | Role |
|---|---|
| `cortex_project/cortex-project.yaml` | Lists every artifact: `path`, `type` (`semantic_view`/`agent`), DEV target object |
| `cortex_project/semantic_views/*.sv.yaml`, `agents/*.agent.yaml` | Source YAML (DEV names) |
| `ci/sql/sync_studio_artifact.sql` | Python proc: YAML → applied to DEV → returns DCM text |
| `ci/sync_studio.py` | Calls the proc per artifact, writes generated files, fails on unlisted YAML |
| `ci/deploy_agents.py` | One agent per `dcm/post_deploy_agents/<NAME>.yaml`; MODIFY LIVE + COMMIT |
| `ci/scope.py` | Database/schema from `dcm/manifest.yml` for all scripts |
| `dcm/post_deploy.sql` | Seed data + `EVAL_QUESTIONS` |
| `.github/workflows/pr.yml`, `deploy-prod.yml` | The two pipelines |

## Extension Playbooks

### How to add a new semantic view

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

### How to add a new agent

1. Create it in Agent Studio in DEV, or write `cortex_project/agents/<NAME>.agent.yaml` (agent spec YAML).
2. Add to `cortex-project.yaml` with `type: agent` and target `DCM_DEMO.SALES_AI_DEV.<NAME>`.
   The target name becomes the generated file name and the agent name in PROD.
3. Push. The bot writes `dcm/post_deploy_agents/<NAME>.yaml`; `deploy_agents.py` deploys every file there.
4. Evals only cover `SALES_AGENT` (hard-coded in `ci/run_evals.py` and `evals/sales_agent_eval.yaml`).
   For a second agent, add an eval config and a loop, or it ships without an eval gate.

### How to add an eval question

Add a row to the `EVAL_QUESTIONS` insert in `dcm/post_deploy.sql`: `INPUT_QUERY` plus an
`EXPECTED_OUTPUT` JSON with `ground_truth_output`. It is reloaded on every deploy.

## Snowflake Objects

| Object | Notes |
|---|---|
| `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_DEV` / `_PROD` | DCM projects, owner `DCM_DEPLOYER` |
| `DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT` | Sync proc; not DCM-managed. Recreate with `ci/sql/sync_studio_artifact.sql` |
| `DCM_DEMO.SALES_AI_DEV.*`, `DCM_DEMO.SALES_AI.*` | DEV / PROD: `SALES`, `EVAL_QUESTIONS`, `EVAL_STAGE`, `SALES_SV`, `SALES_AGENT` |
| `DCM_DEPLOYER`, `CI_DCM_USER`, `COMPUTE_WH` | Deploy role, CI service user (key pair), warehouse |

## Gotchas

- **Pinned default in PROD fails the deploy.** Setting a default version in Snowsight pins it. CI commits the
  new version, then fails with `DEFAULT is pinned`. Fix: `ALTER AGENT ... SET DEFAULT_VERSION = 'LAST'`
  (quoted). DEV resets the pin automatically.
- **The sync applies to DEV before deploy.** The proc creates/alters the DEV object during the sync step, so
  a broken YAML fails there, before any commit.
- **Re-runs:** the DCM alias and eval run name include `GITHUB_RUN_ATTEMPT`; without it a re-run collides.
- **Bot commits need `SFE_BOT_TOKEN`.** Pushes made with `GITHUB_TOKEN` don't start a new workflow run.
- **Two templating styles:** `{{env_suffix}}` in DCM definitions, `<% env_suffix %>` in `post_deploy.sql` and
  agent YAML. Mixing them breaks the deploy.
- **`DEFINE AGENT` isn't enabled** on this account, which is why agents go through `deploy_agents.py`.
- **Snowsight adds empty fields** (`orchestration: {}`, `skills: []`); `deploy_agents.py` ignores them when
  deciding whether the spec changed.
