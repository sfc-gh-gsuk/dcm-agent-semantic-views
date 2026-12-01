-- Removes everything this demo creates (run as ACCOUNTADMIN). Irreversible.
-- Dropping DCM_DEMO removes both DCM projects, the DEV and PROD schemas (SALES_SV, SALES_AGENT and
-- all its versions, tables, EVAL_STAGE, eval datasets) and the sync proc in DCM_DEMO.PROJECTS.
-- Not removed: network rules or policies attached to CI_DCM_USER outside this repo (dropping the
-- user detaches them), the GitHub API integration used by the workspace, and GitHub secrets.
USE ROLE ACCOUNTADMIN;

DROP DATABASE IF EXISTS DCM_DEMO;
DROP USER IF EXISTS CI_DCM_USER;
DROP ROLE IF EXISTS DCM_DEPLOYER;
