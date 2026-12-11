import ast
import json
import py_compile
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT / "workspace"
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ITEM_PARTS = {
    "nb_07_api_fx_rates.Notebook": ["notebook-content.py"],
    "nb_07_api_weather_load.Notebook": ["notebook-content.py"],
    "nb_08_api_fabric_admin.Notebook": ["notebook-content.py"],
    "pl_api_weather.DataPipeline": ["pipeline-content.json"],
    "es_orders_rt.Eventstream": ["eventstream.json", "eventstreamProperties.json"],
    "kqldash_ops.KQLDashboard": ["RealTimeDashboard.json"],
    "act_orders_spike.Reflex": ["ReflexEntities.json"],
    "af_orchestration.ApacheAirflowJob": ["apacheairflowjob-content.json", "dags/dag_pl_daily_then_dbt.py"],
}
NOTEBOOK_HEADER = "# Fabric notebook source"
EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
SECRET_PATTERNS = re.compile(r"SharedAccessKey=|client_secret\s*[:=]\s*['\"][^'\"{]|AccountKey=|Bearer ey", re.IGNORECASE)


def load(relative):
    return json.loads((WORKSPACE / relative).read_text(encoding="utf-8"))


def logical_id(folder):
    return load(f"{folder}/.platform")["config"]["logicalId"]


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


@pytest.mark.parametrize("folder", ITEM_PARTS)
def test_item_has_platform_and_parts(folder):
    platform = load(f"{folder}/.platform")
    name, item_type = folder.rsplit(".", 1)
    assert platform["metadata"] == {"type": item_type, "displayName": name}
    assert UUID.match(platform["config"]["logicalId"])
    for part in ITEM_PARTS[folder]:
        assert (WORKSPACE / folder / part).is_file(), part


@pytest.mark.parametrize("folder", ITEM_PARTS)
def test_item_files_parse_and_hold_no_secrets(folder, tmp_path):
    for path in (WORKSPACE / folder).rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        assert not SECRET_PATTERNS.search(text), path
        assert set(EMAIL.findall(text)) <= {"example.com"}, path
        if path.suffix == ".json" or path.name == ".platform":
            json.loads(text)
        if path.suffix == ".py":
            py_compile.compile(str(path), doraise=True, cfile=str(tmp_path / "out.pyc"))


@pytest.mark.parametrize("folder", [name for name in ITEM_PARTS if name.endswith(".Notebook")])
def test_notebooks_have_header_and_parameters_cell(folder):
    text = (WORKSPACE / folder / "notebook-content.py").read_text(encoding="utf-8")
    assert text.startswith(NOTEBOOK_HEADER)
    assert "# PARAMETERS CELL ********************" in text
    assert "lh_bronze" in text


def test_pipeline_references_notebook_and_library_variable():
    pipeline = load("pl_api_weather.DataPipeline/pipeline-content.json")["properties"]
    activities = {activity["name"]: activity for activity in pipeline["activities"]}
    copy = activities["for_each_city"]["typeProperties"]["activities"][0]
    assert copy["type"] == "Copy"
    assert copy["typeProperties"]["source"]["type"] == "RestSource"
    assert copy["typeProperties"]["source"]["datasetSettings"]["externalReferences"]["connection"]
    sink = copy["typeProperties"]["sink"]["datasetSettings"]
    assert sink["linkedService"]["properties"]["typeProperties"]["rootFolder"] == "Files"
    notebook = activities["weather_to_table"]["typeProperties"]
    assert notebook["notebookId"] == logical_id("nb_07_api_weather_load.Notebook")
    assert pipeline["libraryVariables"]["environment"]["libraryName"] == "vl_settings"
    variables = {variable["name"] for variable in load("vl_settings.VariableLibrary/variables.json")["variables"]}
    assert {entry["variableName"] for entry in pipeline["libraryVariables"].values()} <= variables
    assert set(pipeline["parameters"]) == {"cities", "past_days", "landing_folder"}


def test_eventstream_graph_is_consistent():
    stream = load("es_orders_rt.Eventstream/eventstream.json")
    nodes = {node["name"]: node for key in ("sources", "destinations", "streams", "operators") for node in stream[key]}
    for node in nodes.values():
        for upstream in node.get("inputNodes", []):
            assert upstream["name"] in nodes, (node["name"], upstream["name"])
    source_types = {source["type"] for source in stream["sources"]}
    assert source_types == {"CustomEndpoint", "SampleData"}
    sample = next(source for source in stream["sources"] if source["type"] == "SampleData")
    assert sample["properties"]["type"] in {"Bicycles", "YellowTaxi", "StockMarket", "Buses"}
    destinations = {destination["type"]: destination for destination in stream["destinations"]}
    assert destinations["Activator"]["properties"]["itemId"] == logical_id("act_orders_spike.Reflex")
    for destination in stream["destinations"]:
        if destination["type"] == "Eventhouse":
            assert destination["properties"]["dataIngestionMode"] == "ProcessedIngestion"
            assert {"databaseName", "tableName", "inputSerialization"} <= set(destination["properties"])


def test_eventstream_tables_exist_in_kql():
    kql = (WORKSPACE / "kql" / "03_realtime.kql").read_text(encoding="utf-8")
    stream = load("es_orders_rt.Eventstream/eventstream.json")
    for destination in stream["destinations"]:
        if destination["type"] == "Eventhouse":
            assert f".create-merge table {destination['properties']['tableName']} (" in kql


def test_reflex_references_resolve():
    entities = load("act_orders_spike.Reflex/ReflexEntities.json")
    ids = {entity["uniqueIdentifier"] for entity in entities}
    for entity in entities:
        payload = entity["payload"]
        for key in ("parentContainer", "parentObject"):
            if key in payload:
                assert payload[key]["targetUniqueIdentifier"] in ids
        instance = payload.get("definition", {}).get("instance")
        if instance:
            for node in walk(json.loads(instance)):
                if node.get("name") == "entityId":
                    assert node["value"] in ids
    source = next(entity for entity in entities if entity["type"] == "eventstreamSource-v1")
    assert source["payload"]["metadata"]["eventstreamArtifactId"] == logical_id("es_orders_rt.Eventstream")
    rule = next(entity for entity in entities if entity["payload"].get("definition", {}).get("type") == "Rule")
    assert rule["payload"]["definition"]["settings"]["shouldRun"] is False


def test_dashboard_queries_and_tiles_link_up():
    dashboard = load("kqldash_ops.KQLDashboard/RealTimeDashboard.json")
    sources = {source["id"] for source in dashboard["dataSources"]}
    queries = {query["id"]: query for query in dashboard["queries"]}
    pages = {page["id"] for page in dashboard["pages"]}
    kql = (WORKSPACE / "kql" / "03_realtime.kql").read_text(encoding="utf-8")
    for query in queries.values():
        assert query["dataSource"]["dataSourceId"] in sources
        first_word = re.match(r"\w+", query["text"]).group(0)
        assert first_word in kql, first_word
    for tile in dashboard["tiles"]:
        assert tile["queryRef"]["queryId"] in queries
        assert tile["pageId"] in pages


def test_airflow_job_definition_and_dag():
    content = load("af_orchestration.ApacheAirflowJob/apacheairflowjob-content.json")
    airflow = content["properties"]["typeProperties"]["airflowProperties"]
    assert any(requirement.startswith("astronomer-cosmos") for requirement in airflow["airflowRequirements"])
    assert any(requirement.startswith("dbt-fabric") for requirement in airflow["airflowRequirements"])
    assert not any("SECRET" in name for name in airflow["environmentVariables"])
    source = (WORKSPACE / "af_orchestration.ApacheAirflowJob" / "dags" / "dag_pl_daily_then_dbt.py").read_text()
    tree = ast.parse(source)
    template = next(
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and node.targets[0].id == "PROFILE_TEMPLATE"
    )
    rendered = template.format(profile="fabric_lab", target="dev")
    assert "client_secret: \"{{ env_var('AZURE_CLIENT_SECRET') }}\"" in rendered
    assert "type: fabric" in rendered
    assert "jobs/instances" in source and "DbtTaskGroup" in source


def test_realtime_kql_defines_update_policy_and_views():
    kql = (WORKSPACE / "kql" / "03_realtime.kql").read_text(encoding="utf-8")
    assert ".alter table orders_rt_clean policy update" in kql
    assert "materialized-view" in kql and "orders_rt_1m" in kql
    assert re.search(r"bin\(event_time, 1m\)", kql)
    assert "//" not in kql
