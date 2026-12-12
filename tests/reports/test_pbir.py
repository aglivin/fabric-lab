import json
import re
import urllib.request
from pathlib import Path

import jsonschema
import pytest
from referencing import Registry, Resource

WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"
MODEL = WORKSPACE / "sm_sales.SemanticModel" / "definition" / "tables"
REPORTS = ["rpt_sales.Report", "rpt_dq.Report", "rpt_governance.Report"]
SCHEMA_HOST = "https://developer.microsoft.com/json-schemas/"
SCHEMA_RAW = "https://raw.githubusercontent.com/microsoft/json-schemas/main/"


def report_files():
    return sorted(p for r in REPORTS for p in (WORKSPACE / r / "definition").rglob("*.json")) + sorted(
        p for r in REPORTS for p in (WORKSPACE / r).glob(".platform")
    ) + sorted((WORKSPACE / r / "definition.pbir" for r in REPORTS))


def fetch(uri):
    raw = SCHEMA_RAW + uri.removeprefix(SCHEMA_HOST)
    with urllib.request.urlopen(raw, timeout=20) as response:
        return Resource.from_contents(json.load(response))


@pytest.fixture(scope="session")
def registry():
    try:
        fetch(SCHEMA_HOST + "fabric/item/report/definition/versionMetadata/1.0.0/schema.json")
    except OSError as error:
        pytest.skip(f"schemas not reachable offline: {error}")
    return Registry(retrieve=fetch)


def load(path):
    return json.loads(path.read_text())


def unquote(name):
    return name.strip("'")


def parse_model():
    fields = {}
    for tmdl in MODEL.glob("*.tmdl"):
        text = tmdl.read_text()
        table = unquote(re.search(r"^table (.+)$", text, re.M).group(1).strip())
        names = {"measure": set(), "column": set()}
        for kind, name in re.findall(r"^\t(measure|column) ('[^']+'|[^\s=]+)", text, re.M):
            names[kind].add(unquote(name))
        fields[table] = names
    return fields


def field_refs(node):
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            body = node.get(kind)
            if isinstance(body, dict) and "Property" in body:
                source = body["Expression"].get("SourceRef", {})
                if "Entity" in source:
                    yield kind.lower(), source["Entity"], body["Property"]
        for value in node.values():
            yield from field_refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from field_refs(item)


def test_report_files_found():
    assert len(report_files()) >= 12


@pytest.mark.parametrize("path", report_files(), ids=lambda p: str(p.relative_to(WORKSPACE)))
def test_validates_against_schema(path, registry):
    document = load(path)
    schema_uri = document["$schema"]
    schema = registry.get_or_retrieve(schema_uri).value.contents
    jsonschema.Draft7Validator(schema, registry=registry).validate(document)


@pytest.mark.parametrize("report", REPORTS)
def test_report_binds_semantic_model_by_path(report):
    reference = load(WORKSPACE / report / "definition.pbir")["datasetReference"]
    path = reference["byPath"]["path"]
    assert path == "../sm_sales.SemanticModel"
    assert (WORKSPACE / report / path).resolve().is_dir()


@pytest.mark.parametrize("report", REPORTS)
def test_platform_is_report_with_unique_logical_id(report):
    platform = load(WORKSPACE / report / ".platform")
    assert platform["metadata"]["type"] == "Report"
    ids = [load(WORKSPACE / r / ".platform")["config"]["logicalId"] for r in REPORTS]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("report", REPORTS)
def test_pages_listed_exist(report):
    definition = WORKSPACE / report / "definition" / "pages"
    order = load(definition / "pages.json")["pageOrder"]
    for page in order:
        assert load(definition / page / "page.json")["name"] == page


@pytest.mark.parametrize("report", REPORTS)
def test_every_field_reference_exists_in_tmdl(report):
    model = parse_model()
    visuals = sorted((WORKSPACE / report / "definition" / "pages").rglob("visual.json"))
    assert visuals
    for visual in visuals:
        for kind, table, name in field_refs(load(visual)):
            assert table in model, f"{visual}: unknown table {table}"
            assert name in model[table][kind], f"{visual}: unknown {kind} {table}[{name}]"


VISUAL_TYPES = {
    "rpt_sales.Report": {"card", "slicer", "clusteredBarChart", "clusteredColumnChart", "lineChart", "tableEx", "pivotTable"},
    "rpt_dq.Report": {"card", "slicer", "clusteredBarChart", "clusteredColumnChart", "lineChart", "tableEx", "pivotTable"},
    "rpt_governance.Report": {"card", "tableEx"},
}


def visual_types(report, page=None):
    pages = WORKSPACE / report / "definition" / "pages"
    root = pages / page if page else pages
    return {load(v)["visual"]["visualType"] for v in root.rglob("visual.json")}


@pytest.mark.parametrize("report", ["rpt_sales.Report", "rpt_dq.Report"])
def test_report_has_two_content_pages_with_kpis_charts_and_slicers(report):
    order = load(WORKSPACE / report / "definition" / "pages" / "pages.json")["pageOrder"]
    assert len(order) >= 2
    assert VISUAL_TYPES[report] <= visual_types(report)
    for page in order[:2]:
        assert {"card", "slicer", "lineChart"} <= visual_types(report, page)


@pytest.mark.parametrize("report", ["rpt_sales.Report", "rpt_dq.Report", "rpt_governance.Report"])
def test_custom_theme_is_registered_and_present(report):
    doc = load(WORKSPACE / report / "definition" / "report.json")
    name = doc["themeCollection"]["customTheme"]["name"]
    assert (WORKSPACE / report / "StaticResources" / "RegisteredResources" / name).is_file()


def test_governance_my_access_page_shows_current_user_and_row_count():
    measures = {n for k, t, n in field_refs([load(v) for v in (WORKSPACE / "rpt_governance.Report").rglob("visual.json")]) if k == "measure"}
    assert {"CurrentUser", "RowCount"} <= measures
    assert "USERPRINCIPALNAME" in (MODEL / "sales.tmdl").read_text()


def test_dq_rates_are_blank_without_checks():
    text = (Path(__file__).resolve().parents[2] / "workspace/sm_sales.SemanticModel/definition/tables/dq_kpi.tmdl").read_text()
    assert "measure PassRate = IF ( NOT ISBLANK ( [RecordsChecked] ), 1 - DIVIDE ( [RecordsFailed], [RecordsChecked] ) )" in text
    assert "measure FailureRate = DIVIDE ( [RecordsFailed], [RecordsChecked] )" in text
