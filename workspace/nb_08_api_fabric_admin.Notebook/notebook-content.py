# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "00000000-0000-0000-0000-000000000001",
# META       "default_lakehouse_name": "lh_bronze",
# META       "default_lakehouse_workspace_id": "00000000-0000-0000-0000-000000000000"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Fabric REST API from a notebook
# Calls the Fabric REST API with the token of the running identity (`notebookutils.credentials.getToken("pbi")`, no secret) and writes snapshots to audit tables in `lh_bronze.dbo`:
# - `audit_workspaces`: `GET /v1/workspaces`
# - `audit_items`: `GET /v1/workspaces/{id}/items`
# - `audit_job_instances`: `GET /v1/workspaces/{id}/items/{itemId}/jobs/instances` for job-capable items
#
# Pagination follows `continuationUri`; 429 and 5xx are retried with `Retry-After` or exponential backoff. Under a service principal the `pbi` token has reduced scopes (see Microsoft Learn, NotebookUtils credentials).

# PARAMETERS CELL ********************

scope = "current"
run_id = "manual"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import random
import time

import requests

FABRIC_API = "https://api.fabric.microsoft.com/v1"
JOB_ITEM_TYPES = frozenset({"Notebook", "DataPipeline", "SparkJobDefinition", "CopyJob"})
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


def backoff_seconds(attempt, base=2.0, cap=60.0, jitter=random.random):
    return min(cap, base**attempt) + jitter()


def retry_delay(response, attempt):
    retry_after = response.headers.get("Retry-After", "")
    return float(retry_after) if retry_after.isdigit() else backoff_seconds(attempt)


def get_json(session, url, params=None, attempts=5, sleep=time.sleep):
    for attempt in range(1, attempts + 1):
        response = session.get(url, params=params, timeout=60)
        if response.status_code not in RETRYABLE_STATUS or attempt == attempts:
            response.raise_for_status()
            return response.json()
        sleep(retry_delay(response, attempt))


def paginate(session, url, params=None, sleep=time.sleep):
    rows = []
    while url:
        page = get_json(session, url, params, sleep=sleep)
        rows.extend(page.get("value", []))
        url, params = page.get("continuationUri"), None
    return rows


def workspace_rows(workspaces, snapshot_at):
    return [
        {
            "workspace_id": workspace["id"],
            "workspace_name": workspace.get("displayName"),
            "workspace_type": workspace.get("type"),
            "capacity_id": workspace.get("capacityId"),
            "snapshot_at": snapshot_at,
        }
        for workspace in workspaces
    ]


def item_rows(workspace_id, items, snapshot_at):
    return [
        {
            "workspace_id": workspace_id,
            "item_id": item["id"],
            "item_name": item.get("displayName"),
            "item_type": item.get("type"),
            "folder_id": item.get("folderId"),
            "snapshot_at": snapshot_at,
        }
        for item in items
    ]


def job_rows(workspace_id, item, instances, snapshot_at):
    return [
        {
            "workspace_id": workspace_id,
            "item_id": item["id"],
            "item_name": item.get("displayName"),
            "item_type": item.get("type"),
            "job_instance_id": instance["id"],
            "job_type": instance.get("jobType"),
            "invoke_type": instance.get("invokeType"),
            "status": instance.get("status"),
            "start_time_utc": instance.get("startTimeUtc"),
            "end_time_utc": instance.get("endTimeUtc"),
            "failure_reason": (instance.get("failureReason") or {}).get("message"),
            "snapshot_at": snapshot_at,
        }
        for instance in instances
    ]


def job_capable(items):
    return [item for item in items if item.get("type") in JOB_ITEM_TYPES]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from datetime import datetime, timezone

session = requests.Session()
session.headers["Authorization"] = f"Bearer {notebookutils.credentials.getToken('pbi')}"
snapshot_at = datetime.now(timezone.utc).isoformat()

if scope == "all":
    workspaces = paginate(session, f"{FABRIC_API}/workspaces")
else:
    context = notebookutils.runtime.context
    workspaces = [get_json(session, f"{FABRIC_API}/workspaces/{context['currentWorkspaceId']}")]

workspaces_out, items_out, jobs_out = workspace_rows(workspaces, snapshot_at), [], []
for workspace in workspaces:
    items = paginate(session, f"{FABRIC_API}/workspaces/{workspace['id']}/items")
    items_out += item_rows(workspace["id"], items, snapshot_at)
    for item in job_capable(items):
        instances = paginate(session, f"{FABRIC_API}/workspaces/{workspace['id']}/items/{item['id']}/jobs/instances")
        jobs_out += job_rows(workspace["id"], item, instances, snapshot_at)

print(f"workspaces={len(workspaces_out)} items={len(items_out)} job_instances={len(jobs_out)}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from pyspark.sql import functions as F

settings = notebookutils.variableLibrary.getLibrary("vl_settings")

AUDIT_SCHEMAS = {
    "audit_workspaces": "workspace_id string, workspace_name string, workspace_type string, capacity_id string, "
    "snapshot_at string",
    "audit_items": "workspace_id string, item_id string, item_name string, item_type string, folder_id string, "
    "snapshot_at string",
    "audit_job_instances": "workspace_id string, item_id string, item_name string, item_type string, "
    "job_instance_id string, job_type string, invoke_type string, status string, start_time_utc string, "
    "end_time_utc string, failure_reason string, snapshot_at string",
}


def append_snapshot(rows, table):
    if not rows:
        return 0
    frame = (
        spark.createDataFrame(rows, AUDIT_SCHEMAS[table])
        .withColumn("snapshot_at", F.to_timestamp("snapshot_at"))
        .withColumn("_run_id", F.lit(run_id))
    )
    frame.write.mode("append").option("mergeSchema", True).saveAsTable(f"{settings.lh_bronze}.dbo.{table}")
    return len(rows)


written = {
    "audit_workspaces": append_snapshot(workspaces_out, "audit_workspaces"),
    "audit_items": append_snapshot(items_out, "audit_items"),
    "audit_job_instances": append_snapshot(jobs_out, "audit_job_instances"),
}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json

notebookutils.notebook.exit(json.dumps(written))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
