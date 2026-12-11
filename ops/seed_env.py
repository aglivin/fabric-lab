import argparse
import re
import struct
import sys
import time
from pathlib import Path

import requests
from azure.identity import AzureCliCredential

import run_item
import upload_landing
from fabric_auth import FABRIC_API, POWERBI_SCOPE, SQL_SCOPE, STORAGE_SCOPE, build_session

POWERBI_API = "https://api.powerbi.com/v1.0/myorg"
SPARK_BUSY_STATUS = 430
TOLERATED_FAILED_TARGETS = ("security_sync",)
TRANSIENT_MARKERS = (str(SPARK_BUSY_STATUS), "Retriable:true")
GOLD_COUNT_QUERY = "SELECT COUNT(*) FROM lh_gold.dbo.sales"
SPARK_RETRIES = 3
SPARK_RETRY_WAIT_SECONDS = 60
GO_LINE = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)
SQL_COPT_SS_ACCESS_TOKEN = 1256


def split_batches(script):
    return [batch.strip() for batch in GO_LINE.split(script) if batch.strip()]


def is_spark_busy(error):
    if isinstance(error, requests.HTTPError) and error.response is not None:
        return error.response.status_code == SPARK_BUSY_STATUS
    return any(marker in str(error) for marker in TRANSIENT_MARKERS)


def only_tolerated_target_failed(result):
    reason = str(result.get("failureReason"))
    return any(f"target {target} failed" in reason for target in TOLERATED_FAILED_TARGETS)


def run_pipeline_with_retry(session, workspace_id, name, sleep=time.sleep):
    item_id = run_item.find_item(session, workspace_id, name, "DataPipeline")
    for attempt in range(1, SPARK_RETRIES + 1):
        try:
            location = run_item.start_job(session, workspace_id, item_id, run_item.JOB_TYPES["pipeline"])
            result = run_item.wait_for_job(session, location, sleep=sleep)
        except requests.HTTPError as error:
            if not is_spark_busy(error) or attempt == SPARK_RETRIES:
                raise
        else:
            if result["status"] == "Completed" or only_tolerated_target_failed(result):
                return result
            if not is_spark_busy(result.get("failureReason")) or attempt == SPARK_RETRIES:
                raise RuntimeError(f"{name}: {result['status']} {result.get('failureReason')}")
        sleep(SPARK_RETRY_WAIT_SECONDS)


def warehouse_server(session, workspace_id, name):
    item_id = run_item.find_item(session, workspace_id, name, "Warehouse")
    response = session.get(f"{FABRIC_API}/workspaces/{workspace_id}/warehouses/{item_id}")
    response.raise_for_status()
    return response.json()["properties"]["connectionString"]


def sql_token_struct(credential):
    token = credential.get_token(SQL_SCOPE).token.encode("utf-16-le")
    return struct.pack(f"<I{len(token)}s", len(token), token)


def connect(server, database, credential):
    import mssql_python

    connection_string = f"Server={server},1433;Database={database};Encrypt=yes;"
    return mssql_python.connect(connection_string, autocommit=True, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: sql_token_struct(credential)})


def apply_sql_files(connection, sql_dir):
    cursor = connection.cursor()
    applied = []
    for path in sorted(sql_dir.glob("[0-9][0-9]_*.sql")):
        for batch in split_batches(path.read_text(encoding="utf-8")):
            cursor.execute(batch)
        connection.commit()
        applied.append(path.name)
    return applied


def refresh_semantic_model(session, workspace_id, name):
    item_id = run_item.find_item(session, workspace_id, name, "SemanticModel")
    response = session.post(f"{POWERBI_API}/groups/{workspace_id}/datasets/{item_id}/refreshes", json={"type": "full"})
    response.raise_for_status()


def gold_row_count(connection):
    cursor = connection.cursor()
    try:
        cursor.execute(GOLD_COUNT_QUERY)
        return cursor.fetchone()[0]
    except Exception:
        return 0


def seed(workspace_id, data_dir, sql_dir, skip_pipeline=False, lakehouse="lh_bronze", warehouse="wh_gold", pipeline="pl_daily", model="sm_sales"):
    credential = AzureCliCredential()
    fabric = build_session(credential=credential)
    server = warehouse_server(fabric, workspace_id, warehouse)
    connection = connect(server, warehouse, credential)
    try:
        if not skip_pipeline and gold_row_count(connection) == 0:
            lakehouse_id = run_item.find_item(fabric, workspace_id, lakehouse, "Lakehouse")
            upload_landing.upload_all(build_session(STORAGE_SCOPE, credential), workspace_id, lakehouse_id, data_dir)
            run_pipeline_with_retry(fabric, workspace_id, pipeline)
        apply_sql_files(connection, sql_dir)
    finally:
        connection.close()
    refresh_semantic_model(build_session(POWERBI_SCOPE, credential), workspace_id, model)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace_id")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--sql-dir", default="workspace/warehouse")
    parser.add_argument("--skip-pipeline", action="store_true")
    args = parser.parse_args()
    seed(args.workspace_id, args.data_dir, Path(args.sql_dir), args.skip_pipeline)
    print(f"seeded {args.workspace_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
