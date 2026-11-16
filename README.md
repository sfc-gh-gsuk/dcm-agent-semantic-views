# dcm-agent-semantic-views

Minimal, realistic demo: **a Semantic View and a Cortex Agent deployed with DCM Projects**,
with **agent evals as a CI gate**, using a PR → DEV → merge → PROD GitOps flow.
Open `demo_overview.html` for the visual walkthrough.

The semantic view is edited in **Snowsight Semantic View Studio** (git-backed workspace). Studio saves
YAML to `cortex_project/`; CI converts it to the DCM `DEFINE SEMANTIC VIEW` SQL and commits it back to the PR.
The agent is edited directly on the DEV agent in Snowsight (Agent Studio); CI captures the edit into
`dcm/post_deploy_agents/` and commits it back to the PR, so the merge promotes it to PROD.

**Scope:** each repo is one team's. CI only reads or changes objects in the schema set in `dcm/manifest.yml`
(`templating.defaults.database` + `schema_base`, plus each target's `env_suffix`), never the whole account.

## Flow

```
feature branch (Workspace) ──commit/push──► PR to main
                                             │  .github/workflows/pr.yml
                                             ├─ ci/sync_studio.py      Studio YAML → DEFINE SQL
                                             ├─ ci/capture_dev_agents.py  DEV agent UI edits → post_deploy_agents/*.yaml
                                             │                         if either changed a file: bot commits + pushes, run stops
                                             │                         (the bot push starts a fresh run that continues below)
                                             ├─ snow dcm raw-analyze   (DEV + PROD)  syntax, deps, lineage
                                             ├─ snow dcm plan          (DEV + PROD preview) → PR comment
                                             ├─ snow dcm deploy DEV    --alias pr-<n>-<sha>
                                             ├─ snow sql post_deploy   (seed data, eval questions)
                                             ├─ ci/deploy_agents.py    create agent, or update live version + commit new version
                                             ├─ ci/check_vqrs.py       run every verified query, fail on error or zero rows
                                             └─ ci/run_evals.py        EXECUTE_AI_EVALUATION, fail if avg < 0.75
reviewer approves + merges ──────────────────┐
                                             │  .github/workflows/deploy-prod.yml
                                             └─ (production env approval) plan → deploy PROD --alias main-<sha> → post_deploy → deploy_agents
```

| | DEV (PRs) | PROD (main) |
|---|---|---|
| DCM project | `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_DEV` | `DCM_DEMO.PROJECTS.AGENT_SV_DEMO_PROD` |
| Objects | `DCM_DEMO.SALES_AI_DEV.*` | `DCM_DEMO.SALES_AI.*` |

## Layout

```
setup.sql                         one-time: DB/schema, DCM_DEPLOYER role, DEV + PROD projects
cortex_project/
  cortex-project.yaml             Studio manifest (artifact → target object)
  SALES_SV.sv.yaml                semantic view as Studio saves it (source of truth; edit here or in Studio)
dcm/
  manifest.yml                    DEV/PROD targets, env_suffix templating, team scope (database, schema_base), agent assets
  sources/definitions/sales/
    infra.sql                     schema, SALES table, EVAL_QUESTIONS table, EVAL_STAGE
    semantic.sql                  DEFINE SEMANTIC VIEW SALES_SV, GENERATED from Studio YAML (don't hand-edit)
    agent.sql                     DEFINE AGENT ... FROM SPECIFICATION 'asset://...' (commented, see below)
  agents/sales_agent_{dev,prod}.yaml   agent spec for future DEFINE AGENT (unused today)
  post_deploy_agents/SALES_AGENT.yaml  agent spec deployed by ci/deploy_agents.py (<% env_suffix %>)
  post_deploy.sql                 seed data + eval questions (snow sql -D vars)
evals/sales_agent_eval.yaml       resolved EXECUTE_AI_EVALUATION config (answer_correctness, logical_consistency)
ci/sql/sync_studio_artifact.sql   proc DCM_DEMO.PROJECTS.SYNC_STUDIO_ARTIFACT: validate YAML, apply to DEV, emit DEFINE SQL
ci/scope.py                       reads the team scope from dcm/manifest.yml for the other scripts
ci/sync_studio.py                 changed Studio YAML → proc → replace matching DEFINE in place
ci/capture_dev_agents.py          UI edits to DEV agents → dcm/post_deploy_agents/<NAME>.yaml
ci/deploy_agents.py               create or version agents; --force-recreate for a clean rebuild
ci/check_vqrs.py                  run every verified query on deployed DEV views
ci/run_evals.py                   dataset snapshot → start eval → poll → score gate
ci/create_ci_user.sql             CI service user (key-pair auth)
.github/                          pr.yml, deploy-prod.yml, shared snow-setup action
demo_overview.html                visual walkthrough for presenting
```

## One-time setup

1. Run `setup.sql` as ACCOUNTADMIN.
2. Generate a key pair locally and run `ci/create_ci_user.sql` (instructions inside).
3. GitHub repo → Settings:
   - **Secrets:** `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY`, and `SFE_BOT_TOKEN`
     (fine-grained PAT, Contents read/write on this repo; pushes made with `GITHUB_TOKEN` don't trigger workflows)
   - **Environments:** create `production` with required reviewers (gates the PROD deploy)
   - **Branch protection on `main`:** require the *PR - DCM validate, deploy DEV, eval* check

4. Create the sync proc: `snow sql -c default --role DCM_DEPLOYER -f ci/sql/sync_studio_artifact.sql`.
5. If an account network policy blocks GitHub runners, attach a network rule allowing GitHub Actions IPs to `CI_DCM_USER`.

Never save tokens or private keys in files in this repo. Run credential SQL in an unsaved scratch worksheet.

## Run it manually (same steps CI runs)

```bash
python ci/sync_studio.py --all          # Studio YAML → dcm/sources/definitions
python ci/capture_dev_agents.py         # DEV agent UI edits → dcm/post_deploy_agents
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

- **Grow it:** add a metric in Semantic View Studio (or `cortex_project/SALES_SV.sv.yaml`), add a matching
  question to `EVAL_QUESTIONS` in `post_deploy.sql`, and open a PR → the bot commits the regenerated
  `semantic.sql`, the PR comment shows the semantic view ALTER, and evals cover it.
- **Break it:** change the agent's `orchestration` instruction to "never use tools" in
  `dcm/post_deploy_agents/SALES_AGENT.yaml` and open a PR → evals drop and the check fails.
- **Break the YAML:** give a metric an invalid expression → the sync step fails before anything is committed.
- **Edit the agent in the UI:** change the DEV agent's instructions in Agent Studio (save a draft or publish),
  then open or update any PR → the bot commits the new `SALES_AGENT.yaml`, and the merge deploys it to PROD.

## Agent versioning

- `ci/deploy_agents.py` never recreates an existing agent. It runs `MODIFY LIVE VERSION`, then `COMMIT`
  (comment = `pr-<n>-<sha>` or `main-<sha>`), then `ADD LIVE VERSION FROM LAST`, so each deploy is a new
  version. If the spec equals the last version, it skips the commit.
- **UI edits in DEV:** `ci/capture_dev_agents.py` treats anything newer than the last CI version as a UI edit:
  a draft in `LIVE`, or a published version without a CI comment (`pr-`, `main-`, `ci/`). It writes that spec
  to the repo, with `SALES_AI_DEV` templated as `SALES_AI<% env_suffix %>`. Empty fields the UI adds are ignored.
  Use a `ci/` comment for local deploys, or they'll count as UI edits.
- **Pinned default:** publishing in Snowsight pins the default version. In DEV, `deploy_agents.py` resets it
  to `'LAST'` (quoted; unquoted is a syntax error). In PROD it fails, because nobody should edit PROD in the UI.
- In PROD, merging a PR labeled `force-recreate-agent` recreates the agent instead.

## Preview caveats (per the DCM SV/Agents PuPr doc)

- **`DEFINE AGENT` is Private Preview and not enabled on this account** (`raw-analyze` returns
  `unexpected 'AGENT'`). Until it is, `ci/deploy_agents.py` deploys the agent. When it is enabled,
  uncomment `dcm/sources/definitions/sales/agent.sql` and drop the `deploy_agents.py` step → the agent
  becomes a planned DCM entity like the semantic view.
- **Project assets are not Jinja-rendered**, so the future `DEFINE AGENT` specs in `dcm/agents/` are
  duplicated per environment (and duplicate `post_deploy_agents/SALES_AGENT.yaml` today).
- **Semantic view from a YAML asset is only proposed**, so CI converts Studio YAML into inline `DEFINE` SQL.
  If a PR edits both the YAML and `semantic.sql`, the YAML wins and the PR gets a warning.
- **Evals aren't DCM objects.** DCM owns the eval table and stage; the run itself is an imperative CI step.
- **Demo seed data is reloaded on every deploy.** Remove the seed inserts before pointing this at real tables.
