-- Run as ACCOUNTADMIN. Creates the non-human user GitHub Actions authenticates as.
-- 1) Generate a key pair LOCALLY (never commit or paste the private key anywhere but GitHub secrets):
--      openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
--      openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
-- 2) Paste the body of rsa_key.pub (without BEGIN/END lines) below and run this script.
-- 3) Add GitHub repo secrets: SNOWFLAKE_ACCOUNT (SFSENORTHAMERICA-GSUK_AWS1),
--    SNOWFLAKE_USER (CI_DCM_USER), SNOWFLAKE_PRIVATE_KEY (full contents of rsa_key.p8).
USE ROLE ACCOUNTADMIN;

CREATE USER IF NOT EXISTS CI_DCM_USER
  TYPE = SERVICE
  DEFAULT_ROLE = DCM_DEPLOYER
  DEFAULT_WAREHOUSE = COMPUTE_WH
  COMMENT = 'GitHub Actions deployer for DCM_DEMO';

ALTER USER CI_DCM_USER SET RSA_PUBLIC_KEY = '<PASTE_PUBLIC_KEY_BODY>';

GRANT ROLE DCM_DEPLOYER TO USER CI_DCM_USER;

-- Workspace -> GitHub auth is separate from this CI user: the git-backed Snowsight workspace uses an
-- API integration with Snowflake's GitHub App OAuth (this account: SFE_GITHUB_API_INTEGRATION, usage
-- granted to DCM_DEPLOYER), so no PAT secret is stored in Snowflake.
