import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_sql_assertions as runner


class FakeCursor:
    def __init__(self, results_by_sql):
        self.results_by_sql = results_by_sql
        self.executed = []
        self.pending = []

    def execute(self, sql):
        self.executed.append(sql)
        outcome = self.results_by_sql.get(sql, [])
        if isinstance(outcome, Exception):
            raise outcome
        self.pending = list(outcome)

    @property
    def description(self):
        return [(name,) for name in self.pending[0][0]] if self.pending and self.pending[0][0] else None

    def fetchall(self):
        return self.pending[0][1]

    def nextset(self):
        self.pending = self.pending[1:]
        return bool(self.pending)


def fake_connection(cursor):
    connection = MagicMock()
    connection.cursor.return_value = cursor
    return connection


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_split_batches_on_go_lines_only():
    sql = "CREATE SCHEMA a;\nGO\nSELECT 'GO' AS going;\n  go  \n\nGO\n"
    assert runner.split_batches(sql) == ["CREATE SCHEMA a;", "SELECT 'GO' AS going;"]


def test_token_struct_is_length_prefixed_utf16():
    credential = MagicMock()
    credential.get_token.return_value = SimpleNamespace(token="abc")
    packed = runner.token_struct(credential)
    credential.get_token.assert_called_once_with("https://database.windows.net/.default")
    assert struct.unpack("<I", packed[:4])[0] == 6
    assert packed[4:].decode("utf-16-le") == "abc"


@pytest.mark.parametrize(
    ("server", "expected"),
    [("x.datawarehouse.fabric.microsoft.com", "Server=x.datawarehouse.fabric.microsoft.com,1433;"),
     ("x.database.fabric.microsoft.com,1433", "Server=x.database.fabric.microsoft.com,1433;")],
)
def test_connection_string_adds_default_port_once(server, expected):
    assert runner.connection_string(server, "wh_gold").startswith(expected)


def test_rows_of_every_result_set_are_collected():
    cursor = FakeCursor({"q": [(["a"], [(1,)]), (None, []), (["b", "c"], [(2, 3)]), (["d"], [])]})
    cursor.execute("q")
    assert runner.failing_result_sets(cursor) == [(["a"], [(1,)]), (["b", "c"], [(2, 3)])]


@pytest.mark.parametrize("batches", [["two"], ["bad", "ok"]])
def test_failure_rows_before_an_empty_result_set_fail_the_assertion(batches):
    cursor = FakeCursor({"two": [(["x"], [("sales",)]), (["y"], [])], "bad": [(["x"], [("sales",)])], "ok": [(["y"], [])]})
    result = runner.run_assertion(cursor, runner.Assertion("a", batches))
    assert not result.passed
    assert runner.describe_failure(result) == "1 unexpected row(s); columns: x\nsales"


def test_run_assertion_pass_fail_error():
    cursor = FakeCursor({"ok": [(["x"], [])], "bad": [(["table_name"], [("sales",)])], "boom": RuntimeError("Invalid object")})
    passed = runner.run_assertion(cursor, runner.Assertion("ok", ["ok"]))
    failed = runner.run_assertion(cursor, runner.Assertion("bad", ["bad"]))
    errored = runner.run_assertion(cursor, runner.Assertion("boom", ["boom"]))
    assert passed.passed and not failed.passed and not errored.passed
    assert failed.rows == [("sales",)]
    assert errored.error == "RuntimeError: Invalid object"


def test_main_runs_setup_then_assertions_and_writes_junit(tmp_path):
    setup = write(tmp_path / "setup.sql", "CREATE PROC p AS SELECT 1;\nGO\nSELECT 2;")
    folder = tmp_path / "checks"
    folder.mkdir()
    write(folder / "a_pass.sql", "SELECT 1 WHERE 1 = 0;")
    write(folder / "b_fail.sql", "SELECT 'sales' AS table_name;")
    cursor = FakeCursor({"SELECT 'sales' AS table_name;": [(["table_name"], [("sales",)])]})
    connection = fake_connection(cursor)
    junit = tmp_path / "out" / "junit.xml"

    code = runner.main(
        ["--server", "s", "--database", "d", "--setup", str(setup), "--assertions", str(folder),
         "--suite", "warehouse", "--junit", str(junit)],
        connect_fn=lambda server, database: connection,
    )

    assert code == 1
    assert cursor.executed[:2] == ["CREATE PROC p AS SELECT 1;", "SELECT 2;"]
    connection.close.assert_called_once()
    suite = ET.parse(junit).getroot().find("testsuite")
    assert (suite.get("name"), suite.get("tests"), suite.get("failures"), suite.get("errors")) == ("warehouse", "2", "1", "0")
    cases = {case.get("name"): case for case in suite.findall("testcase")}
    assert cases["a_pass"].find("failure") is None
    assert "sales" in cases["b_fail"].find("failure").text


def test_main_returns_zero_when_all_pass(tmp_path):
    write(tmp_path / "ok.sql", "SELECT 1 WHERE 1 = 0;")
    connection = fake_connection(FakeCursor({}))
    assert runner.main(["--server", "s", "--database", "d", "--assertions", str(tmp_path)],
                       connect_fn=lambda *_: connection) == 0


def test_main_closes_connection_when_setup_fails(tmp_path):
    setup = write(tmp_path / "setup.sql", "BROKEN")
    write(tmp_path / "ok.sql", "SELECT 1;")
    connection = fake_connection(FakeCursor({"BROKEN": RuntimeError("syntax")}))
    with pytest.raises(RuntimeError):
        runner.main(["--server", "s", "--database", "d", "--setup", str(setup), "--assertions", str(tmp_path / "ok.sql")],
                    connect_fn=lambda *_: connection)
    connection.close.assert_called_once()


@pytest.mark.parametrize("folder", ["warehouse", "sqldb"])
def test_dry_run_over_repo_assertions_never_connects(folder, tmp_path):
    def refuse(*_):
        raise AssertionError("dry run must not connect")

    junit = tmp_path / "junit.xml"
    args = ["--dry-run", "--assertions", str(HERE / folder), "--junit", str(junit)]
    if folder == "sqldb":
        args = ["--dry-run", "--setup", str(HERE / "sqldb" / "test_app.sql"),
                "--assertions", str(HERE / "sqldb" / "run_tests.sql"), "--junit", str(junit)]
    assert runner.main(args, connect_fn=refuse) == 0
    suite = ET.parse(junit).getroot().find("testsuite")
    assert int(suite.get("tests")) == int(suite.get("skipped")) >= 1


def test_dry_run_rejects_empty_assertion_set(tmp_path):
    assert runner.main(["--dry-run", "--assertions", str(tmp_path)]) == 2


def test_live_run_requires_server_and_database(tmp_path):
    with pytest.raises(SystemExit):
        runner.main(["--assertions", str(tmp_path)])


@pytest.mark.parametrize("path", sorted((HERE / "warehouse").glob("*.sql")), ids=lambda path: path.name)
def test_warehouse_assertions_are_single_read_only_batches(path):
    batches = runner.split_batches(path.read_text(encoding="utf-8"))
    assert len(batches) == 1
    upper = batches[0].upper()
    for keyword in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE ", "MERGE "):
        assert keyword not in upper, keyword


def test_sqldb_setup_defines_tests_and_runner():
    batches = runner.split_batches((HERE / "sqldb" / "test_app.sql").read_text(encoding="utf-8"))
    procedures = [batch.split()[4] for batch in batches if batch.startswith("CREATE OR ALTER PROCEDURE")]
    assert "test_app.run_all" in procedures
    assert sum(name.startswith("test_app.test_") for name in procedures) >= 4
