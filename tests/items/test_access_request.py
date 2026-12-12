import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

ITEM = Path(__file__).resolve().parents[2] / "workspace" / "udf_access_request.UserDataFunction"
CONTEXT = SimpleNamespace(executing_user={"PreferredUsername": "user@lab.test"})


class UserThrownError(Exception):
    pass


def keep_function(**_):
    return lambda function: function


@pytest.fixture
def app(monkeypatch):
    functions = ModuleType("fabric.functions")
    functions.UserThrownError = UserThrownError
    functions.FabricSqlConnection = functions.UserDataFunctionContext = object
    functions.UserDataFunctions = lambda: SimpleNamespace(connection=keep_function, context=keep_function, function=keep_function)
    package = ModuleType("fabric")
    package.functions = functions
    monkeypatch.setitem(sys.modules, "fabric", package)
    monkeypatch.setitem(sys.modules, "fabric.functions", functions)
    spec = importlib.util.spec_from_file_location("access_request_app", ITEM / "function_app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source(first_row, error=None):
    data_source = MagicMock()
    cursor = data_source.connect.return_value.cursor.return_value
    cursor.fetchone.return_value = (first_row,)
    cursor.execute.side_effect = error
    return data_source, data_source.connect.return_value


def test_known_group_creates_a_pending_request(app):
    warehouse, warehouse_connection = source(2)
    database, database_connection = source(7)
    result = app.request_access(database, warehouse, CONTEXT, "g-viewers")
    assert result == {"request_id": 7, "upn": "user@lab.test", "user_group": "g-viewers", "status": "pending"}
    database_connection.commit.assert_called_once()
    warehouse_connection.close.assert_called_once()
    database_connection.close.assert_called_once()


def test_unknown_group_is_rejected_without_a_write(app):
    warehouse, warehouse_connection = source(0)
    database, _ = source(7)
    with pytest.raises(UserThrownError):
        app.request_access(database, warehouse, CONTEXT, "g-made-up")
    database.connect.assert_not_called()
    warehouse_connection.close.assert_called_once()


def test_connection_is_closed_and_nothing_committed_when_the_insert_fails(app):
    warehouse, _ = source(1)
    database, connection = source(7, RuntimeError("insert failed"))
    with pytest.raises(RuntimeError):
        app.request_access(database, warehouse, CONTEXT, "g-viewers")
    connection.commit.assert_not_called()
    connection.close.assert_called_once()


def test_definition_connects_every_alias_used_in_the_code():
    definition = json.loads((ITEM / "definition.json").read_text(encoding="utf-8"))
    code = (ITEM / "function_app.py").read_text(encoding="utf-8")
    assert {entry["alias"] for entry in definition["connectedDataSources"]} == {"sqlapp", "whgold"}
    assert all(f'alias="{entry["alias"]}"' in code for entry in definition["connectedDataSources"])
