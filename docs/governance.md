# Governance from SAP Datasphere-style authorisation tables

Business owners keep access rules in three tables, in the style of SAP Datasphere data access controls. The lab reads the same tables in two ways:

- **Query-time:** the engine evaluates the tables at every query for the signed-in user (Warehouse, semantic model, `nb_05_security_sync`).
- **Deploy-time:** Terraform reads the same CSVs and writes Entra groups and OneLake security roles (`infra/governance`).

All users, groups and values are synthetic.

## The tables

| Table | Columns | Meaning | Rows |
|---|---|---|---|
| [`TR_AUTH_PERMISSIONS`](../data/TR_AUTH_PERMISSIONS.csv) | `Permission-ID`, `User-ID`, `Restriction`, `Criterion`, `Operator`, `First Value`, `Second Values`, `Comment` | One criterion of one Restriction for one user. `Criterion` is `CompanyCode`, `SalesOrg`, `SalesOffice` or `KPI` | 158 |
| [`TR_AUTH_PERMISSIONS_USER_USERGROUPS`](../data/TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv) | `User`, `Usergroup` | User is in a `g-*` group | 48 |
| [`TR_AUTH_PERMISSIONS_FACT_VIEW`](../data/TR_AUTH_PERMISSIONS_FACT_VIEW.csv) | `Usergroup`, `FactView`, `Comment` | Group may open a fact view (`V_SALES`, `V_SALES_AGG`, `V_DQ_RESULT`, `V_DQ_KPI`) | 11 |
| [`user_directory`](../data/user_directory.csv) | `user_id`, `upn` | `User-ID` to Entra UPN | 39 |

Restrictions in the data: `R_SALES_AT`, `R_SALES_DE`, `R_CONTROLLING_ALL`, `R_DQ_STEWARD`, `R_VIEWER_OFFICE`. Operators: `EQ` (110 rows), `BT` (24), `CP` (24). `USR0040` has rules but no `user_directory` row on purpose (the unmapped persona).

Example, user `USR0002` in `R_SALES_AT`:

| Criterion | Operator | First Value | Second Values |
|---|---|---|---|
| CompanyCode | EQ | AT01 | |
| SalesOrg | CP | AT* | |
| KPI | EQ | NET_SALES, COST_OF_SALES, MATERIAL_MARGIN (three rows) | |

### Evaluation rules

- Criteria inside one Restriction are AND. Rows of the same criterion are OR.
- A user with several Restrictions gets the union of rows.
- A criterion that a Restriction does not mention does not filter.
- Members of `g-controlling-all` see every row.
- A user without a `user_directory` row sees nothing.
- `KPI` rows decide the visible measure columns: `COST_OF_SALES` → `cost_of_sales_eur`, `MATERIAL_MARGIN` → `material_margin_eur`. `NET_SALES` and the base columns are always visible.

### Operator mapping

| Operator | Meaning | Warehouse (`sec.fn_scope`) | Semantic model (DAX) | OneLake role (`infra/governance`) |
|---|---|---|---|---|
| `EQ` | equal | `= [First Value]` | `=` | `col = 'v'` |
| `BT` | between, inclusive | `BETWEEN [First Value] AND [Second Values]` | `>=` and `<=` | `col IN (...)`: known values between both bounds |
| `CP` | pattern, `*` = any | `LIKE REPLACE([First Value], '*', '%')` | `SEARCH` with `*` as wildcard, anchored at both ends | `col IN (...)`: known values that match |

**Live finding.** The OneLake security API rejects `>`, `>=`, `<`, `<=` on string columns, `LIKE` and a bare `FALSE` with `InvalidRLSPredicate` (checked with `dryRun=true`, December 2026), although the [row-level security syntax page](https://learn.microsoft.com/en-us/fabric/onelake/security/row-level-security-syntax) lists them. So `infra/governance/modules/onelake_roles` expands `BT` and `CP` against [`dimension_values.json`](../infra/governance/dimension_values.json). No match renders `(col IS NULL AND col IS NOT NULL)`. A pytest fails when `dimension_values.json` drifts from `data/sales.csv`. Trade-off: a new company code needs a new apply before a `BT` role sees it.

## Query-time model

```mermaid
flowchart LR
    U["User signs in<br/>UPN"] --> Q{"Engine"}
    Q -->|T-SQL| WH["wh_gold<br/>sec.scope_policy"]
    Q -->|DAX| SM["sm_sales<br/>role dynamic_scope"]
    Q -->|Spark, SQL endpoint| OL["lh_gold<br/>OneLake roles Scope*"]
    WH --> F1["sec.fn_scope<br/>USER_NAME() → user_directory<br/>→ TR_AUTH_PERMISSIONS"]
    SM --> F2["USERPRINCIPALNAME()<br/>→ user_directory<br/>→ TR_AUTH_PERMISSIONS"]
    OL --> F3["nb_05_security_sync<br/>one role per user"]
    F1 --> R["Rows in scope"]
    F2 --> R
    F3 --> R
    classDef tbl fill:#fde68a,stroke:#b45309,color:#111827
    classDef chk fill:#fef9c3,stroke:#ca8a04,color:#111827
    class WH,SM,OL tbl
    class F1,F2,F3 chk
```

| Mechanism | Code | What it does |
|---|---|---|
| Warehouse RLS | [`workspace/warehouse/03_rls.sql`](../workspace/warehouse/03_rls.sql) | Inline TVF `sec.fn_scope(company_code, sales_org, sales_office)` matches `LOWER(USER_NAME())` to `sec.user_directory`, then evaluates `EQ`/`BT`/`CP`. Security policy `sec.scope_policy` filters `dbo.sales`, `dbo.sales_agg` (three dimensions) and `dbo.dq_result`, `dbo.dq_kpi` (company code only) |
| Warehouse CLS | [`workspace/warehouse/gen_grants.py`](../workspace/warehouse/gen_grants.py) → [`05_cls_factview_generated.sql`](../workspace/warehouse/05_cls_factview_generated.sql) | Per Usergroup: `DENY SELECT` on a KPI column when not every member has that KPI row. Applies to `sales`, `sales_agg`, `V_SALES`, `V_SALES_AGG`. FactView rows become view `GRANT`s |
| Warehouse DDM | [`workspace/warehouse/04_ddm.sql`](../workspace/warehouse/04_ddm.sql) | `customer_id` masked with `partial(1, "XXXX", 2)`; `UNMASK` for `g-controlling-all` and `g-dq-stewards`. The dbt mart `fct_sales` gets the same mask in a post-hook. OneLake roles have no masking, so only `R_CONTROLLING_ALL` reads `customer_id` there |
| Auth tables | `05_cls_factview_generated.sql`, dbt `apply_kpi_grants` | `DENY SELECT ON SCHEMA::sec` for every Usergroup. The policy is schema-bound, so it [reads the auth tables without permission checks](https://learn.microsoft.com/en-us/fabric/data-warehouse/row-level-security). In `wh_gold` only: the tables in `lh_gold` need OneLake security |
| Semantic model RLS | [`roles/dynamic_scope.tmdl`](../workspace/sm_sales.SemanticModel/definition/roles/dynamic_scope.tmdl) | DAX filters with `USERPRINCIPALNAME()`. `sales` uses all three dimensions. `dq_kpi` needs `g-dq-stewards` and the company scope of the warehouse, or `g-controlling-all`. The auth tables are model tables; the role shows each user only the own rows. Needed because the model is Direct Lake on OneLake, which does not apply SQL endpoint RLS |
| OneLake roles (per user) | [`nb_05_security_sync`](../workspace/nb_05_security_sync.Notebook) | Reads the tables from `lh_gold`, builds one role `Scope<User-ID>` per user (RLS + CLS) and `ScopeControllingAll`, then PUTs the full list to `dataAccessRoles`. With `dry_run = True` (the value in every stage) it only computes the list, because Terraform owns the roles |
| dbt | [`dbt/models/security`](../dbt/models/security), `dbt/macros/governance` | Security models and a grants macro on `wh_gold` |

Change of a row: load the CSV, the next query uses it. No deploy.

## Deploy-time model

```mermaid
flowchart LR
    CSV["data/TR_AUTH_*.csv<br/>user_directory.csv"] --> PR["Pull request"]
    PR --> PLAN["terraform plan<br/>infra/governance"]
    PLAN --> APPLY["terraform apply"]
    APPLY --> G["azuread_group gov-*<br/>one per Restriction"]
    APPLY --> M["azuread_group_member<br/>User-ID → UPN → object id"]
    APPLY --> R["fabric_onelake_data_access_security<br/>roles on lh_gold"]
    APPLY --> V["fabric_workspace_role_assignment<br/>Viewer for FactView groups"]
    classDef ci fill:#f3f4f6,stroke:#111827,color:#111827
    classDef chk fill:#fef9c3,stroke:#ca8a04,color:#111827
    class PR,PLAN,APPLY ci
    class G,M,R,V chk
```

- One Entra group `gov-<restriction>` per Restriction, for example `gov-r_sales_at`.
- One OneLake role `Gov<Restriction>` per Restriction when all its users have identical rows. The member is the `gov-` group.
- When the rows differ per user (`R_VIEWER_OFFICE`: each viewer has another office range), one role per distinct row set, named `Gov<Restriction><first User-ID>`, with the users as direct members.
- Result with the current data: **19 roles** (`R_VIEWER_OFFICE` 15 variants, the other four Restrictions one role each). I re-derived the number from the CSVs; it assumes every mapped user exists in Entra.
- Every role has RLS and CLS on `dbo.sales` and `dbo.sales_agg`.
- Unmapped users go to output `unmapped_users`; mapped users without an Entra account go to `missing_in_entra`. Neither gets a membership.
- `check.onelake_rule_length` warns on row rules over 1 000 characters.
- Fallback without the preview resource: `manage_onelake_roles = false`, then `apply_roles.py` PUTs the same JSON (output `data_access_roles_json`).

### Conflicting roles

OneLake answers a query with an error when a user is in several roles with different column sets and one of them has RLS. `check.onelake_role_combination` lists these users. With the current data: `USR0008`, `USR0012`, `USR0019`, `USR0024`, `USR0028` (a sales or controlling Restriction plus `R_VIEWER_OFFICE`). Query-time security has no such limit. Fix options: give the user one Restriction, or align the KPI rows of both Restrictions.

### Do not let both models own one lakehouse

`nb_05_security_sync` PUTs the full role list and deletes the Terraform roles. The next `terraform apply` creates them again. Run `nb_05` with `dry_run = True` where Terraform owns the roles, or set `manage_onelake_roles = false`.

## Dynamic governance at scale

The design keeps the rules in data and keeps the identity layer small.

### Rules in data, few groups

- A rule is a row in `TR_AUTH_PERMISSIONS` with an operator `EQ`, `BT` or `CP`. A new rule is a new row. It needs no new Entra group.
- Entra holds a few coarse groups: five `g-*` personas and one `gov-*` group per Restriction (five Restrictions).
- The user-specific part stays in the rows. `R_VIEWER_OFFICE` gives every viewer another office range with the same Restriction and the same group.

| Change | Query-time | Deploy-time |
|---|---|---|
| New value for a user | New row | New row, then `terraform apply` |
| New user in an existing Restriction | Rows plus `user_directory` | Same, membership in `gov-<restriction>` |
| New Restriction | Rows only | Rows, then apply creates the group and role |

### Query-time engine

| Layer | Mechanism | Identity function |
|---|---|---|
| Warehouse rows | `sec.fn_scope` with security policy `sec.scope_policy` ([`03_rls.sql`](../workspace/warehouse/03_rls.sql)) | `USER_NAME()` |
| Warehouse columns | `DENY SELECT (column)` generated from KPI rows ([`gen_grants.py`](../workspace/warehouse/gen_grants.py), dbt `apply_kpi_grants`) | database user |
| Warehouse masking | Dynamic data masking on `customer_id` ([`04_ddm.sql`](../workspace/warehouse/04_ddm.sql)) | `UNMASK` for two groups |
| Semantic model rows | Role `dynamic_scope` ([`dynamic_scope.tmdl`](../workspace/sm_sales.SemanticModel/definition/roles/dynamic_scope.tmdl)) | `USERPRINCIPALNAME()` |

The engine reads the tables at each query, so a new row is live at the next query. Microsoft Learn: [row-level security](https://learn.microsoft.com/en-us/fabric/data-warehouse/row-level-security), [column-level security](https://learn.microsoft.com/en-us/fabric/data-warehouse/column-level-security), [dynamic data masking](https://learn.microsoft.com/en-us/fabric/data-warehouse/dynamic-data-masking), [Warehouse security overview](https://learn.microsoft.com/en-us/fabric/data-warehouse/security).

### Deploy-time engine

- Terraform stack [`infra/governance`](../infra/governance) reads the same CSVs with `csvdecode` ([`locals.tf`](../infra/governance/locals.tf)).
- `for_each` over the Restrictions creates the `gov-*` groups and memberships ([`entra.tf`](../infra/governance/entra.tf)). `for_each` over the role map creates one `fabric_onelake_data_access_security` per role ([`onelake.tf`](../infra/governance/onelake.tf)).
- With the current data this gives 19 OneLake roles. `BT` and `CP` become `IN` lists, because the OneLake API rejects range operators on string columns (see [Operator mapping](#operator-mapping)).
- Adding a rule means a CSV row and a PR. `terraform plan` shows the changed role. No Terraform code changes.
- Microsoft Learn: [OneLake security overview](https://learn.microsoft.com/en-us/fabric/onelake/security/get-started-security), [data access control model](https://learn.microsoft.com/en-us/fabric/onelake/security/data-access-control-model).

### Scaling options

| Option | Effect | Cost or limit |
|---|---|---|
| [Entra dynamic membership groups](https://learn.microsoft.com/en-us/entra/identity/users/groups-dynamic-membership) | Membership of a `g-*` or `gov-*` group follows a user attribute (department, country) with no manual member list | Needs Entra ID P1. Not used in this lab: the lab groups have static members from `data/users.csv` |
| Attribute-based rows | One row per attribute value (`SalesOrg CP AT*`) for a group, instead of one group per value | Fewer groups and roles. Rows stay in the engine that reads the table |
| Query-time first | Per-user values live in rows, so the OneLake role count does not grow with users | The OneLake `nb_05_security_sync` still builds one role per user; use Terraform roles per Restriction where it matters |

Limits to plan for:

- OneLake roles per item: I did not find a confirmed number on the Learn pages above. Treat it as unknown and keep the role count low by grouping users with identical rows (the current 19 roles come from 5 Restrictions).
- Overlapping roles: a user in several roles with different column sets and RLS gets a query error (five users today, see [Conflicting roles](#conflicting-roles)). In the Warehouse, a `DENY` on a column from one group stays in force for a member even when another group has a `GRANT` (T-SQL `DENY` precedence).
- Workspace roles bypass the data-plane rules: users with Admin, Member or Contributor on a workspace see all data regardless of RLS and OneLake roles. Give report consumers Viewer or item permissions only. See [workspaces and roles](https://learn.microsoft.com/en-us/fabric/security/permission-model).
- Direct Lake on OneLake does not apply SQL endpoint RLS, so the semantic model keeps its own DAX role.
- Rule length: `check.onelake_rule_length` warns on row rules over 1 000 characters.

## Query-time vs deploy-time

| | Query-time | Deploy-time |
|---|---|---|
| Rule lives in | Auth tables in `lh_gold` / `wh_gold` | Entra groups and OneLake roles |
| Change takes effect | Next query (OneLake roles: next `nb_05` run) | After PR, plan, apply. Role change about 5 min, group membership up to about 1 h |
| Audit | Table history | Git history, PR review, plan diff |
| Per-user values | Natural | One role per distinct row set |
| Engines | Warehouse SQL, semantic model; OneLake through `nb_05` | Every OneLake engine (Spark, SQL endpoint, Direct Lake) |
| Failure mode | Missing user sees no rows | Drift between CSV and Entra/Fabric until the next apply |

Use query-time when business users own the table and rows change often or per user. Use deploy-time when access is role-shaped, must be reviewed, and must hold for every engine.

## How a new permission row flows to access

Example: give `USR0006` (`R_VIEWER_OFFICE`) the KPI `MATERIAL_MARGIN`.

1. The owner adds the row `USR0006, R_VIEWER_OFFICE, KPI, EQ, MATERIAL_MARGIN` to `data/TR_AUTH_PERMISSIONS.csv` and opens a PR.
2. PR checks run `tests/governance` (`terraform test` with mock providers and the `nb_05` parity test) and `tests/sql`.
3. After the merge, the `deploy` workflow starts, because `data/**` is a trigger path. `ops/seed_env.py` compares the SHA-256 of `data/*.csv` with the hash in `sec.seed_state` of `wh_gold`. When the hash differs, it uploads the CSVs to `lh_bronze/Files/landing` and runs `pl_daily`, which loads the table into `lh_bronze` and copies it to `lh_gold` (`nb_03_gold`). The seed writes the new hash only after `pl_daily` completed without a tolerated failure and all warehouse scripts succeeded. When the hash is unchanged, the seed skips the upload and `pl_daily`. After the deploy, `dbt build` rebuilds `security.*` and `marts.*`, so a revoked permission also leaves the dbt marts.
4. `00_lock_generated.sql` denies `SELECT` on schema `dbo` to every Usergroup. The Warehouse load (`workspace/warehouse/01_load.sql`) then drops the security policy and reloads `sec.TR_AUTH_PERMISSIONS` from `lh_gold`. `03_rls.sql` recreates `sec.fn_scope` and the policy. The last statements of `05_cls_factview_generated.sql` revoke the schema `DENY`. When any script fails, the `DENY` stays, so readers see no rows instead of rows without RLS until the next successful seed. From then on every query uses the row.
5. `gen_grants.py` re-renders `05_cls_factview_generated.sql` and `00_lock_generated.sql`; `tests/sql/test_warehouse_reload.py` fails when a CSV PR skips this step. The `DENY` on `material_margin_eur` for the group stays while not every member has the KPI.
6. The semantic model reads the new row at the next Direct Lake frame.
7. `nb_05_security_sync` (step `security_sync` of `pl_daily`) computes the user's OneLake role with `material_margin_eur`; it writes nothing while `dry_run = True`.
8. Deploy-time path: `terraform plan` in `infra/governance` shows the role's `column_names` adding `material_margin_eur`. `terraform apply` writes it. OneLake applies role changes in about 5 minutes.

Human workspace admins need no row in the CSV files: `ops/seed_env.py --admins-see-all` adds them during the deploy (`ops/admin_scope.py`). Without a row an admin also sees 0 rows.

A new user follows the same steps plus a row in `user_directory.csv` and, for Entra, a user in `data/users.csv` (`infra/bootstrap`). A new Usergroup with FactView rows also needs the group in `infra/bootstrap/groups.tf`.

## Verified results

Measured live in the dev workspace (December 2026). The counts match `data/sales.csv`: 50 000 rows in total, 9 340 rows with company code `AT01`.

| Identity | Engine | Rows of `sales` | Check |
|---|---|---|---|
| Unmapped (CI service principal, not in `user_directory`) | Warehouse | 0 | [`rls_unmapped_identity_sees_zero.sql`](../tests/integration/warehouse/rls_unmapped_identity_sees_zero.sql) |
| `g-sales-at` member (`R_SALES_AT`: `AT01`, `AT*`) | Warehouse, report `security_check` | 9 340 | manual sign-in; unit logic in `tests/sql/test_rls.py` |
| `g-controlling-all` member | Warehouse | 50 000 | `reconcile_counts_with_lh_gold.sql` |

Other checks: `rls_policy_enabled.sql` (policy on four tables), `cls_and_ddm_deployed.sql` (`DENY` rows and masked `customer_id`), `no_null_or_duplicate_keys.sql` (only `EQ`/`BT`/`CP`, `BT` has an upper bound), and the parity test that compares the Python scope with the T-SQL predicate for every user (`tests/unit/test_scope.py`).

Not verified from the repo: the live row counts above are recorded results, not re-run for this page. The Terraform-side role count is derived, not read from state.

## Terraform coverage for governance objects

| Object | Terraform | Route |
|---|---|---|
| Entra groups and members | Yes | `azuread_group`, `azuread_group_member` |
| Workspace roles | Yes | `fabric_workspace_role_assignment` |
| OneLake security roles | Yes (preview) | `fabric_onelake_data_access_security`; fallback `apply_roles.py` |
| Semantic model RLS | As a definition | TMDL `roles/*.tmdl`, deployed by `fabric-cicd` |
| Warehouse RLS, CLS, GRANT | No | T-SQL in `workspace/warehouse`, dbt grants |
| Item permissions (share, ReadData, ReadAll) | No | Fabric UI or REST |
| Sensitivity labels | No | Purview, Fabric UI |

Full matrix: [`terraform.md`](terraform.md).
