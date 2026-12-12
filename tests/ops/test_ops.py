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
    url = upload_landing.landing_url("ws-novademo-dev", "lh_bronze", "sales.csv")
    assert url == (
        "https://onelake.dfs.fabric.microsoft.com/ws-novademo-dev/"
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
        seed_env.run_item, "wait_for_job", lambda *args, **kwargs: {"status": "Failed", "failureReason": "430"}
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
