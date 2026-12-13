import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))

import run_item
import scan
import upload_landing

API = "https://api.example/admin"


def response(payload=None, headers=None):
    mock = MagicMock()
    mock.json.return_value = payload
    mock.headers = headers or {}
    return mock


def test_landing_url():
    url = upload_landing.landing_url("ws-fabriclab-dev", "lh_bronze", "sales.csv")
    assert url == (
        "https://onelake.dfs.fabric.microsoft.com/ws-fabriclab-dev/"
        "lh_bronze.Lakehouse/Files/landing/sales.csv"
    )


def test_upload_file_sends_create_append_flush():
    session = MagicMock()
    upload_landing.upload_file(session, "u", b"abc")
    assert session.put.call_args.kwargs["params"] == {"resource": "file"}
    assert session.patch.call_args_list[0].kwargs["params"]["action"] == "append"
    assert session.patch.call_args_list[1].kwargs["params"] == {"action": "flush", "position": 3}


def test_upload_all_only_csv(tmp_path):
    (tmp_path / "a.csv").write_text("x")
    (tmp_path / "b.parquet").write_text("x")
    urls = upload_landing.upload_all(MagicMock(), "ws", "lh", tmp_path)
    assert len(urls) == 1 and urls[0].endswith("/a.csv")


def test_chunked():
    assert [len(c) for c in scan.chunked(list(range(250)))] == [100, 100, 50]


def test_wait_for_scan_polls_until_succeeded():
    session = MagicMock()
    session.get.side_effect = [
        response({"status": "Running"}),
        response({"status": "Running"}),
        response({"status": "Succeeded"}),
    ]
    sleeps = []
    scan.wait_for_scan(session, "s1", API, sleep=sleeps.append)
    assert len(sleeps) == 2
    assert session.get.call_args.args[0] == f"{API}/workspaces/scanStatus/s1"


def test_wait_for_scan_failed():
    session = MagicMock()
    session.get.return_value = response({"status": "Failed"})
    with pytest.raises(RuntimeError):
        scan.wait_for_scan(session, "s1", API, sleep=lambda _: None)


def test_wait_for_scan_timeout():
    session = MagicMock()
    session.get.return_value = response({"status": "Running"})
    with pytest.raises(TimeoutError):
        scan.wait_for_scan(session, "s1", API, attempts=3, sleep=lambda _: None)


def test_scan_workspaces_merges_batches():
    session = MagicMock()
    session.post.side_effect = [response({"id": "a"}), response({"id": "b"})]
    session.get.side_effect = [
        response({"status": "Succeeded"}),
        response({"workspaces": [{"name": "w1"}]}),
        response({"status": "Succeeded"}),
        response({"workspaces": [{"name": "w2"}]}),
    ]
    ids = [str(i) for i in range(101)]
    result = scan.scan_workspaces(session, ids, API, sleep=lambda _: None)
    assert [w["name"] for w in result["workspaces"]] == ["w1", "w2"]
    assert len(session.post.call_args_list[0].kwargs["json"]["workspaces"]) == 100


def test_summarize():
    result = {
        "workspaces": [
            {
                "name": "w1",
                "Lakehouse": [{}, {}],
                "Notebook": [{}],
                "users": [{"emailAddress": "a@x", "groupUserAccessRight": "Admin"}],
            }
        ]
    }
    summary = scan.summarize(result)
    assert summary["items"] == {"Lakehouse": 2, "Notebook": 1}
    assert summary["principals"] == {"a@x": [("w1", "Admin")]}


def test_start_job_returns_location():
    session = MagicMock()
    session.post.return_value = response(headers={"Location": "loc"})
    assert run_item.start_job(session, "w", "i", "Pipeline") == "loc"
    assert session.post.call_args.args[0].endswith("/workspaces/w/items/i/jobs/instances")


def test_wait_for_job_until_terminal():
    session = MagicMock()
    session.get.side_effect = [response({"status": "InProgress"}), response({"status": "Completed"})]
    body = run_item.wait_for_job(session, "loc", sleep=lambda _: None)
    assert body["status"] == "Completed"


def test_find_item_missing():
    session = MagicMock()
    session.get.return_value = response({"value": []})
    with pytest.raises(LookupError):
        run_item.find_item(session, "w", "x", "Notebook")


def test_find_item_follows_continuation_token():
    session = MagicMock()
    session.get.side_effect = [
        response({"value": [{"displayName": "a", "id": "1"}], "continuationToken": "t1"}),
        response({"value": [{"displayName": "b", "id": "2"}]}),
    ]
    assert run_item.find_item(session, "w", "b", "Notebook") == "2"
    assert session.get.call_args_list[1].kwargs["params"]["continuationToken"] == "t1"


def test_find_workspace_follows_continuation_token():
    session = MagicMock()
    session.get.side_effect = [
        response({"value": [{"displayName": "a", "id": "1"}], "continuationToken": "t1"}),
        response({"value": [{"displayName": "b", "id": "2"}]}),
    ]
    assert run_item.find_workspace(session, "b") == "2"


def test_split_batches_on_go_lines():
    import seed_env

    script = "SELECT 1;\nGO\n\nSELECT 2;\ngo\n"
    assert seed_env.split_batches(script) == ["SELECT 1;", "SELECT 2;"]


def test_apply_sql_files_runs_batches_in_file_order(tmp_path):
    import seed_env

    (tmp_path / "01_b.sql").write_text("B1\nGO\nB2")
    (tmp_path / "00_a.sql").write_text("A1")
    (tmp_path / "gen_grants.py").write_text("x")
    connection = MagicMock()
    applied = seed_env.apply_sql_files(connection, tmp_path)
    assert applied == ["00_a.sql", "01_b.sql"]
    executed = [call.args[0] for call in connection.cursor.return_value.execute.call_args_list]
    assert executed == ["A1", "B1", "B2"]


def test_run_pipeline_retries_on_spark_busy(monkeypatch):
    import seed_env

    monkeypatch.setattr(seed_env.run_item, "find_item", lambda *args: "item")
    monkeypatch.setattr(seed_env.run_item, "start_job", lambda *args: "loc")
    results = iter([{"status": "Failed", "failureReason": "HTTP 430"}, {"status": "Completed"}])
    monkeypatch.setattr(seed_env.run_item, "wait_for_job", lambda *args, **kwargs: next(results))
    sleeps = []
    result = seed_env.run_pipeline_with_retry(MagicMock(), "ws", "pl_daily", sleep=sleeps.append)
    assert result["status"] == "Completed"
    assert sleeps == [seed_env.SPARK_RETRY_WAIT_SECONDS]


def test_run_pipeline_gives_up_after_three_busy_attempts(monkeypatch):
    import seed_env

    monkeypatch.setattr(seed_env.run_item, "find_item", lambda *args: "item")
    monkeypatch.setattr(seed_env.run_item, "start_job", lambda *args: "loc")
    monkeypatch.setattr(
        seed_env.run_item, "wait_for_job", lambda *args, **kwargs: {"status": "Failed", "failureReason": "HTTP 430"}
    )
    with pytest.raises(RuntimeError):
        seed_env.run_pipeline_with_retry(MagicMock(), "ws", "pl_daily", sleep=lambda _: None)


def test_run_pipeline_does_not_retry_other_failures(monkeypatch):
    import seed_env

    monkeypatch.setattr(seed_env.run_item, "find_item", lambda *args: "item")
    monkeypatch.setattr(seed_env.run_item, "start_job", lambda *args: "loc")
    calls = []

    def wait(*args, **kwargs):
        calls.append(1)
        return {"status": "Failed", "failureReason": "boom"}

    monkeypatch.setattr(seed_env.run_item, "wait_for_job", wait)
    with pytest.raises(RuntimeError):
        seed_env.run_pipeline_with_retry(MagicMock(), "ws", "pl_daily", sleep=lambda _: None)
    assert len(calls) == 1


def test_is_spark_busy_matches_retriable_marker():
    import seed_env

    assert seed_env.is_spark_busy("[Retriable:true] getToken failed")
    assert not seed_env.is_spark_busy("boom")


def test_refreshing_session_renews_expiring_token(monkeypatch):
    import time

    import fabric_auth

    credential = MagicMock()
    credential.get_token.side_effect = [
        MagicMock(token="a", expires_on=time.time() + 10),
        MagicMock(token="b", expires_on=time.time() + 3600),
    ]
    session = fabric_auth.build_session("scope", credential)
    monkeypatch.setattr(fabric_auth.requests.Session, "request", lambda self, *args, **kwargs: None)
    session.request("GET", "u")
    session.request("GET", "u")
    session.request("GET", "u")
    assert session.headers["Authorization"] == "Bearer b"
    assert credential.get_token.call_count == 2


def test_seed_gets_the_power_bi_token_before_the_long_load(monkeypatch):
    import seed_env

    events = []
    credential = MagicMock()
    credential.get_token.side_effect = lambda scope: events.append(scope) or MagicMock(token="t", expires_on=float("inf"))
    monkeypatch.setattr(seed_env, "AzureCliCredential", lambda: credential)
    monkeypatch.setattr(seed_env, "warehouse_server", lambda *args: "server")
    monkeypatch.setattr(seed_env, "connect", lambda *args: MagicMock())
    monkeypatch.setattr(seed_env, "load_warehouse", lambda *args: events.append("load"))
    monkeypatch.setattr(seed_env, "refresh_semantic_model", lambda session, *args: events.append(("refresh", session.scope)))
    seed_env.seed("ws", "data", "sql")
    assert events == [seed_env.POWERBI_SCOPE, "load", ("refresh", seed_env.POWERBI_SCOPE)]


def test_run_pipeline_tolerates_security_sync_failure(monkeypatch):
    import seed_env

    monkeypatch.setattr(seed_env.run_item, "find_item", lambda *args: "item")
    monkeypatch.setattr(seed_env.run_item, "start_job", lambda *args: "loc")
    failed = {"status": "Failed", "failureReason": {"message": "Operation on target security_sync failed: x"}}
    monkeypatch.setattr(seed_env.run_item, "wait_for_job", lambda *args, **kwargs: failed)
    assert seed_env.run_pipeline_with_retry(MagicMock(), "ws", "pl_daily", sleep=lambda _: None) is failed


def test_gold_row_count_is_zero_when_table_missing():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = RuntimeError("Invalid object name")
    assert seed_env.gold_row_count(connection) == 0


def test_gold_row_count_reads_count():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.fetchone.return_value = (50000,)
    assert seed_env.gold_row_count(connection) == 50000


def test_existence_query_for_schema_and_table():
    import seed_env

    assert seed_env.existence_query("CREATE SCHEMA [app];") == "SELECT SCHEMA_ID(N'app')"
    assert seed_env.existence_query("CREATE TABLE [app].[audit_log]\n(") == "SELECT OBJECT_ID(N'app.audit_log')"
    assert seed_env.existence_query("CREATE VIEW app.v_x AS SELECT 1") == "SELECT OBJECT_ID(N'app.v_x')"


def test_apply_sqldb_project_creates_only_missing_objects_in_folder_order():
    import seed_env

    project = Path(__file__).resolve().parents[2] / "workspace" / "sqldb_app.SQLDatabase"
    connection = MagicMock()
    cursor = connection.cursor.return_value
    cursor.fetchone.side_effect = [(5,), (None,), (None,), (None,)]
    created = seed_env.apply_sqldb_project(connection, project)
    assert created == ["access_request.sql", "audit_log.sql", "v_approved_usergroups.sql"]


def write_csvs(folder, **files):
    for name, text in files.items():
        (folder / f"{name}.csv").write_text(text)
    return folder


def test_data_hash_changes_with_csv_content_and_ignores_other_files(tmp_path):
    import seed_env

    write_csvs(tmp_path, a="1", b="2")
    first = seed_env.data_hash(tmp_path)
    (tmp_path / "notes.txt").write_text("x")
    assert seed_env.data_hash(tmp_path) == first
    write_csvs(tmp_path, b="3")
    assert seed_env.data_hash(tmp_path) != first
    assert len(first) == 64


def test_stored_data_hash_is_none_when_state_table_missing():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = RuntimeError("Invalid object name 'sec.seed_state'")
    assert seed_env.stored_data_hash(connection) is None


def test_stored_data_hash_raises_other_errors():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = RuntimeError("Login failed")
    with pytest.raises(RuntimeError):
        seed_env.stored_data_hash(connection)


def test_store_data_hash_replaces_the_row():
    import seed_env

    connection = MagicMock()
    seed_env.store_data_hash(connection, "a" * 64)
    executed = [call.args[0] for call in connection.cursor.return_value.execute.call_args_list]
    assert "sec.seed_state" in executed[0] and "CREATE TABLE" in executed[0]
    assert executed[1] == "DELETE FROM sec.seed_state"
    assert executed[2] == f"INSERT INTO sec.seed_state (data_hash) VALUES ('{'a' * 64}')"


def test_store_data_hash_rejects_non_hex_value():
    import seed_env

    with pytest.raises(ValueError):
        seed_env.store_data_hash(MagicMock(), "x'; DROP TABLE dbo.sales; --")


def reload_ok(calls, complete=True):
    def reload_gold():
        calls.append("reload")
        return complete

    return reload_gold


def seeded_warehouse(monkeypatch, stored, gold_rows):
    import seed_env

    calls = []
    monkeypatch.setattr(seed_env, "stored_data_hash", lambda connection: stored)
    monkeypatch.setattr(seed_env, "gold_row_count", lambda connection: gold_rows)
    monkeypatch.setattr(seed_env, "apply_sql_files", lambda connection, sql_dir: calls.append("sql"))
    monkeypatch.setattr(seed_env, "store_data_hash", lambda connection, value: calls.append(("store", value)))
    return seed_env, calls


def test_load_warehouse_reloads_gold_when_csv_changed(monkeypatch, tmp_path):
    seed_env, calls = seeded_warehouse(monkeypatch, stored="old", gold_rows=50000)
    write_csvs(tmp_path, sales="new")
    reloaded = seed_env.load_warehouse(MagicMock(), reload_ok(calls), tmp_path, tmp_path)
    assert reloaded is True
    assert calls == ["reload", "sql", ("store", seed_env.data_hash(tmp_path))]


def test_load_warehouse_skips_reload_when_csv_unchanged(monkeypatch, tmp_path):
    import seed_env

    write_csvs(tmp_path, sales="same")
    seed_env, calls = seeded_warehouse(monkeypatch, stored=seed_env.data_hash(tmp_path), gold_rows=50000)
    reloaded = seed_env.load_warehouse(MagicMock(), reload_ok(calls), tmp_path, tmp_path)
    assert reloaded is False
    assert calls == ["sql"]


def test_load_warehouse_reloads_when_gold_is_empty(monkeypatch, tmp_path):
    import seed_env

    write_csvs(tmp_path, sales="same")
    seed_env, calls = seeded_warehouse(monkeypatch, stored=seed_env.data_hash(tmp_path), gold_rows=0)
    assert seed_env.load_warehouse(MagicMock(), reload_ok(calls), tmp_path, tmp_path) is True
    assert calls[0] == "reload"


def test_load_warehouse_keeps_old_hash_when_sql_fails(monkeypatch, tmp_path):
    seed_env, calls = seeded_warehouse(monkeypatch, stored=None, gold_rows=0)
    write_csvs(tmp_path, sales="new")

    def failing_sql(connection, sql_dir):
        raise RuntimeError("CTAS failed")

    monkeypatch.setattr(seed_env, "apply_sql_files", failing_sql)
    with pytest.raises(RuntimeError):
        seed_env.load_warehouse(MagicMock(), reload_ok(calls), tmp_path, tmp_path)
    assert calls == ["reload"]


def test_load_warehouse_skip_pipeline_never_reloads(monkeypatch, tmp_path):
    seed_env, calls = seeded_warehouse(monkeypatch, stored=None, gold_rows=0)
    write_csvs(tmp_path, sales="new")
    assert seed_env.load_warehouse(MagicMock(), reload_ok(calls), tmp_path, tmp_path, skip_pipeline=True) is False
    assert calls == ["sql"]


def test_load_warehouse_keeps_old_hash_when_a_pipeline_step_was_tolerated(monkeypatch, tmp_path):
    seed_env, calls = seeded_warehouse(monkeypatch, stored="old", gold_rows=50000)
    write_csvs(tmp_path, sales="new")
    assert seed_env.load_warehouse(MagicMock(), reload_ok(calls, complete=False), tmp_path, tmp_path) is True
    assert calls == ["reload", "sql"]


SPARK_BUSY_MESSAGE = (
    "[TooManyRequestsForCapacity] HTTP Response code 430: This Spark job can't be run because you have hit "
    "a Spark compute or API rate limit."
)


@pytest.mark.parametrize(
    "reason",
    [
        SPARK_BUSY_MESSAGE,
        "TooManyRequestsForCapacity",
        "HTTP 430",
        "Status code: 430",
        {"errorCode": "430", "message": "busy"},
        {"statusCode": 430},
    ],
)
def test_is_spark_busy_reads_the_status_code(reason):
    import seed_env

    assert seed_env.is_spark_busy(reason)


@pytest.mark.parametrize(
    "reason",
    [
        "order 430 has no customer",
        "Read 4300 rows, wrote 430 rows",
        "Activity 8f430c1a-0430-4430-9430-430430430430 failed",
        "HTTP 4301",
        {"errorCode": "2430", "message": "loaded 430 files"},
        None,
    ],
)
def test_is_spark_busy_ignores_430_in_other_text(reason):
    import seed_env

    assert not seed_env.is_spark_busy(reason)


MISSING_GOLD = (
    "Driver Error: Base table or view not found; DDBC Error: "
    "[Microsoft][SQL Server]Invalid object name 'lh_gold.dbo.sales'."
)


def test_gold_row_count_is_zero_on_a_fresh_warehouse():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = RuntimeError(MISSING_GOLD)
    assert seed_env.gold_row_count(connection) == 0


def test_gold_row_count_is_zero_for_an_empty_table():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.fetchone.return_value = (0,)
    assert seed_env.gold_row_count(connection) == 0


@pytest.mark.parametrize("message", ["Login timeout expired", "The SELECT permission was denied on the object 'sales'", "Communication link failure"])
def test_gold_row_count_raises_every_other_error(message):
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = RuntimeError(message)
    with pytest.raises(RuntimeError, match=message[:12]):
        seed_env.gold_row_count(connection)


def test_gold_row_count_raises_when_the_fetch_fails():
    import seed_env

    connection = MagicMock()
    connection.cursor.return_value.fetchone.side_effect = RuntimeError("Communication link failure")
    with pytest.raises(RuntimeError):
        seed_env.gold_row_count(connection)


SQLDB_PROJECT = Path(__file__).resolve().parents[2] / "workspace" / "sqldb_app.SQLDatabase"
ACCESS_REQUEST_ROWS = [
    ("request_id", "int", 4, 10, 0, False),
    ("upn", "nvarchar", 512, 0, 0, False),
    ("user_group", "nvarchar", 256, 0, 0, False),
    ("requested_at", "datetime2", 6, 19, 0, False),
    ("status", "nvarchar", 32, 0, 0, False),
    ("approver_upn", "nvarchar", 512, 0, 0, True),
]
AUDIT_LOG_ROWS = [
    ("audit_id", "bigint", 8, 19, 0, False),
    ("request_id", "int", 4, 10, 0, False),
    ("action", "nvarchar", 64, 0, 0, False),
    ("actor_upn", "nvarchar", 512, 0, 0, False),
    ("old_status", "nvarchar", 32, 0, 0, True),
    ("new_status", "nvarchar", 32, 0, 0, True),
    ("logged_at", "datetime2", 6, 19, 0, False),
]
VIEW_ROWS = [
    ("upn", "nvarchar", 512, 0, 0, False),
    ("Usergroup", "nvarchar", 256, 0, 0, False),
    ("requested_at", "datetime2", 6, 19, 0, False),
    ("approver_upn", "nvarchar", 512, 0, 0, True),
]


class FakeSqlDatabase:
    def __init__(self, objects):
        self.objects = objects
        self.ddl = []
        self.result = []

    def cursor(self):
        return self

    def execute(self, sql):
        if sql.lstrip().upper().startswith("CREATE"):
            self.ddl.append(sql)
            return
        name = re.search(r"N'([^']+)'", sql).group(1)
        rows = self.objects.get(name)
        self.result = [(1 if name in self.objects else None,)] if "sys.columns" not in sql else rows

    def fetchone(self):
        return self.result[0]

    def fetchall(self):
        return self.result


def seeded_sqldb(**changes):
    objects = {
        "app": None,
        "app.access_request": ACCESS_REQUEST_ROWS,
        "app.audit_log": AUDIT_LOG_ROWS,
        "app.v_approved_usergroups": VIEW_ROWS,
    }
    return FakeSqlDatabase({**objects, **{f"app.{name}": rows for name, rows in changes.items()}})


def test_sqldb_seeded_from_the_same_files_has_no_drift():
    import seed_env

    database = seeded_sqldb()
    assert seed_env.apply_sqldb_project(database, SQLDB_PROJECT) == []
    assert database.ddl == []


def test_sqldb_creates_all_objects_in_an_empty_database():
    import seed_env

    database = FakeSqlDatabase({})
    created = seed_env.apply_sqldb_project(database, SQLDB_PROJECT)
    assert created == ["app.sql", "access_request.sql", "audit_log.sql", "v_approved_usergroups.sql"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"access_request": ACCESS_REQUEST_ROWS[:-1]}, r"app\.access_request: column approver_upn is missing in the database"),
        ({"access_request": ACCESS_REQUEST_ROWS + [("note", "int", 4, 10, 0, True)]}, r"app\.access_request: column note is not in the project"),
        (
            {"access_request": [ACCESS_REQUEST_ROWS[0], ("upn", "nvarchar", 256, 0, 0, False), *ACCESS_REQUEST_ROWS[2:]]},
            r"app\.access_request: column upn is nvarchar\(128\) not null, the project has nvarchar\(256\) not null",
        ),
        (
            {"audit_log": [*AUDIT_LOG_ROWS[:-1], ("logged_at", "datetime2", 6, 19, 0, True)]},
            r"app\.audit_log: column logged_at is datetime2\(0\) null",
        ),
        ({"v_approved_usergroups": VIEW_ROWS[:-1]}, r"app\.v_approved_usergroups: column approver_upn is missing"),
    ],
)
def test_sqldb_drift_fails_before_any_ddl(changes, message):
    import seed_env

    database = seeded_sqldb(**changes)
    del database.objects["app"]
    with pytest.raises(RuntimeError, match=message):
        seed_env.apply_sqldb_project(database, SQLDB_PROJECT)
    assert database.ddl == []


def test_sqldb_drift_ignores_column_order_and_letter_case():
    import seed_env

    rows = [(name.upper(), *rest) for name, *rest in reversed(ACCESS_REQUEST_ROWS)]
    assert seed_env.apply_sqldb_project(seeded_sqldb(access_request=rows), SQLDB_PROJECT) == []


@pytest.mark.parametrize(
    ("declared", "row"),
    [
        ("NVARCHAR(MAX)", ("nvarchar", -1, 0, 0)),
        ("varchar (20)", ("varchar", 20, 0, 0)),
        ("DECIMAL(18, 2)", ("decimal", 9, 18, 2)),
        ("decimal(10)", ("decimal", 9, 10, 0)),
        ("DATETIME2", ("datetime2", 8, 27, 7)),
        ("[uniqueidentifier]", ("uniqueidentifier", 16, 0, 0)),
        ("BIT", ("bit", 1, 1, 0)),
        ("FLOAT(53)", ("float", 8, 53, 0)),
        ("INTEGER", ("int", 4, 10, 0)),
        ("DATE", ("date", 3, 10, 0)),
    ],
)
def test_declared_and_catalog_types_are_compared_in_one_form(declared, row):
    import sqldb_schema

    columns = sqldb_schema.project_columns(f"CREATE TABLE app.t ([c] {declared} NOT NULL, CONSTRAINT [PK] PRIMARY KEY ([c]));")
    assert columns == {"c": f"{sqldb_schema.catalog_type(*row)} not null"}


def test_identity_and_inline_primary_key_columns_are_not_null():
    import sqldb_schema

    columns = sqldb_schema.project_columns("CREATE TABLE app.t (a INT IDENTITY(1, 1), b INT PRIMARY KEY, c INT, d INT NULL)")
    assert columns == {"a": "int not null", "b": "int not null", "c": "int null", "d": "int null"}
