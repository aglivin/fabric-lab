# External and streaming sources

All sources are public or synthetic. No source needs a key in the repo. The only secret, the Eventstream custom endpoint connection string, lives in an environment variable.

## Source overview

| Source | Item(s) | Auth | Target | Load pattern |
| --- | --- | --- | --- | --- |
| ECB Data Portal, daily FX reference rates | `nb_07_api_fx_rates.Notebook` | none (public) | `lh_bronze.dbo.fx_rates` | incremental by `rate_date`, `MERGE` |
| Open-Meteo forecast API, daily weather | `pl_api_weather.DataPipeline` → `nb_07_api_weather_load.Notebook` | none (public) | `lh_bronze` `Files/api/weather/<city>/<date>.json` → `dbo.weather_daily` | ForEach city → notebook fetches with `requests`, `MERGE` on (`city`, `obs_date`) |
| Fabric REST API | `nb_08_api_fabric_admin.Notebook` | token of the running identity, `notebookutils.credentials.getToken("pbi")` | `lh_bronze.dbo.audit_workspaces`, `audit_items`, `audit_job_instances` | append snapshot per run |
| Eventstream sample data (Bicycles) | `es_orders_rt.Eventstream` | none (built in) | `eh_telemetry.bicycles_rt` | streaming |
| Synthetic orders (`ops/stream_producer.py`) | `es_orders_rt.Eventstream` custom endpoint | Event Hub SAS connection string from env var `FABRIC_ES_CONNECTION_STRING` | `eh_telemetry.orders_rt` → update policy → `orders_rt_clean` → materialized views `orders_rt_1m`, `orders_rt_latest`; streaming |

## ECB Data Portal (FX rates)

- Endpoint: `https://data-api.ecb.europa.eu/service/data/EXR/D.<CUR1+CUR2>.EUR.SP00.A?startPeriod=YYYY-MM-DD&endPeriod=YYYY-MM-DD&format=csvdata`.
- Auth: none. No API key, no registration.
- Data: one row per currency and business day. ECB publishes at about 16:00 CET; weekends and TARGET holidays have no rows.
- Empty period: the API answers `404 No results found`. The notebook treats 404 as "no new data".
- Limits: ECB publishes no hard rate limit. The notebook makes one request per run and retries 429/5xx with exponential backoff and jitter (max 5 attempts, cap 60 s, honours `Retry-After`).
- Schema enforcement: the parser checks the CSV header (`CURRENCY`, `CURRENCY_DENOM`, `TIME_PERIOD`, `OBS_VALUE`), skips empty/`NaN` values and fails on non-positive rates; the Delta table has a fixed schema with `NOT NULL` keys.
- Reference: https://data.ecb.europa.eu/help/api/overview

## Open-Meteo (weather)

- Endpoint: `https://api.open-meteo.com/v1/forecast?latitude=..&longitude=..&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=UTC&past_days=N&forecast_days=1`.
- Auth: none.
- Limits: the free tier is for non-commercial use; fair use about 10 000 calls per day, 5 000 per hour, 600 per minute. The pipeline runs `nb_07_api_weather_load` once per city (4 cities by default, sequential), one call each; the notebook sets a 30 s timeout and retries 429/5xx with exponential backoff and `Retry-After`.
- Reference: https://open-meteo.com/en/docs and https://open-meteo.com/en/terms

### Fabric connection (Copy option, not used by the pipeline)

The Copy activity with a REST connection failed: Open-Meteo answers with a zlib `deflate` body and the Copy `RestSource` cannot decode it (`RestResourceReadFailed`). `pl_api_weather` therefore calls the notebook, and `requests` decodes the body. The connection stays in Terraform for reference and is not used by the pipeline.

The connection is not an item and has no Git format. Terraform creates it in `infra/fabric/connections.tf` (`fabric_connection.open_meteo`, output `open_meteo_connection_id`); fabric-cicd injects its id at deploy time.

| Setting | Value |
| --- | --- |
| Connection type | REST (`RestService`, creation method `RestService.Contents`) |
| Base URL | `https://api.open-meteo.com/` |
| Authentication | Anonymous |
| Privacy level | Public |
| Name | `conn-open-meteo-anon` |
| Allow use in gateways | off (cloud only) |

- The pipeline holds the placeholder connection id `a0a0a0a0-0000-4000-8000-00000000c0a1` in `externalReferences.connection`.
- `deploy/parameter.yml` maps this placeholder to the connection id for dev, test and prod (one shared connection). Connection ids are not secrets. After a re-create of the connection, update the literal id from `terraform output open_meteo_connection_id`.
- The deploying identity needs at least *User* on the connection. The creator (lab admin user) is Owner; Terraform makes the CI/CD service principal Owner (`fabric_connection_role_assignment.open_meteo_cicd`).

## Fabric REST API (from a notebook)

- Calls: `GET /v1/workspaces`, `GET /v1/workspaces/{id}`, `GET /v1/workspaces/{id}/items`, `GET /v1/workspaces/{id}/items/{itemId}/jobs/instances`.
- Auth: `notebookutils.credentials.getToken("pbi")`. No secret in the notebook. Under a service principal the `pbi` token has reduced scopes (`Workspace.ReadWrite.All`, `Notebook.ReadWrite.All` and a few others); use MSAL with the full Fabric scope if a call returns 401/403.
- Scope parameter: `current` (default) reads only the notebook's workspace; `all` lists every workspace the identity can see.
- Pagination: follows `continuationUri`.
- Limits: Fabric throttles per identity and API; a throttled call returns `429` with `Retry-After`. The notebook waits for `Retry-After` and retries up to 5 times. Job history covers job-capable items only (`Notebook`, `DataPipeline`, `SparkJobDefinition`, `CopyJob`).
- Reference: https://learn.microsoft.com/rest/api/fabric/articles/throttling

## Real-time: Eventstream custom endpoint

- `es_orders_rt` has two sources: the built-in `SampleData` source `Bicycles` and a `CustomEndpoint` source `orders_endpoint`.
- Two filters split the default stream: `event_type == "order"` → `orders_stream`, `BikepointID != "0"` → `bicycles_stream`.
- Destinations: Eventhouse `eh_telemetry` (`orders_rt`, `bicycles_rt`, processed ingestion). The Activator rule is created on the Eventstream/KQL in the UI and exported; `act_orders_spike.Reflex` stays in the repo as reference only, because an Eventstream destination that points to it makes a circular logicalId reference that fabric-cicd cannot deploy.
- KQL objects: `workspace/kql/03_realtime.kql` (run it in `eh_telemetry` before you start the producer).

### Producer

```bash
export FABRIC_ES_CONNECTION_STRING="$(security find-generic-password -s fabric-es-orders-rt -w)"
uv run --with azure-eventhub python ops/stream_producer.py --rate 5 --count 600 --spike-every 50
uv run python ops/stream_producer.py --count 3 --dry-run
```

- Get the connection string in the Eventstream UI: custom endpoint source → *Event Hub* protocol → *Keys* → connection string (primary key). It contains `EntityPath`.
- The script reads the connection string only from `FABRIC_ES_CONNECTION_STRING`. It has no CLI option and reads no file. Store the value in the macOS Keychain or a CI secret, never in `.env` or the repo.
- `--rate` is events per second, `--count` the number of events, `--spike-every N` makes every Nth order 10 times larger so the spike function and the Activator rule fire.
- Demo run: `--rate 2 --count 180`, then a burst `--rate 20 --count 500 --spike-every 3`, then `--rate 2 --count 120`. `orders_rt_spikes()` flags a company-minute above 3x the median minute of the lookback; normal minutes (about 120 orders/min) are not flagged, the burst minute is (ratio 13 to 33).
- The Eventstream writes to the KQL database `eh_telemetry` (item id from `parameter.yml`), not `kqldb_telemetry`; apply `workspace/kql/03_realtime.kql` there.
- Limits: Eventstream throughput level `Low` (set in `eventstreamProperties.json`); event size up to 1 MB; retention 1 day. The producer sends one event per batch, which is enough for a demo rate of tens of events per second.
- Rotate the key in the Eventstream UI if it leaks; the producer picks up the new value on the next run.

## Apache Airflow job

- `af_orchestration.ApacheAirflowJob` uses the Git format that Fabric exports (`apacheairflowjob-content.json` + `dags/`). Airflow CI/CD is in preview; the content schema is not on Microsoft Learn, it follows the `microsoft/fabric-cicd` sample.
- DAG `pl_daily_then_dbt`: starts `pl_daily` through `POST /v1/workspaces/{ws}/items/{id}/jobs/instances?jobType=Pipeline`, polls the `Location` header, then runs the dbt project with `astronomer-cosmos` (`DbtTaskGroup`).
- dbt profile: generated at parse time with `env_var()` placeholders only (`FABRIC_WAREHOUSE_HOST`, `FABRIC_WAREHOUSE_DATABASE`, `FABRIC_WAREHOUSE_SCHEMA`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`). No value is written to the file.
- Manual steps (secrets are not supported in Airflow Git integration):
  1. Set `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` and `FABRIC_WAREHOUSE_HOST` in the Airflow job environment settings (UI or `environment/updateSettings` API).
  2. Create the Airflow connection `fabric_sp` (login = client id, password = secret, extra `{"tenant_id": "..."}`) and the variables `fabric_workspace_id`, `fabric_pl_daily_id`.
  3. Upload the `dbt/` project to the job files as `dags/dbt/` (File Management API, `PUT .../apacheAirflowJobs/{id}/files/dags/dbt/...?beta=true`). Without it the DAG runs only the `pl_daily` task.
