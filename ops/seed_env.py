import argparse
import hashlib
import re
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

import admin_scope
import requests
import run_item
import sqldb_schema
import upload_landing
from azure.identity import AzureCliCredential
from fabric_auth import (
    FABRIC_API,
    POWERBI_SCOPE,
    SQL_SCOPE,
    STORAGE_SCOPE,
    build_session,
)

POWERBI_API = "https://api.powerbi.com/v1.0/myorg"
SPARK_BUSY_STATUS = 430
TOLERATED_FAILED_TARGETS = ("security_sync",)
TRANSIENT_FAILURE = re.compile(
    rf"TooManyRequestsForCapacity|Retriable:true|(?:http|code|status)['\"]?\s*[:=]?\s*['\"]?{SPARK_BUSY_STATUS}\b", re.IGNORECASE
)
GOLD_COUNT_QUERY = "SELECT COUNT(*) FROM lh_gold.dbo.sales"
SPARK_RETRIES = 3
SPARK_RETRY_WAIT_SECONDS = 60
GO_LINE = re.compile(r"^\s*GO\s*$", re.IGNORECASE | re.MULTILINE)
SQL_COPT_SS_ACCESS_TOKEN = 1256
SQLDB_FOLDERS = ("Security", "app/Tables", "app/Views")
SEED_STATE_TABLE = "sec.seed_state"
MISSING_OBJECT_MARKER = "Invalid object name"
SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def split_batches(script):
    return [batch.strip() for batch in GO_LINE.split(script) if batch.strip()]


def is_spark_busy(error):
    if isinstance(error, requests.HTTPError) and error.response is not None:
        return error.response.status_code == SPARK_BUSY_STATUS
    return TRANSIENT_FAILURE.search(str(error)) is not None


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


def sql_database(session, workspace_id, name):
    response = session.get(f"{FABRIC_API}/workspaces/{workspace_id}/sqlDatabases")
    response.raise_for_status()
    item = next(item for item in response.json()["value"] if item["displayName"] == name)
    return item["properties"]["serverFqdn"].split(",")[0], item["properties"]["databaseName"]


def existence_query(script):
    kind, name = sqldb_schema.created_object(script)
    return f"SELECT {'SCHEMA_ID' if kind == 'SCHEMA' else 'OBJECT_ID'}(N'{name}')"


def sqldb_project_files(project_dir):
    return [path for folder in SQLDB_FOLDERS for path in sorted((project_dir / folder).glob("*.sql"))]


def sqldb_drift(cursor, script):
    kind, name = sqldb_schema.created_object(script)
    if kind == "SCHEMA":
        return []
    return sqldb_schema.column_drift(name, sqldb_schema.project_columns(script), sqldb_schema.database_columns(cursor, name))


def apply_sqldb_project(connection, project_dir):
    cursor = connection.cursor()
    missing, drift = [], []
    for path in sqldb_project_files(project_dir):
        script = path.read_text(encoding="utf-8")
        cursor.execute(existence_query(script))
        if cursor.fetchone()[0] is None:
            missing.append((path.name, script))
        else:
            drift += sqldb_drift(cursor, script)
    if drift:
        raise RuntimeError("SQL database differs from the project; migrate it by hand, the seed changes nothing: " + "; ".join(drift))
    for _, script in missing:
        for batch in split_batches(script):
            cursor.execute(batch)
    return [name for name, _ in missing]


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


def is_missing_object(error):
    return MISSING_OBJECT_MARKER in str(error)


def gold_row_count(connection):
    cursor = connection.cursor()
    try:
        cursor.execute(GOLD_COUNT_QUERY)
    except Exception as error:
        if is_missing_object(error):
            return 0
        raise
    return cursor.fetchone()[0]


def data_hash(data_dir):
    digest = hashlib.sha256()
    for path in sorted(Path(data_dir).glob("*.csv")):
        digest.update(path.name.encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def stored_data_hash(connection):
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT data_hash FROM {SEED_STATE_TABLE}")
    except Exception as error:
        if is_missing_object(error):
            return None
        raise
    row = cursor.fetchone()
    return row[0] if row else None


def store_data_hash(connection, value):
    if not SHA256_HEX.fullmatch(value):
        raise ValueError(f"not a SHA-256 hex digest: {value!r}")
    cursor = connection.cursor()
    cursor.execute(f"IF OBJECT_ID(N'{SEED_STATE_TABLE}') IS NULL CREATE TABLE {SEED_STATE_TABLE} (data_hash VARCHAR(64) NOT NULL)")
    cursor.execute(f"DELETE FROM {SEED_STATE_TABLE}")
    cursor.execute(f"INSERT INTO {SEED_STATE_TABLE} (data_hash) VALUES ('{value}')")


def load_warehouse(connection, reload_gold, data_dir, sql_dir, skip_pipeline=False):
    current = data_hash(data_dir)
    reload = not skip_pipeline and (stored_data_hash(connection) != current or gold_row_count(connection) == 0)
    gold_complete = reload and reload_gold()
    apply_sql_files(connection, sql_dir)
    if gold_complete:
        store_data_hash(connection, current)
    return reload


def seed(workspace_id, data_dir, sql_dir, skip_pipeline=False, lakehouse="lh_bronze", warehouse="wh_gold", pipeline="pl_daily", model="sm_sales", sqldb_dir=None, sqldb="sqldb_app"):
    credential = AzureCliCredential()
    fabric = build_session(credential=credential)
    powerbi = build_session(POWERBI_SCOPE, credential)
    powerbi.authenticate()
    server = warehouse_server(fabric, workspace_id, warehouse)
    connection = connect(server, warehouse, credential)

    def reload_gold():
        lakehouse_id = run_item.find_item(fabric, workspace_id, lakehouse, "Lakehouse")
        upload_landing.upload_all(build_session(STORAGE_SCOPE, credential), workspace_id, lakehouse_id, data_dir)
        return run_pipeline_with_retry(fabric, workspace_id, pipeline)["status"] == "Completed"

    try:
        load_warehouse(connection, reload_gold, data_dir, sql_dir, skip_pipeline)
    finally:
        connection.close()
    if sqldb_dir:
        sqldb_server, sqldb_name = sql_database(fabric, workspace_id, sqldb)
        sqldb_connection = connect(sqldb_server, sqldb_name, credential)
        try:
            apply_sqldb_project(sqldb_connection, sqldb_dir)
        finally:
            sqldb_connection.close()
    refresh_semantic_model(powerbi, workspace_id, model)


def seed_with_admins(workspace_id, data_dir, *args, **kwargs):
    with tempfile.TemporaryDirectory() as folder:
        copy = shutil.copytree(data_dir, Path(folder) / "data")
        upns = admin_scope.workspace_admin_upns(build_session(), workspace_id)
        print(f"workspace admins added to the access tables: {admin_scope.add_admins(copy, upns)}")
        seed(workspace_id, copy, *args, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace_id")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--sql-dir", default="workspace/warehouse")
    parser.add_argument("--skip-pipeline", action="store_true")
    parser.add_argument("--sqldb-dir", default="workspace/sqldb_app.SQLDatabase")
    parser.add_argument("--admins-see-all", action="store_true")
    args = parser.parse_args()
    run = seed_with_admins if args.admins_see_all else seed
    run(args.workspace_id, args.data_dir, Path(args.sql_dir), args.skip_pipeline, sqldb_dir=Path(args.sqldb_dir))
    print(f"seeded {args.workspace_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
