import json
import py_compile
import re
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"
NEW_ITEMS = [
    "nb_06_ml_forecast.Notebook",
    "cj_landing_copy.CopyJob",
    "sqldb_app.SQLDatabase",
    "udf_access_request.UserDataFunction",
    "da_sales.DataAgent",
]
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NOTEBOOK_HEADER = "# Fabric notebook source"


def item_folders():
    return sorted(path for path in WORKSPACE.iterdir() if path.is_dir() and "." in path.name)


def files_of(folder, suffix):
    return [path for path in folder.rglob("*") if path.is_file() and path.suffix == suffix]


def platform_of(folder):
    return json.loads((folder / ".platform").read_text())


@pytest.mark.parametrize("name", NEW_ITEMS)
def test_new_item_exists(name):
    assert (WORKSPACE / name / ".platform").is_file()


@pytest.mark.parametrize("folder", item_folders(), ids=lambda path: path.name)
def test_platform_type_matches_folder(folder):
    platform = platform_of(folder)
    display_name, item_type = folder.name.rsplit(".", 1)
    assert platform["metadata"]["type"] == item_type
    assert platform["metadata"]["displayName"] == display_name
    assert UUID.match(platform["config"]["logicalId"])


def test_logical_ids_unique():
    ids = [platform_of(folder)["config"]["logicalId"] for folder in item_folders()]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("name", NEW_ITEMS)
def test_json_files_parse(name):
    for path in files_of(WORKSPACE / name, ".json"):
        json.loads(path.read_text())


@pytest.mark.parametrize("name", NEW_ITEMS)
def test_python_files_compile(name, tmp_path):
    for path in files_of(WORKSPACE / name, ".py"):
        py_compile.compile(str(path), doraise=True, cfile=str(tmp_path / "out.pyc"))


def test_airflow_dags_compile(tmp_path):
    for path in (WORKSPACE / "airflow" / "dags").glob("*.py"):
        py_compile.compile(str(path), doraise=True, cfile=str(tmp_path / "out.pyc"))


def test_new_notebook_has_fabric_header():
    content = (WORKSPACE / "nb_06_ml_forecast.Notebook" / "notebook-content.py").read_text()
    assert content.startswith(NOTEBOOK_HEADER)


def test_all_notebooks_have_fabric_header():
    for folder in item_folders():
        if folder.suffix == ".Notebook":
            assert (folder / "notebook-content.py").read_text().startswith(NOTEBOOK_HEADER)


def test_copy_job_reloads_one_file_into_its_table():
    activity = json.loads((WORKSPACE / "cj_landing_copy.CopyJob" / "copyjob-content.json").read_text())["activities"][0]["properties"]
    assert activity["source"]["storeSettings"]["wildcardFileName"] == "sales.csv"
    assert activity["destination"]["writeBehavior"] == "Overwrite"
    assert activity["destination"]["datasetSettings"]["table"] == "landing_sales"


def test_scan_output_is_ignored_by_git():
    assert "ops/out/" in (WORKSPACE.parent / ".gitignore").read_text().splitlines()
