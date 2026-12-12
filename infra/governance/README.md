# infra/governance: governance as code

This stack builds the deploy-time security model from the same three Datasphere-style tables that the query-time model reads:

| Table | Meaning |
|---|---|
| `data/TR_AUTH_PERMISSIONS.csv` | `User-ID` has `Restriction`; each row is one criterion (`CompanyCode`, `SalesOrg`, `SalesOffice`, `KPI`) with `EQ` / `BT` / `CP` |
| `data/TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv` | `User` is in `Usergroup` (`g-*`, created by `infra/bootstrap`) |
| `data/TR_AUTH_PERMISSIONS_FACT_VIEW.csv` | `Usergroup` may open `FactView` |
| `data/user_directory.csv` | `User-ID` to Entra UPN |

## What Terraform creates

| Object | Resource | Rule |
|---|---|---|
| One Entra security group per Restriction | `azuread_group.restriction` | name `gov-<restriction lower>`, e.g. `gov-r_sales_at` |
| Group membership | `azuread_group_member.restriction` | users with that Restriction, resolved `User-ID` → UPN → object id (`data.azuread_users`, `ignore_missing = true`) |
| OneLake security roles on `lh_gold` of the stage | `fabric_onelake_data_access_security.gold` (preview) | rendered by `modules/onelake_roles` |
| Workspace Viewer for Usergroups with a FactView row | `fabric_workspace_role_assignment.fact_view` | skips the groups that `infra/fabric` already assigns in that stage (`usergroups_with_workspace_role`): `g-controlling-all` in every stage, `g-dq-stewards` in dev only |

`g-*` groups are read with `data.azuread_group`; they stay owned by `infra/bootstrap`.
Users without a `user_directory` row are listed in output `unmapped_users`; users with a row but no Entra account are listed in `missing_in_entra`. Neither gets a membership or a role.

### Role rendering (`modules/onelake_roles`)

- Criteria inside one Restriction are AND; rows of the same criterion are OR (same rule as `sec.fn_scope` and `nb_05_security_sync`).
- `EQ` → `col = 'v'`; `BT` and `CP` → `col IN (...)`, expanded against `dimension_values.json`.
  The OneLake API rejects `>`, `>=`, `<`, `<=` on string columns, a bare `FALSE` and `LIKE` with `InvalidRLSPredicate` (checked with `dryRun=true`, 12/2026), although [the syntax reference](https://learn.microsoft.com/en-us/fabric/onelake/security/row-level-security-syntax) lists them.
  `BT` keeps the known values between both bounds (inclusive), `CP` keeps the values that match the pattern. Only `*` is a wildcard; every other character is literal. Any operator except `EQ`, `BT` and `CP` fails the plan. No match renders `(col IS NULL AND col IS NOT NULL)`. A pytest fails when `dimension_values.json` drifts from `data/sales.csv`.
- `KPI` rows become a column constraint: base columns plus `cost_of_sales_eur` for `COST_OF_SALES` and `material_margin_eur` for `MATERIAL_MARGIN`. Everything else is hidden.
- `customer_id` (`masked_columns`) is hidden from every role except `R_CONTROLLING_ALL` (`unmasked_restrictions`). `nb_05_security_sync` follows the same rule.
- If all users of a Restriction have identical rows, there is one role `Gov<Restriction>` and its member is the `gov-` group.
  If the rows differ per user (in this data: `R_VIEWER_OFFICE`, each user has another office range), a group cannot carry the difference. The module then renders one role per distinct row set (`Gov<Restriction><first User-ID>`) with the users as direct members. The `gov-` group still exists for audit and workspace access.
- Every role carries both RLS and CLS on `dbo.sales` and `dbo.sales_agg`.

### Checks

- `check.onelake_rule_length`: a row rule above 1000 characters (OneLake limit).
- `check.onelake_role_combination`: users in several roles with different column sets. OneLake answers such a query with an error. With the current CSV this warns for `USR0008`, `USR0012`, `USR0019`, `USR0024`, `USR0028` (a sales or controlling Restriction plus `R_VIEWER_OFFICE`). Query-time security (warehouse RLS, `nb_05` per-user roles) does not have this limit.

## Query-time vs deploy-time governance

| | Query-time (`workspace/warehouse/03_rls.sql`, `sm_sales` RLS, `nb_05_security_sync`) | Deploy-time (this stack) |
|---|---|---|
| Where the rule lives | Auth tables in the warehouse / lakehouse, evaluated per query (`USER_NAME()`, `USERPRINCIPALNAME()`) | Entra groups and OneLake roles, written by `terraform apply` |
| Change of a row | Load the CSV; effective at the next query | PR → plan → apply; effective after apply |
| Audit | Table history | Git history, PR review, plan diff |
| Per-user values | Natural | Needs a role per distinct row set |
| Engines covered | Warehouse SQL, semantic model; `nb_05` for OneLake | All OneLake engines (Spark, SQL endpoint, Direct Lake) |
| Failure mode | Missing user → no rows | Drift between CSV and Entra/Fabric until the next apply |

Use query-time when business users own the auth table and changes are frequent or per user (Datasphere DAC style).
Use deploy-time when access is role-shaped (a group per Restriction), must be reviewed, and must hold for every engine that reads OneLake.
Do not let both own the same lakehouse: `nb_05` PUTs the full role list and deletes Terraform roles; Terraform then recreates them. Run `nb_05` with `dry_run = True` in dev, or set `manage_onelake_roles = false` here.

### How a new row flows

| Change | Query-time | Deploy-time |
|---|---|---|
| New KPI row (`USR0006, R_VIEWER_OFFICE, KPI, EQ, MATERIAL_MARGIN`) | Pipeline loads the table; `gen_grants.py` re-renders DENY/GRANT; `nb_05` rebuilds the user's role | PR changes the CSV → `terraform plan` shows the role's `column_names` adding `material_margin_eur` → apply |
| New user in a Restriction | Row in `TR_AUTH_PERMISSIONS` + `user_directory`; effective at the next query | Same rows → plan adds `azuread_group_member` (and a variant role if the rows differ) → apply |
| New Usergroup with FactView | Create the group in `infra/bootstrap`, then `gen_grants.py` | Same bootstrap group; plan adds `fabric_workspace_role_assignment.fact_view` |

## Terraform coverage matrix

| Governance object | Terraform | Resource / route |
|---|---|---|
| Entra groups | Yes | `azuread_group` |
| Group memberships | Yes | `azuread_group_member` |
| Workspace roles | Yes | `fabric_workspace_role_assignment` |
| Item permissions (share item, Read/ReadData/ReadAll) | No | No provider resource; Fabric UI or REST. FactView V_* are warehouse views, so this stack uses workspace Viewer plus SQL GRANT |
| OneLake security roles (RLS/CLS) | Yes (preview) | `fabric_onelake_data_access_security`; fallback `apply_roles.py` |
| Warehouse RLS / CLS / object GRANT | No | T-SQL: `workspace/warehouse/03_rls.sql`, `05_cls_factview_generated.sql` (dbt grants macro) |
| Semantic model RLS | Yes, as a definition | `fabric_semantic_model` with TMDL `roles/*.tmdl` (owned by `infra/fabric` / fabric-cicd) |
| Domains | Yes | `fabric_domain`, `fabric_domain_workspace_assignments`, `fabric_domain_role_assignments` |
| Tenant settings | Yes | `fabric_tenant_setting` (Fabric admin required); not used in this lab |
| External data shares | Yes | `fabric_external_data_share` |
| Sensitivity labels | No | Purview / Fabric UI |

## Usage

One Terraform workspace per stage, so one state file per stage:

| Stage | Terraform workspace | State file |
|---|---|---|
| dev | `default` | `terraform.tfstate` |
| test | `test` | `terraform.tfstate.d/test/terraform.tfstate` |
| prod | `prod` | `terraform.tfstate.d/prod/terraform.tfstate` |

The stage comes from the selected workspace. There is no `stage` variable, so a plan cannot mix the state of one stage with the workspace of another. A workspace with another name fails the plan.

```sh
cd infra/governance
terraform init
terraform workspace select default
terraform plan -input=false -out=tfplan
terraform apply tfplan

terraform workspace select -or-create test
terraform plan -input=false -out=tfplan
terraform apply tfplan
terraform workspace select default
```

Apply dev first. The `gov-*` groups are tenant-wide: the dev state creates them with their members, test and prod only read them. Select `default` again at the end.

Needs the `infra/fabric` state (workspace and lakehouse ids) and an `az login` with the Fabric provider scope (see `infra/README.md`). OneLake security must be enabled on `lh_gold`.

### REST fallback

When the provider resource is not usable (preview off, OneLake security API change), set `manage_onelake_roles = false` and push the same JSON:

```sh
python infra/governance/apply_roles.py --workspace-id <id> --lakehouse-id <id>
python infra/governance/apply_roles.py --workspace-id <id> --lakehouse-id <id> --apply
```

The first call runs the API with `dryRun=true`.
Trade-off: the resource manages each role on its own and keeps state, so plan shows a diff per role; it does not remove roles it does not know (for example `DefaultReader`). The PUT replaces the full role list, `DefaultReader` included, and has no state or plan.

## Tests

```sh
cd tests/governance
terraform init -backend=false && terraform test
terraform init -backend=false -test-directory=stage_tests
TF_WORKSPACE=test terraform test -test-directory=stage_tests
TF_WORKSPACE=prod terraform test -test-directory=stage_tests
uv run pytest tests/governance
```

- `terraform test` (mock providers, plan only): one group per Restriction, `BT` expands to `IN` with no range operator, `CP` expands to `IN`, unmapped and missing users are excluded, KPI rows hide columns, `customer_id` only for controlling, unknown operators rejected, FactView Viewer assignments. `stage_tests` checks that test and prod create no groups and target their own workspace.
- `pytest`: runs `nb_05_security_sync` cells with stubs and compares effective rows (on `data/sales.csv`) and columns per user with the Terraform-rendered roles.
