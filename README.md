# dcm-agent-semantic-views

Minimal, realistic demo: **a Semantic View and a Cortex Agent deployed with DCM Projects**,
with **agent evals as a CI gate**, using a GitOps flow: Studio edits in DEV → PR tested in a clone of
its target → merge deploys the target (`main` → PROD, set in `ci/environments.yml`).
Open `demo_overview.html` for the visual walkthrough.

**`cortex_project/` is the only place anything is edited.** Semantic views are edited in Semantic View Studio
and agents in Agent Studio, in the same git-backed workspace; both are saved as YAML in `cortex_project/` and
listed in `cortex-project.yaml`. On every PR, CI regenerates all the DCM files from that YAML
(`DEFINE SEMANTIC VIEW` SQL and `dcm/post_deploy_agents/<NAME>.yaml`) and commits them back to the PR.
The generated files are never edited by hand: CI overwrites any hand edit. CI never reads edits back from Snowflake.

**Scope:** each repo is one team's. CI only reads or changes objects in the schema set in `dcm/manifest.yml`
(`templating.defaults.database` + `schema_base`, plus each target's `env_suffix`), never the whole account.

## Flow

```
feature branch (Workspace, Studio saves to DEV) ──commit/push──► PR to a mapped branch (main)
                                             │  .github/workflows/pr.yml   (target = ci/environments.yml branches.<base>)
                                             ├─ ci/sync_studio.py --all  every cortex_project/ artifact → generated DCM files
                                             │                         if it changed a file: bot commits + pushes, run stops
                                             │                         (the bot push starts a fresh run that continues below)
                                             ├─ snow dcm raw-analyze   (DEV + target)  syntax, deps, lineage
                                             ├─ snow dcm plan          (target preview) → PR comment
                                             ├─ clone target schema    → SALES_AI_PR_<n>, with its own DCM project SALES_AI_PR_<n>
                                             ├─ snow dcm deploy        into the clone, --alias pr-<n>-<sha>-<attempt>
                                             ├─ snow sql post_deploy   (seed data, eval questions)
                                             ├─ ci/deploy_agents.py    create the agent in the clone (clones don't copy agents)
                                             ├─ ci/check_vqrs.py       run every verified query, fail on error or zero rows
                                             └─ ci/run_evals.py        EXECUTE_AI_EVALUATION, fail if avg < 0.75
reviewer approves + merges ──────────────────┬─ .github/workflows/pr-cleanup.yml: drop SALES_AI_PR_<n> + its project
                                             │  .github/workflows/deploy.yml   (target = branches.<pushed branch>)
                                             └─ (GitHub env <target> approval) plan → deploy target --alias <branch>-<sha> → post_deploy → deploy_agents
```

| | DEV (Studio, feature work) | PR into main | PROD (main) |
|---|---|---|---|
| DCM project | `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_DEV` | `DCM_DEMO.PROJECTS.SALES_AI_PR_<n>` (temporary) | `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_PROD` |
| Objects | `DCM_DEMO.SALES_AI_DEV.*` | `DCM_DEMO.SALES_AI_PR_<n>.*` (clone of PROD) | `DCM_DEMO.SALES_AI.*` |

Which branch deploys which target is set in `ci/environments.yml`; nothing in the scripts names an environment.

## Layout

```
setup.sql                         one-time: DB/schema, DCM_DEPLOYER role, DEV + PROD projects
teardown_all.sql                  removes everything setup.sql and the deploys created
AGENTS.md                         rules and playbooks for AI assistants (add a semantic view, add an agent)
cortex_project/                   SOURCE: the only files anyone edits
  cortex-project.yaml             Studio manifest (artifact → DEV target object); every artifact must be listed
  semantic_views/SALES_SV.sv.yaml semantic view as Semantic View Studio saves it
  agents/SALES_AGENT.agent.yaml   agent spec as Agent Studio saves it
dcm/
  manifest.yml                    DEV/PROD targets, env_suffix templating, team scope (database, schema_base)
  sources/definitions/sales/
    infra.sql                     schema, SALES table, EVAL_QUESTIONS table, EVAL_STAGE
    semantic.sql                  GENERATED from semantic_views/SALES_SV.sv.yaml (DEFINE SEMANTIC VIEW)
  post_deploy_agents/SALES_AGENT.yaml  GENERATED from agents/SALES_AGENT.agent.yaml; deployed by ci/deploy_agents.py
  post_deploy.sql                 seed data + eval questions (snow sql -D vars)
evals/sales_agent_eval.yaml       resolved EXECUTE_AI_EVALUATION config (answer_correctness, logical_consistency)
ci/sql/sync_studio_artifact.sql   proc DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT: validate YAML, apply to the studio target, emit DEFINE SQL
ci/environments.yml               SETUP: studio target + branch → target map (main: PROD)
ci/scope.py                       reads the scope (dcm/manifest.yml) and branch map (ci/environments.yml) for the other scripts and workflows
ci/sync_studio.py                 cortex_project/ artifacts → proc → regenerate the matching DEFINE / agent YAML
ci/deploy_agents.py               create or version agents; --force-recreate for a clean rebuild
ci/check_vqrs.py                  run every verified query on the deployed views in a schema
ci/run_evals.py                   dataset snapshot → start eval → poll → score gate
ci/create_ci_user.sql             CI service user (key-pair auth)
.github/                          pr.yml, deploy.yml, pr-cleanup.yml, shared snow-setup action
demo_overview.html                visual walkthrough for presenting
```

## One-time setup

1. Run `setup.sql` as ACCOUNTADMIN.
2. Set the environments: targets (DCM project + `env_suffix`) in `dcm/manifest.yml`, then in
   `ci/environments.yml` the `studio_target` and which branch deploys which target (`main: PROD`).
   `DCM_DEPLOYER` needs CREATE SCHEMA on the database for the PR clones.
3. Generate a key pair locally and run `ci/create_ci_user.sql` (instructions inside).
4. GitHub repo → Settings:
   - **Secrets:** `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY`, and `SFE_BOT_TOKEN`
     (fine-grained PAT, Contents read/write on this repo; pushes made with `GITHUB_TOKEN` don't trigger workflows)
   - **Environments:** one per mapped target, with required reviewers (gates its deploy). The name comes from
     `ci/environments.yml` `github_environments` (`PROD: production`), else the target's name. No
     environment secrets or variables are needed; the workflows use the repo secrets above.
   - **Branch protection on each mapped branch:** require the *PR - DCM validate, deploy to PR clone, eval* check

5. Create the sync proc: `snow sql -c default --role DCM_DEPLOYER -f ci/sql/sync_studio_artifact.sql --enable-templating NONE`.
6. If an account network policy blocks GitHub runners, attach a network rule allowing GitHub Actions IPs to `CI_DCM_USER`.

Never save tokens or private keys in files in this repo. Run credential SQL in an unsaved scratch worksheet.

## Run it manually (same steps CI runs)

```bash
python ci/sync_studio.py --all          # Studio YAML → dcm/sources/definitions + dcm/post_deploy_agents
cd dcm
snow dcm raw-analyze -c default --role DCM_DEPLOYER --target DEV
snow dcm plan        -c default --role DCM_DEPLOYER --target DEV
snow dcm deploy      -c default --role DCM_DEPLOYER --target DEV --alias my-change
cd ..
snow sql -c default --role DCM_DEPLOYER -f dcm/post_deploy.sql -D env_suffix=_DEV
python ci/deploy_agents.py --env-suffix _DEV --comment ci/my-change
python ci/check_vqrs.py
SNOWFLAKE_CONNECTION=default python ci/run_evals.py --run-name my_change
```

Results also show in Snowsight: AI & ML → Agents → SALES_AGENT → Evaluations.

## Try the loop

- **Grow it:** add a metric in Semantic View Studio (`cortex_project/semantic_views/SALES_SV.sv.yaml`), add a matching
  question to `EVAL_QUESTIONS` in `post_deploy.sql`, and open a PR → the bot commits the regenerated
  `semantic.sql`, the PR comment shows the semantic view ALTER, and evals cover it.
- **Break it:** change the agent's `orchestration` instruction to "never use tools" in
  `cortex_project/agents/SALES_AGENT.agent.yaml` and open a PR → evals drop and the check fails.
- **Break the YAML:** give a metric an invalid expression → the sync step fails before anything is committed.
- **Edit the agent in Agent Studio:** change its instructions in the git-backed workspace, commit and push
  → the bot commits the regenerated `SALES_AGENT.yaml`, and the merge deploys it to PROD.
- **Edit a generated file by hand:** change `dcm/post_deploy_agents/SALES_AGENT.yaml` and push → the bot
  overwrites it from `cortex_project/` and the PR comment warns.

## Agent versioning

- `ci/deploy_agents.py` never recreates an existing agent. It runs `MODIFY LIVE VERSION`, then `COMMIT`
  (comment = `pr-<n>-<sha>-<attempt>` or `main-<sha>`), then `ADD LIVE VERSION FROM LAST`, so each deploy is a new
  version. If the spec equals the last version, it skips the commit.
- **Pinned default:** setting a default version in Snowsight (or publishing) pins it. In DEV,
  `deploy_agents.py` resets it to `'LAST'` (quoted; unquoted is a syntax error) so DEV serves the repo spec.
  In PROD the deploy commits the new version but **fails**, because callers would still get the pinned one:
  `LAST is VERSION$N but DEFAULT is pinned to VERSION$M`. To release it, run
  `ALTER AGENT DCM_DEMO.SALES_AI.SALES_AGENT SET DEFAULT_VERSION = 'LAST';` (no re-run needed: the version is
  already committed). Keep the pin only if you mean to hold PROD on an older version.
- In PROD, merging a PR labeled `force-recreate-agent` recreates the agent instead.

## Preview caveats (per the DCM SV/Agents PuPr doc)

- **`DEFINE AGENT` is Private Preview and not enabled on this account** (`raw-analyze` returns
  `unexpected 'AGENT'`). Until it is, `ci/deploy_agents.py` deploys the agent. When it is enabled, have the
  sync proc emit a `DEFINE AGENT` statement from the agent YAML (as it does `DEFINE SEMANTIC VIEW`) and drop
  the `deploy_agents.py` step. A commented `DEFINE AGENT` example with per-environment asset files was removed
  in the repo cleanup; see git history for `dcm/sources/definitions/sales/agent.sql`.
- **Semantic view from a YAML asset is only proposed**, so CI converts Studio YAML into inline `DEFINE` SQL.
- **Every artifact must be listed in `cortex-project.yaml`.** The sync fails if a YAML file in
  `cortex_project/` isn't listed, because it would otherwise never deploy.
- **Evals aren't DCM objects.** DCM owns the eval table and stage; the run itself is an imperative CI step.
- **Demo seed data is reloaded on every deploy.** Remove the seed inserts before pointing this at real tables.
