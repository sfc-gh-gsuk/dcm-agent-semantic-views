# Handoff: Studio YAML -> DCM definitions sync (build not started)

Status: plan approved in design; nothing below is built yet. Start a session in this folder, read this file, then switch to agent mode and build in order.

## Goal

People edit semantic views (and later agents) in Snowsight Semantic View Studio / Agent Studio inside a git-backed workspace. Studio saves YAML into `cortex_project/`. On every PR, CI must turn changed YAML into the DCM `DEFINE` SQL, commit it back to the PR, then run the existing DCM deploy + eval gate. DCM can't deploy SV YAML assets or `DEFINE AGENT` yet on this account, so the YAML must be converted.

## Environment facts (verified)

| Item | Value |
|---|---|
| Snowflake account | `SFSENORTHAMERICA-GSUK_AWS1` (connection `default`, OAuth) |
| GitHub repo | `https://github.com/sfc-gh-gsuk/dcm-agent-semantic-views` (private, not a fork of `sfc-gh-mmarzillo/dcm-agent-semantic-views`) |
| Local clone | `/Users/gregsuk/Desktop/workspace/CoCo/Demos/dcm-agent-semantic-views-main` |
| Snowflake CLI | Use `/Users/gregsuk/.local/bin/snow` (3.32.1, installed via `uv tool`). Plain `snow` on PATH is 3.15.0 from `/Applications/SnowflakeCLI.app` and is too old for DCM |
| DCM projects | `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_DEV`, `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_PROD` (owner `DCM_DEPLOYER`) |
| Deployed objects (DEV only) | `DCM_DEMO.SALES_AI_DEV.{SALES, EVAL_QUESTIONS, EVAL_STAGE, SALES_SV, SALES_AGENT}`; alias `initial-dev`. PROD schema `DCM_DEMO.SALES_AI` not deployed yet |
| Roles / warehouse | `DCM_DEPLOYER` (granted to GSUK, SYSADMIN, CI_DCM_USER); warehouse `COMPUTE_WH` |
| CI user | `CI_DCM_USER` (TYPE=SERVICE, key-pair). Private key: `/Users/gregsuk/.snowflake/keys/ci_dcm_user.p8`. Never print it |
| GitHub secrets set | `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY` |
| GitHub env | `production` exists but has NO required reviewers yet; no branch protection on `main` yet |
| Git API integration | `SFE_GITHUB_API_INTEGRATION` (Snowflake GitHub App OAuth, prefix `https://github.com/sfc-gh-gsuk`), usage granted to `DCM_DEPLOYER`. Git-backed workspace created by user |
| `DEFINE AGENT` | NOT enabled on this account (`raw-analyze` -> `unexpected 'AGENT'`). Agent is created by `CREATE OR REPLACE AGENT` in `dcm/post_deploy.sql` |

## Branch `feat/test1` (the reference for file formats)

- `.gitignore`: `cortex_project/` un-ignored.
- `cortex_project/cortex-project.yaml` (Studio manifest):
  ```yaml
  version: 1
  artifacts:
    - path: SALES_SV.sv.yaml
      type: semantic_view
      targets:
        default:
          object: DCM_DEMO.SALES_AI_DEV.SALES_SV
  ```
- `cortex_project/SALES_SV.sv.yaml`: native semantic model YAML (SYSTEM$READ_YAML_FROM_SEMANTIC_VIEW format), DEV names, adds metric `AVERAGE_REVENUE` (`avg(REVENUE_FACT)`).
- Definitions moved to `dcm/sources/definitions/sales/{infra,semantic,agent}.sql`.
- No agent artifact example yet: agent path below is provisional until a real Studio agent file is committed.

## Key findings

- **DEV has drifted already.** `GET_DDL` on `DCM_DEMO.SALES_AI_DEV.SALES_SV` contains `AVERAGE_REVENUE` (saved from Studio); `semantic.sql` on `main` does not. A DCM deploy from `main` would remove it.
- **GET_DDL shape** (`SELECT GET_DDL('SEMANTIC VIEW','DCM_DEMO.SALES_AI_DEV.SALES_SV',TRUE)`): starts `create or replace semantic view DCM_DEMO.SALES_AI_DEV.SALES_SV`, lowercase keywords, table written as `DCM_DEMO.SALES_AI_DEV.SALES` (no `sales AS` alias), ends with `with extension (CA='{...}')`. Whether DCM `DEFINE SEMANTIC VIEW` accepts `with extension` is UNVERIFIED (build step 2).
- **Two templating styles:** definition files use Jinja `{{env_suffix}}` (DCM renders); `post_deploy.sql` uses `<% env_suffix %>` (`snow sql -D env_suffix=_DEV`). Mixing them breaks deploys.
- **GITHUB_TOKEN pushes don't trigger workflows**, so the bot commit needs a PAT.
- Workflows: `pr.yml` runs on `pull_request` to `main` (analyze, plan, deploy DEV, post_deploy, `ci/run_evals.py` gate >= 0.75). `deploy-prod.yml` runs on push to `main` (deploys PROD). Direct pushes to `main` skip all checks.

## Decisions (made by Greg)

1. Bot commits use a fine-grained PAT secret `SFE_BOT_TOKEN` (Contents: read/write on this repo only). Greg sets it himself: `gh secret set SFE_BOT_TOKEN -R sfc-gh-gsuk/dcm-agent-semantic-views`.
2. If a PR changes both a Studio YAML and its DCM SQL, the YAML wins; sync overwrites and warns in the PR comment.
3. Deterministic GitHub Actions + stored proc, NOT a CoCo agent, for the sync (merge gate must be reproducible). CoCo is a later add-on for authoring (e.g. turn prod monitoring into VQR suggestions via a PR into `cortex_project/`).
4. Generated file is always a `DEFINE`, never `CREATE OR REPLACE`.

## Build plan (in order)

1. **Proc `DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT(ARTIFACT_TYPE, YAML_TEXT, TARGET_OBJECT) RETURNS VARIANT`** in `ci/sql/sync_studio_artifact.sql`. Python, `EXECUTE AS CALLER`, lives in `PROJECTS` (not DCM-managed, so DEV and PROD projects don't both own it). Add `GRANT CREATE PROCEDURE ON SCHEMA DCM_DEMO.PROJECTS TO ROLE DCM_DEPLOYER;` to `setup.sql`.
   - semantic_view: `SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML('<db.schema>', yaml, TRUE)` (validate, fail with message) -> same with `FALSE` (apply to DEV) -> `GET_DDL(...,TRUE)` -> header `create or replace semantic view` => `DEFINE SEMANTIC VIEW`; whole-token `SALES_AI_DEV` => `SALES_AI{{env_suffix}}` (also inside VQR SQL); keep body verbatim.
   - agent (provisional): `CREATE OR REPLACE AGENT <target> FROM SPECIFICATION $$yaml$$` -> `DESCRIBE AGENT` `agent_spec` -> wrap as `CREATE OR REPLACE AGENT DCM_DEMO.SALES_AI<% env_suffix %>.<NAME> ... FROM SPECIFICATION $$...$$;`.
2. **Verify DEFINE accepts GET_DDL output:** run proc on current DEV view, put result in `semantic.sql`, `raw-analyze` + `plan --target DEV`. If `with extension` fails, strip it in the proc and document what's lost.
3. **`ci/sync_studio.py`:** read `cortex_project/cortex-project.yaml`; keep artifacts whose path changed in `git diff --name-only origin/main...HEAD -- cortex_project/`; call proc; locate destination by searching `dcm/sources/definitions/**/*.sql` for `DEFINE SEMANTIC VIEW` of the templated FQN (case/whitespace-insensitive).
   - one match: replace that statement in place (leave other statements in the file).
   - zero: create `dcm/sources/definitions/<schema minus env suffix, lower>/<name lower>.sql` (user can pre-create a stub to pick the folder).
   - more than one: fail with both paths.
   - Agents: `dcm/post_deploy_agents/<NAME>.sql`.
   - Do NOT add keys to Studio's `cortex-project.yaml`.
4. **`pr.yml`:** `permissions: contents: write`; checkout `ref: ${{ github.head_ref }}`, `fetch-depth: 0`, `token: ${{ secrets.SFE_BOT_TOKEN }}`. First step: sync; if diff, commit as `github-actions[bot]` ("chore: sync cortex_project -> DCM definitions") and push, then exit so the new head gets a fresh run. Keep analyze/plan/deploy/post_deploy; loop `dcm/post_deploy_agents/*.sql`; add a VQR check (run every verified query against DEV, fail on error OR zero rows); then evals.
5. **Agent consolidation + `deploy-prod.yml`:** move agent block out of `post_deploy.sql` into `dcm/post_deploy_agents/SALES_AGENT.sql`; `post_deploy.sql` keeps seed data only. In `deploy-prod.yml`, loop `dcm/post_deploy_agents/*.sql` with `-D env_suffix=`. No sync step in PROD.
6. **End-to-end:** PR from `feat/test1`. Expect bot commit updating `dcm/sources/definitions/sales/semantic.sql` with `AVERAGE_REVENUE`; DEV plan no-op; PROD plan ALTER adding the metric; VQR check passes; eval >= 0.75. Negative test: broken metric expr fails before commit. No-op test: rerun produces no new commit.

## Before/after the build (outstanding setup)

- Greg creates `SFE_BOT_TOKEN` secret.
- Add required reviewers on GitHub env `production`; branch protection on `main` requiring the PR check.
- Known risk to raise later: `post_deploy.sql` uses `CREATE OR REPLACE AGENT`, which recreates the PROD agent on every merge (may affect monitoring history/Studio suggestions; unverified). Consider `ALTER AGENT ... MODIFY LIVE VERSION SET SPECIFICATION` after checking docs.

## Skills to load during build

`dcm`, `sql-author` + `snowpark-python` (Python proc), `ci-cd` (token, workflow permissions). Search docs before any Snowflake syntax.
