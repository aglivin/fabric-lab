# Microsoft Fabric limits cheat sheet

Verified on 2026-12-11 against Microsoft Learn (page `updated_at` dates are given per section). Microsoft changes these numbers often: re-check the source before relying on a value.

Legend: "Not confirmed" means I could not find the value on a Learn page during this pass. Treat it as unknown, not as "no limit".

## 1. Capacity SKUs, smoothing, throttling

Sources:
- https://learn.microsoft.com/en-us/fabric/enterprise/licenses (updated 2026-11-10)
- https://learn.microsoft.com/en-us/fabric/enterprise/throttling (updated 2026-11-20)
- https://learn.microsoft.com/en-us/fabric/enterprise/pause-resume (updated 2026-08-14)

Capacity Units (CU) per SKU:

| SKU | CU | Power BI equivalent |
| --- | --- | --- |
| F2 | 2 | - |
| F4 | 4 | - |
| F8 | 8 | EM/A1 |
| F16 | 16 | EM2/A2 |
| F32 | 32 | EM3/A3 |
| F64 | 64 | P1/A4 |
| Trial | 64 (see section 3) | - |
| F128 | 128 | P2/A5 |
| F256 | 256 | P3/A6 |
| F512 | 512 | P4/A7 |
| F1024 | 1024 | P5/A8 |
| F2048 / F4096 / F8192 | 2048 / 4096 / 8192 | - |

- P SKUs are being retired; F SKUs are the recommended path. P capacity is only for customers with an active Enterprise Agreement.
- F SKUs bill per second with a one-minute minimum. Optional yearly reservation.

Bursting and smoothing:
- Bursting lets an operation use more compute than the SKU provides, temporarily.
- Smoothing spreads the CU use over future timepoints. A timepoint is 30 seconds; 24 hours = 2,880 timepoints.
- Interactive operations are smoothed over at least 5 minutes and up to 64 minutes.
- Background operations are smoothed over 24 hours.
- Almost all Warehouse operations are classified as background.
- With On-demand Billing for Apache Spark enabled, Spark does not burst or smooth (pay-as-you-go).

Throttling stages (future-capacity debt):

| Usage of future capacity | Stage | Effect |
| --- | --- | --- |
| up to 10 min | Overage protection | No throttling |
| over 10 min, up to 60 min | Interactive delay | New interactive operations delayed 20 s at submission |
| over 60 min, up to 24 h | Interactive rejection | New interactive operations rejected; background still runs |
| over 24 h | Background rejection | All new requests rejected |

- Throttling continues until carryforward is burned down.
- In-flight operations are never throttled; they run to completion.
- Real-Time Intelligence skips the 20 s delay stage and starts at the 60 min rejection stage.
- Eventstream reduces the CU given to keeping streams open instead of rejecting.
- Error text: `CapacityLimitExceeded`, "Your organization's Fabric compute capacity has exceeded its limits. Try again later".
- Microsoft states it may change the throttling policy.

Pause and resume:
- F SKUs only (not P, not trial).
- Pausing bills the remaining smoothed and overage usage at once. Resuming starts with zero future-capacity debt, so it ends throttling immediately.
- Content on a paused capacity is unavailable.
- Azure RBAC actions needed: `Microsoft.Fabric/capacities/{read,write,suspend/action,resume/action}`.
- Capacity overage billing (stops throttling) costs 3x the normal rate.

Not confirmed: exact per-SKU limits for "Max memory per query" for non-Direct-Lake models (see section 14 for Direct Lake).

## 2. Licensing

Source: https://learn.microsoft.com/en-us/fabric/enterprise/licenses (updated 2026-11-10)

- Free: assigned on first Fabric sign-in. Can create non-Power BI Fabric items in workspaces on F or Trial capacity.
- Pro: needed to create or share Power BI items outside My workspace.
- PPU: Premium features per user (48 refreshes per day, XMLA, models over 1 GB). Does not provision a Fabric capacity and does not allow lakehouses, warehouses, notebooks.
- F64 viewer rule: on F64 or larger (and P SKUs), a user with only a Free license and the Viewer workspace role can view Power BI content. On F SKUs below F64, each viewer needs Pro, PPU, or an individual trial.
- Fabric items are not enabled on a P capacity until Fabric is enabled on it.

## 3. Trial capacity

Sources:
- https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial (updated 2026-12-03)
- https://learn.microsoft.com/en-us/fabric/enterprise/fabric-features (updated 2026-11-20)
- https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing (updated 2026-10-02)

- Duration: 60 days. After expiry, non-Power BI items are inactive; content stays in OneLake for 14 days, can be reactivated by assigning the workspace to a paid F or P capacity.
- Size: F64 (64 CU) or F4 (4 CU). A new tenant may only get F4. An F4 trial may be increased to 64 CU, and 64 can be reduced to 4, under Govern > Capacities > Trial. The change does not reset the 60 days.
- Availability and size are not guaranteed; depends on tenant settings, trial history, region, per-tenant trial limit.
- OneLake storage: up to 1 TB.
- SQL database in Fabric: at most 3 databases on a trial capacity.
- Not available on trial: Copilot, Trusted workspace access, AI experiences (Data agent, AI functions, AI services), Private Link (disabled). Also unsupported on trial per the feature list: ARM APIs and Terraform, on-demand resizing, pause/resume, On-demand Billing for Spark, workspace-level private links, customer-managed keys.
- Trial does support: managed private endpoints and viewing Power BI items with a Free license.
- Spark on trial: 128 VCores, no burst, no queueing. Node sizes X-Large and XX-Large are not allowed on trial. The FTL4 (F4-size trial) has 8 VCores, burst to 16, queue 16.
- Not for production. No autoscale.

## 4. Workspace and item limits

Sources:
- https://learn.microsoft.com/en-us/fabric/fundamentals/workspaces (updated 2026-11-18)
- https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-sql-analytics-endpoint (updated 2026-11-19)

- Up to 1,000 Fabric and Power BI items per workspace.
- A user or service principal can be a member of up to 1,000 workspaces.
- Up to 150 warehouse and SQL analytics endpoint items combined per workspace.
- Up to 150 SQL databases per workspace.
- Up to 1,000 pipelines per workspace.
- Workspace recycle bin retention: 3 to 90 days (tenant setting).
- Workspaces per capacity: Not confirmed (no documented cap found).

## 5. OneLake

Sources:
- https://learn.microsoft.com/en-us/fabric/onelake/onelake-shortcuts (updated 2026-11-08)
- https://learn.microsoft.com/en-us/fabric/onelake/onelake-api-parity (updated 2026-04-10)

Shortcut limits:
- 100,000 shortcuts per Fabric item.
- 100 unique data source connections per item (external shortcuts only).
- 10 shortcuts per OneLake path.
- Shortcut-to-shortcut chain: at most 5 direct links.
- Names, parent paths and target paths cannot contain `%` or `+`. Non-Latin characters are not supported.
- In `Tables/`, shortcuts only at the top level (no subdirectories). Names with spaces are not recognised as Delta tables.
- Shortcut cache: retention 1-28 days; files over 1 GB are not cached; only GCS, S3, S3-compatible and gateway shortcuts.
- Schema shortcuts require a schema-enabled lakehouse.
- Direct Lake over SQL and delegated-identity SQL pass the item owner's identity to shortcut targets, not the caller's.
- Deleting a file or folder inside a shortcut also deletes it in the target if you have write permission there.

OneLake API:
- ADLS Gen2 and Blob APIs are supported with differences. Workspaces and items cannot be created or deleted via ADLS APIs. `setAccessControl` is rejected. Access tier and encryption-scope headers are ignored.
- Maximum file size and path length: Not confirmed.

## 6. Lakehouse and Delta

Sources:
- https://learn.microsoft.com/en-us/fabric/data-engineering/delta-optimization-and-v-order (updated 2026-08-04)
- https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-schemas (updated 2026-08-04)
- https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-sql-analytics-endpoint (updated 2026-11-19)

- V-Order is disabled by default in newly created workspaces (`spark.sql.parquet.vorder.default=false`). Writes are about 15% slower with it on; reads improve. Switch on per session, per table (`delta.parquet.vorder.enabled`) or per write (`parquet.vorder.enabled`). Resource profiles `readHeavyforSpark` and `ReadHeavy` turn it on. Session-level true overrides table and write settings.
- Schemas: enabled by default when created in the portal; not enabled by default when created through the REST API (pass `"enableSchemas": true`). Default schema `dbo` cannot be renamed or removed. Schema names: letters, numbers, underscore only. A schema-enabled lakehouse cannot be shared directly via workspace-level sharing. No in-place migration of a non-schema lakehouse yet.
- SQL analytics endpoint is read-only. Only Delta tables under `Tables/` are exposed. Delta column mapping by name is supported (preview in the endpoint); by ID is not. Schemas named like system schemas (`sys`, `information_schema`) or security principals fail to sync. `varchar(max)` needs the new metadata sync, otherwise 8 KB truncation.
- Delta table size and column count limits: Not confirmed.

## 7. Warehouse

Sources:
- https://learn.microsoft.com/en-us/fabric/data-warehouse/tsql-surface-area (updated 2026-10-14)
- https://learn.microsoft.com/en-us/fabric/data-warehouse/tables (updated 2026-10-14)
- https://learn.microsoft.com/en-us/fabric/data-warehouse/workload-management (updated 2026-05-27)
- https://learn.microsoft.com/en-us/fabric/data-warehouse/limitations (updated 2026-09-02)

Supported now (changed from older guidance):
- IDENTITY columns: supported.
- MERGE: supported, generally available.
- Session-scoped `#temp` tables: supported. Global temp tables are not.
- TRUNCATE TABLE, `sp_rename` for columns, CTEs (nested CTE is preview), `QUALIFY`, `GROUP BY ALL`.

Not supported (verbatim list from the surface-area page):
- Triggers, synonyms, materialized views, recursive queries, `FOR XML`, `SET ROWCOUNT`, `SET TRANSACTION ISOLATION LEVEL`, `sp_showspaceused`, `PREDICT`, `CREATE USER`, manually created multi-column statistics, queries targeting system and user tables together, vector type and search functions.
- `BULK LOAD` (bcp is preview).
- `FOR JSON` only as the last operator (not in subqueries).
- Schema and table names cannot contain `/` or `\`.
- Tables: max 1,024 columns; no computed columns, indexed views, partitioned tables, sequences, sparse columns, unique indexes, user-defined types, external tables.
- PRIMARY KEY and UNIQUE only as NONCLUSTERED NOT ENFORCED; FOREIGN KEY only NOT ENFORCED.
- `ALTER TABLE`: add nullable columns, drop column, constraints (NOT ENFORCED); `ALTER COLUMN` is preview.
- Collation: `Latin1_General_100_BIN2_UTF8` (default, case-sensitive) or `Latin1_General_100_CI_AS_KS_WS_SC_UTF8`; cannot change after creation; case-insensitive only via REST API at creation.
- Cross-region connections are not supported.
- Metadata cache is dropped above 750,000 objects (slower schema operations).

Not documented: CLR and tSQLt. Neither appears as supported on the surface-area page; treat CLR as unsupported and tSQLt as unavailable. Not confirmed on a dedicated Learn page.

Concurrency and size:
- 2,048 user sessions per workspace (error: "The user session limit for the workspace is 2048 and has been reached").
- Compute is split 50/50 into a SELECT pool and a non-SELECT pool; custom SQL pools can change this.
- No fixed concurrent query count is documented. Maximum warehouse size: Not confirmed.

Security:
- RLS: predicate-based filter predicates through `CREATE SECURITY POLICY` and inline TVFs; applies to Warehouse and SQL analytics endpoint only. Direct Lake on SQL falls back to DirectQuery to honour RLS and CLS. No block predicates documented; RLS applies to dbo and `db_owner` too.
- CLS: via `GRANT SELECT` on a column list; Entra authentication only.
- DDM: default, email, random, partial masks. Admin, Member, Contributor roles see unmasked data (they hold CONTROL). Masking can be inferred by range queries; not a full security control.

## 8. SQL database in Fabric

Source: https://learn.microsoft.com/en-us/fabric/database/sql/limitations (updated 2026-10-03)

- Up to 32 vCores, 4 TB storage, 1,024 GB tempdb, 50 MB/s log write throughput.
- 7-day zone-redundant automatic backups; no LTR, no geo-restore, no failover groups, no active geo-replication.
- 150 databases per workspace; 3 on trial.
- No customer-managed keys. No Always Encrypted, ledger, in-memory tables, CDC, server-level roles, SQL Agent, Service Broker, auditing, `EXECUTE AS`.
- Logins not supported; only Entra principals.
- Collation default `SQL_Latin1_General_CP1_CI_AS`; set at deploy via REST API or Fabric CLI, cannot change after.
- A deleted database name cannot be reused.
- Clustered columnstore must be created with the table, or mirroring must be stopped.
- Connection policy fixed to Default (ports 11000-11999 and 1433 outbound).

## 9. Spark

Sources:
- https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing (updated 2026-10-02)
- https://learn.microsoft.com/en-us/fabric/data-engineering/spark-compute (updated 2026-10-02)

- 1 CU = 2 Spark VCores. Burst factor 3x.

| SKU | Spark VCores | Max with burst | Queue limit |
| --- | --- | --- | --- |
| F2 | 4 | 20 | 4 |
| F4 | 8 | 24 | 4 |
| F8 | 16 | 48 | 8 |
| F16 | 32 | 96 | 16 |
| F32 | 64 | 192 | 32 |
| F64 | 128 | 384 | 64 |
| F128 | 256 | 768 | 128 |
| F256 | 512 | 1536 | 256 |
| F512 | 1024 | 3072 | 512 |
| F1024 | 2048 | 6144 | 1024 |
| Trial (F64 size) | 128 | 128 | none |
| FTL4 | 8 | 16 | 16 |

- Over-limit submission returns HTTP 430 `TooManyRequestsForCapacity`.
- Queueing is FIFO, 24-hour expiry. It applies to pipeline, scheduler and Spark job definition runs. It does not apply to interactive notebooks or notebooks submitted through the notebook public API.
- A throttled capacity rejects new Spark jobs instead of queueing.
- Job-level bursting can be disabled per capacity so one job cannot take all burst cores.
- Node sizes: Small 4 vCore/32 GB, Medium 8/64, Large 16/128, X-Large 32/256, XX-Large 64/512 (X-Large and above only on non-trial SKUs). F64 max nodes: 96 small, 48 medium, 24 large, 12 X-Large, 6 XX-Large.
- Starter pool: Medium nodes only, 5-10 s start. Custom pools about 3 minutes; on-demand start 2-5 min. Private Links or managed VNet disable starter pools.
- Default session expiry 20 minutes; pool deallocated 2 minutes after.
- Concurrent sessions per user or per workspace: Not confirmed (admission is by cores).

## 10. Data pipelines, Dataflow Gen2, Copy job

Source: https://learn.microsoft.com/en-us/fabric/data-factory/data-factory-limitations (updated 2026-08-28)

Pipelines:
- 120 activities per pipeline (includes inner activities of containers); 50 parameters; 20 schedules; 100 queued runs; expression 8,192 characters.
- ForEach: 100,000 items, parallelism default 20, max 50. Lookup: 5,000 items.
- Activity timeout maximum 24 hours.
- Per workspace: 10,000 concurrent pipeline runs; 100 concurrent external activities (stored procedure, Web, Webhook); 100 concurrent Lookup/GetMetadata/Delete; 50 concurrent authoring operations.
- Payload per activity run 896 KB; pipeline object 200 KB.
- Tumbling window only partly implemented (interval schedules, no backfill). GetMetadata and Script cannot use KQL databases as source.
- No background token refresh; re-save the pipeline after an Entra password change.

Copy job and copy activity:
- Intelligent throughput optimisation: auto, max 256 per copy activity run or per table; 400 concurrent per workspace, shared between pipelines and Copy job.

Dataflow Gen2:
- 50 queries per dataflow that are staged or have a destination.
- Lakehouse destination: no spaces or special characters in column or table names; duration and binary columns unsupported.
- Delta is case-insensitive for columns (`MyColumn` vs `mycolumn` fails).
- 10 minutes per query for validation and publish.
- Gateway OAuth2 refreshes over 1 hour fail.
- Guest users unsupported. Consuming a dataflow needs Admin, Member or Contributor.
- Re-authentication needed if staging is unused for 90 days.
- Service principal not supported for dataflows in deployment pipelines.

## 11. Eventstream, Eventhouse, KQL, Activator

Sources:
- https://learn.microsoft.com/en-us/fabric/real-time-intelligence/eventhouse (updated 2026-11-08)
- https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-streams/overview (via search summary only, not opened)

Eventstream (from the search summary of the overview page; page itself not opened, medium confidence):
- Max message 1 MB; at-least-once delivery; default retention 1 day, max 90 days; retention beyond 1 day is billed as OneLake storage.
- Throughput tiers Low under 10 MB/s, Medium 10-100 MB/s, High over 100 MB/s. Per-node ceilings from lab tests vary by destination (Lakehouse 40/120/200 MB/s, Eventhouse direct 10/50/100 MB/s).
- Non-partitioned sources such as database CDC: up to 30 MB/s.

Eventhouse:
- Suspends when idle; wake-up latency of a few seconds. Capacity Planner keeps it always on and allows a 7-day schedule in 60-minute blocks; default minimum 2 CU.
- Database shortcuts: source and shortcut must be in the same tenant and region.
- SQL analytics endpoint for KQL needs OneLake availability and schema sync.
- Real-Time Intelligence is throttled only from the 60-minute rejection stage (section 1).
- Retention and caching policy defaults, ingestion limits, size caps: Not confirmed.

Activator:
- Limits and limitations: Not confirmed (the Learn page I tried returned 404). Git integration and deployment pipelines support it (section 12, 13).

## 12. Git integration

Sources:
- https://learn.microsoft.com/en-us/fabric/cicd/git-integration/intro-to-git-integration (updated 2026-12-09)
- https://learn.microsoft.com/en-us/fabric/cicd/git-integration/git-integration-process (updated 2026-10-26)

- Providers: Azure DevOps and GitHub / GitHub Enterprise, cloud only. No submodules. No sovereign clouds. No B2B. GitHub Enterprise Server on a custom domain or private network is unsupported. SHA-256 repos unsupported.
- Supported items include: Report, Semantic model (preview), Paginated report (preview), Pipeline, Dataflow Gen2, Copy Job, Notebook, Lakehouse, Environment, Spark Job Definition, Warehouse, SQL database, Eventhouse, Eventstream, KQL database/queryset/dashboard, Activator, Data Agent, Variable Library, Mirrored database, GraphQL, User Data Functions. ML experiments and models, Airflow, Ontology, Plan, Operations Agent are preview.
- Unsupported items in a connected workspace are ignored (not saved, not deleted).
- Limits: 1,000 items per workspace (sync fails above this); 250 characters full file path; 244 characters branch name; 25 MB per file; 10 folder levels; empty folders are not committed.
- Commit size: GitHub 50 MB total per commit. Azure DevOps 25 MB with a service principal, 125 MB with a user.
- Only a workspace admin connects, disconnects or switches branch (contributors may switch if the workspace setting is on). The Git connection is per user.
- Update always syncs the whole branch; commit and update cannot run at the same time; an item changed on both sides is a conflict and blocks update until resolved.
- Items are matched by logical ID. Recreating a deleted item via Git gives a new item ID, which can duplicate items restored from the recycle bin.
- Sensitivity labels are not exported by default.
- Starting 2027-02-28, users without read-write on all workspace items cannot use Git integration for labelled items.
- LF line endings are enforced on commit.

## 13. Deployment pipelines

Sources:
- https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/intro-to-deployment-pipelines (updated 2026-12-09)
- https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/understand-the-deployment-process (updated 2026-11-30)

- 2 to 10 stages (default 3). The number and names of stages are fixed after creation.
- Workspace must be on a Fabric capacity. Up to 300 items per deployment.
- Pairing decides overwrite versus duplicate; items added after assignment are not auto-paired.
- Data is never copied, only metadata. Not copied: IDs, URLs, permissions, workspace settings, refresh schedules, credentials, role assignments.
- Deploy fails on circular dependencies, on same-name same-type conflicts at first deploy, and while a dataflow is refreshing. PBIR reports are not supported.
- Direct Lake models do not auto-rebind: Direct Lake on SQL uses data source rules; Direct Lake on OneLake uses M parameters and parameter rules (data source rules unsupported).
- Service principal not supported for dataflows. Microsoft 365 groups cannot be pipeline admins.
- The new deployment pipelines UI is preview.
- Supported items mirror the Git list (Warehouse, Lakehouse, Notebook, Pipeline, Dataflow Gen2, Copy Job, Eventstream, Eventhouse, KQL items, Activator, SQL database, Variable Library, Data Agent, Mirrored database, Report, Semantic model (preview where noted)).

## 14. Semantic models and Direct Lake

Source: https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-overview (updated 2026-11-02)

| SKU | Parquet files per table | Row groups per table | Rows per table (millions) | Max model size on disk (GB) | Max memory (GB) |
| --- | --- | --- | --- | --- | --- |
| F2, F4, F8 | 1,000 | 1,000 | 300 | 10 | 3 |
| F16 | 1,000 | 1,000 | 300 | 20 | 5 |
| F32 | 1,000 | 1,000 | 300 | 40 | 10 |
| F64 / P1 | 5,000 | 5,000 | 1,500 | unlimited | 25 |
| F128 / P2 | 5,000 | 5,000 | 3,000 | unlimited | 50 |
| F256 / P3 | 5,000 | 5,000 | 6,000 | unlimited | 100 |
| F512 / P4 | 10,000 | 10,000 | 12,000 | unlimited | 200 |
| F1024 and above | 10,000 | 10,000 | 24,000 | unlimited | 400 |

- Model-size guardrail is evaluated per model; the other guardrails per query. Max memory is not a guardrail (excess causes paging).
- Over the guardrail: Direct Lake on OneLake fails refresh and cannot be queried until tables are optimised; Direct Lake on SQL falls back to DirectQuery if fallback is on.
- DirectQuery fallback also happens for SQL views and SQL-endpoint RLS or granular access control in Direct Lake on SQL. Direct Lake on OneLake never falls back; SQL-endpoint RLS is not applied to it.
- Complex Delta types, binary and GUID are unsupported. String values are limited to 32,764 characters. NaN is unsupported.
- No gateway (on-premises or VNet) for Direct Lake refresh. Cannot be created in My workspace. Cross-region sources are not supported.
- Both Direct Lake modes need a Fabric capacity subscription (SKU); Pro or PPU alone is not enough.
- Calculated tables on Direct Lake on OneLake are preview; calculated columns are user-context only (preview).

Power BI (non-Direct Lake) model size limits per SKU and refresh limits: Not confirmed in this pass.

## 15. REST API throttling, long-running operations, service principals

Sources:
- https://learn.microsoft.com/en-us/rest/api/fabric/articles/throttling (updated 2026-12-01)
- https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation (updated 2026-12-01)
- https://learn.microsoft.com/en-us/rest/api/fabric/articles/identity-support (updated 2026-12-01)

- Unified API quotas, per identity (user, service principal, managed identity), fixed 60-second window, refilled all at once:
  - Platform APIs: 500 calls/min
  - Job Scheduler APIs: 200 calls/min
  - Long-Running Operations APIs: 500 calls/min
- The example timeline on the same page shows 300 requests per window; this conflicts with the 500 figure in the table. Not confirmed which is current; design for the lower number.
- Individual APIs can have extra limits; the most restrictive wins. Every Fabric admin and core public API can be throttled.
- HTTP 429 has two causes, told apart by `errorCode`: `RequestBlocked` (rate limit; honour the `Retry-After` header) and `CapacityLimitExceeded` (capacity overloaded; back off, fix the capacity).
- No remaining-quota header exists.
- LRO: success is 200/201 with a body, or 202 with empty body. 202 adds `Location`, `x-ms-operation-id`, `Retry-After`. Poll Get Operation State until `Succeeded` or `Failed`, then call Get Operation Result (`/v1/operations/{id}/result`). Not every LRO has a result.
- Service principals and managed identities need the tenant setting "Service principals can use Fabric APIs". Support is per API and per item type; for example, creating a warehouse or running a notebook job with an identity that the item does not support fails. Check each API page.

## 16. Admin and Scanner API

Source: https://learn.microsoft.com/en-us/rest/api/power-bi/admin/workspace-info-post-workspace-info (page date 2025-03-25, older than the rest)

- `POST admin/workspaces/getInfo`: 500 requests per hour, 16 simultaneous requests, 1 to 100 workspace IDs per call.
- Caller must be a Fabric admin or a service principal. A service principal must not have admin-consent Power BI permissions on its app registration. Scopes `Tenant.Read.All` or `Tenant.ReadWrite.All` apply only to delegated tokens.
- `datasetSchema` and `datasetExpressions` need full metadata scanning enabled in tenant settings.
- Limits of the other Admin APIs (workspaces, activity events, getScanStatus, getScanResult): Not confirmed.

## 17. Terraform provider microsoft/fabric

Sources:
- https://raw.githubusercontent.com/microsoft/terraform-provider-fabric/main/docs/index.md
- https://api.github.com/repos/microsoft/terraform-provider-fabric/contents/docs/resources (79 resource docs listed on 2026-12-11)
- https://learn.microsoft.com/en-us/fabric/enterprise/fabric-features

- Provider option `preview` is off by default and turns on preview features. Which resources are preview: Not confirmed (the index page does not list them).
- Auth: Azure CLI (default), service principal (secret, certificate, OIDC), managed identity, Azure Developer CLI. Pass secrets through environment variables.
- "Not all Fabric resources support Service Principals yet": use Azure CLI user auth for those.
- The trial capacity is not supported; only a self-provisioned Fabric capacity on Azure. Capacity itself is created with `azurerm`/`azapi`, not this provider. ARM APIs and Terraform are listed as F-SKU only (not P, not trial).
- Open-source, not covered by Microsoft support policies; pull requests are not accepted at this time.
- Resource coverage (examples): workspace, workspace_role_assignment, workspace_git, lakehouse, warehouse, sql_database, notebook, data_pipeline, dataflow, copy_job, eventhouse, eventstream, kql_database, activator, semantic_model, report, environment, variable_library, shortcut, onelake_data_access_security, deployment_pipeline, spark_custom_pool, spark_workspace_settings, connection, gateway, domain, tag, tenant_setting, workspace network and firewall rules.
- Not covered (no resource doc found): Fabric capacity creation, semantic model refresh or data load, Warehouse DDL and data, notebook run execution (see `item_job_scheduler` for jobs only). Dataflow Gen2 and Copy job are resources, but content definition is limited to what the item APIs accept. Not confirmed in detail.

## 18. fabric-cicd

Source: https://microsoft.github.io/fabric-cicd/latest/

- Python 3.9 to 3.14, `pip install fabric-cicd`. Takes any `azure.identity` `TokenCredential` (example uses `AzureCliCredential`).
- Item types: ApacheAirflowJob, CopyJob, CosmosDBDatabase, DataAgent, DataBuildToolJob, DataPipeline, Dataflow, Environment, Eventhouse, Eventstream, GraphModel, GraphQLApi, KQLDashboard, KQLDatabase, KQLQueryset, Lakehouse, Map, MirroredAzureDatabricksCatalog, MirroredDatabase, MLExperiment, MountedDataFactory, Notebook, Ontology, OrgApp, OrgAppAudience, PaginatedReport, Reflex (Activator), Report, SemanticModel, SparkJobDefinition, SQLDatabase, UserDataFunction, VariableLibrary, Warehouse.
- Limits: full deployments only (no commit diff); targets the tenant of the executing identity; only items that have source control and public create/update APIs; `environment` must match a key in `parameter.yml`; `FabricWorkspace` arguments are keyword-only.

## 19. OneLake security

Source: https://learn.microsoft.com/en-us/fabric/onelake/security/data-access-control-model (updated 2026-10-16)

- Roles are Grant only (no Deny). Permissions Read and ReadWrite. Roles can be defined on Lakehouse, Azure Databricks mirrored catalog, mirrored databases, mirrored catalogs.
- 250 roles per item (request raise to 1,000 via Azure Support); 500 members per role; 500 permissions per role.
- Applies to Viewers or users with Read; Admin, Member, Contributor are not affected.
- Role definition changes take about 5 minutes; group membership changes about 1 hour (up to 2 hours with engine caches).
- A user in several roles gets the union. Do not combine roles that allow different column sets when either role has RLS. In the SQL analytics endpoint CLS is stricter (intersection).
- ReadWrite roles cannot have RLS or CLS.
- Spark needs runtime 1.3 with environment 3.5 or higher. Non-schema lakehouses cannot preview RLS/CLS tables. Distribution lists are not resolved by the SQL analytics endpoint. Not compatible with Azure Data Share or Purview Data Share. B2B guests need external collaboration settings changed.
- The tenant setting "Users can access data stored in OneLake with apps external to Fabric" must be on to use shortcuts with OneLake security.

## 20. Copilot and Data agent SKU requirements

Sources:
- https://learn.microsoft.com/en-us/fabric/fundamentals/copilot-fabric-overview (updated 2026-09-04)
- https://learn.microsoft.com/en-us/fabric/data-science/concept-data-agent (updated 2026-11-30)

- Copilot: paid F2 or higher, or a P SKU with Fabric enabled. Not on trial SKUs. Enabled by default for tenants with paid capacities. Not available for sovereign clouds.
- Copilot consumes capacity and can contribute to throttling.
- Azure OpenAI runs in US datacenters and the EU data boundary. Capacities outside those (and the UK for the EU boundary) need the cross-geo processing tenant setting.
- Conversation history for Copilot in notebooks and data agents is kept 28 days unless cleared.
- Data agent: generally available. Needs F2 or higher (or P1 or higher with Fabric enabled), cross-geo processing and storing settings, and at least one data source with data (warehouse, lakehouse, semantic model, KQL database, mirrored database, ontology) with read access.
- Data agent limits: up to 5 data sources; 100 example queries per data source; responses capped at 25 rows and 25 columns; read-only; English only; no unstructured files; source capacity must be in the same region as the agent's capacity; sample queries not supported for semantic model sources.

## Gotchas we hit in this lab

-
