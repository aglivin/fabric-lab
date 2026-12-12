import re
from pathlib import Path

import pandas as pd
import pytest
from dax_eval import Evaluator
from test_rls import (
    DATA_DIR,
    MEMBERSHIPS,
    PERMISSION_COLUMNS,
    PERMISSIONS,
    SALES,
    USERS,
    connect,
    scope_predicate_sql,
)

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = ROOT / "workspace" / "sm_sales.SemanticModel" / "definition"
ROLE = (DEFINITION / "roles" / "dynamic_scope.tmdl").read_text(encoding="utf-8")
AUTH_TABLES = ("user_directory", "TR_AUTH_PERMISSIONS", "TR_AUTH_PERMISSIONS_USER_USERGROUPS")
STEWARDS = "g-dq-stewards"
CONTROLLING_ALL = "g-controlling-all"

EXTRA_USERS = pd.DataFrame(
    [
        ("USR0020", "steward@lab.test"),
        ("USR0021", "steward.viewer@lab.test"),
        ("USR0022", "two.ids@lab.test"),
        ("USR0023", "two.ids@lab.test"),
        ("USR0024", "inner.pattern@lab.test"),
        ("USR0025", "question.mark@lab.test"),
    ],
    columns=["user_id", "upn"],
)
EXTRA_PERMISSIONS = pd.DataFrame(
    [
        ("X01", "USR0020", "R_DQ", "CompanyCode", "EQ", "CH01", None, ""),
        ("X02", "USR0021", "R_DQ", "CompanyCode", "EQ", "CH01", None, ""),
        ("X03", "USR0021", "R_VIEWER", "SalesOffice", "BT", "AT101", "DE201", ""),
        ("X04", "USR0022", "R_SAME", "CompanyCode", "EQ", "AT01", None, ""),
        ("X05", "USR0022", "R_SAME", "SalesOffice", "EQ", "DE101", None, ""),
        ("X06", "USR0023", "R_SAME", "CompanyCode", "EQ", "DE01", None, ""),
        ("X07", "USR0023", "R_SAME", "SalesOffice", "EQ", "AT101", None, ""),
        ("X08", "USR0023", "R_US", "CompanyCode", "EQ", "US01", None, ""),
        ("X09", "USR0024", "R_I", "SalesOrg", "CP", "*T1*", None, ""),
        ("X10", "USR0025", "R_Q", "SalesOrg", "CP", "A?10", None, ""),
    ],
    columns=PERMISSION_COLUMNS,
)
EXTRA_MEMBERSHIPS = pd.DataFrame(
    [("USR0020", STEWARDS), ("USR0021", STEWARDS), ("USR0021", "g-viewers"), ("USR0022", "g-viewers")],
    columns=["User", "Usergroup"],
)

FIXTURE = {
    "user_directory": pd.concat([USERS, EXTRA_USERS]),
    "TR_AUTH_PERMISSIONS": pd.concat([PERMISSIONS, EXTRA_PERMISSIONS]),
    "TR_AUTH_PERMISSIONS_USER_USERGROUPS": pd.concat([MEMBERSHIPS, EXTRA_MEMBERSHIPS]),
}
FIXTURE_UPNS = [*dict.fromkeys(FIXTURE["user_directory"]["upn"]), "ghost@lab.test"]


def permission_filter(table):
    block = re.search(rf"\ttablePermission {table} = ```\n(.*?)\n\t+```", ROLE, re.DOTALL)
    if block:
        return block.group(1)
    return re.search(rf"\ttablePermission {table} = (.+)", ROLE).group(1)


def measure(name):
    text = (DEFINITION / "tables" / "sales.tmdl").read_text(encoding="utf-8")
    return re.search(rf"\tmeasure {name} = ```\n(.*?)\n\t+```", text, re.DOTALL).group(1)


def as_rows(name, frame):
    clean = frame.astype(object).where(frame.notna(), None)
    return [{f"{name}[{column}]": value for column, value in row.items()} for row in clean.to_dict("records")]


def model_tables(frames):
    return {name: as_rows(name, frame) for name, frame in frames.items()}


def secured(tables, upn):
    evaluator = Evaluator(tables, upn)
    return {
        name: [row for row in rows if evaluator.run(permission_filter(name), row)] for name, rows in tables.items()
    }


def visible(tables, upn, table, rows):
    evaluator = Evaluator(tables, upn)
    expression = permission_filter(table)
    return [evaluator.run(expression, row) for row in rows]


def sales_rows(frame):
    return as_rows("sales", frame[["order_id", "company_code", "sales_org", "sales_office"]])


def visible_orders(tables, upn, frame=SALES):
    flags = visible(tables, upn, "sales", sales_rows(frame))
    return {order for order, flag in zip(frame["order_id"], flags) if flag}


def warehouse_orders(connection, upn):
    connection.execute("DELETE FROM session_ctx")
    connection.execute("INSERT INTO session_ctx VALUES (?)", [upn])
    query = f"SELECT s.order_id FROM dbo_sales AS s WHERE EXISTS ({scope_predicate_sql()})"
    return {row[0] for row in connection.execute(query).fetchall()}


def warehouse_companies(connection, upn, companies):
    connection.execute("DELETE FROM session_ctx")
    connection.execute("INSERT INTO session_ctx VALUES (?)", [upn])
    predicate = scope_predicate_sql().replace("s.sales_org", "NULL").replace("s.sales_office", "NULL")
    values = ", ".join(f"('{company}')" for company in companies)
    query = f"SELECT company_code FROM (VALUES {values}) AS s(company_code) WHERE EXISTS ({predicate})"
    return {row[0] for row in connection.execute(query).fetchall()}


def visible_companies(tables, upn, companies):
    rows = [{"dq_kpi[company_code]": company} for company in companies]
    return {company for company, flag in zip(companies, visible(tables, upn, "dq_kpi", rows)) if flag}


def groups_of(frames, upn):
    users = frames["user_directory"]
    ids = set(users.loc[users["upn"] == upn, "user_id"])
    memberships = frames["TR_AUTH_PERMISSIONS_USER_USERGROUPS"]
    return set(memberships.loc[memberships["User"].isin(ids), "Usergroup"])


def connect_frames(frames, sales):
    return connect(*(frames[name] for name in (
        "user_directory", "TR_AUTH_PERMISSIONS", "TR_AUTH_PERMISSIONS_USER_USERGROUPS")), sales)


def read_csv(name):
    return pd.read_csv(DATA_DIR / f"{name}.csv", dtype=str, keep_default_na=False).replace("", None)


@pytest.fixture(scope="module")
def fixture_db():
    connection = connect_frames(FIXTURE, SALES)
    yield connection
    connection.close()


@pytest.fixture(params=["auth tables unfiltered", "auth tables filtered"])
def tables_for(request):
    def build(frames, upn):
        tables = model_tables(frames)
        return secured(tables, upn) if request.param == "auth tables filtered" else tables

    return build


@pytest.mark.parametrize("upn", FIXTURE_UPNS)
def test_sales_filter_matches_warehouse(fixture_db, tables_for, upn):
    assert visible_orders(tables_for(FIXTURE, upn), upn) == warehouse_orders(fixture_db, upn)


@pytest.mark.parametrize("upn", FIXTURE_UPNS)
def test_dq_filter_is_the_warehouse_scope_for_dq_groups(fixture_db, tables_for, upn):
    companies = sorted(SALES["company_code"].dropna().unique())
    allowed = groups_of(FIXTURE, upn) & {STEWARDS, CONTROLLING_ALL}
    expected = warehouse_companies(fixture_db, upn, companies) if allowed else set()
    assert visible_companies(tables_for(FIXTURE, upn), upn, companies) == expected


def test_sales_office_restriction_does_not_open_dq_companies(tables_for):
    upn = "steward.viewer@lab.test"
    assert visible_companies(tables_for(FIXTURE, upn), upn, ["AT01", "CH01", "DE01"]) == {"CH01"}


def test_two_user_ids_with_one_upn_do_not_mix_restrictions(tables_for):
    upn = "two.ids@lab.test"
    assert visible_orders(tables_for(FIXTURE, upn), upn) == {"SO6"}


@pytest.mark.parametrize("table", AUTH_TABLES)
def test_reader_sees_only_own_auth_rows(table):
    tables = model_tables(FIXTURE)
    key = {"user_directory": "user_id", "TR_AUTH_PERMISSIONS": "User-ID"}.get(table, "User")
    assert {row[f"{table}[{key}]"] for row in secured(tables, "pattern.at@lab.test")[table]} == {"USR0003"}
    assert secured(tables, "ghost@lab.test")[table] == []


def test_role_filters_every_auth_table_in_the_model():
    model = (DEFINITION / "model.tmdl").read_text(encoding="utf-8")
    auth_tables = set(re.findall(r"^ref table (user_directory|TR_AUTH\w+)$", model, re.MULTILINE))
    assert auth_tables == set(AUTH_TABLES)
    assert all(permission_filter(table) for table in auth_tables)


@pytest.mark.parametrize("name, kpi", [("CanSeeCostOfSales", "COST_OF_SALES"), ("CanSeeMaterialMargin", "MATERIAL_MARGIN")])
def test_kpi_measures_work_on_filtered_auth_tables(name, kpi):
    frames = {table: read_csv(table) for table in AUTH_TABLES}
    tables = model_tables(frames)
    permissions = frames["TR_AUTH_PERMISSIONS"]
    granted = set(permissions.loc[permissions["First Value"] == kpi, "User-ID"])
    for user_id, upn in frames["user_directory"].itertuples(index=False):
        assert Evaluator(secured(tables, upn), upn).run(measure(name)) == (user_id in granted), upn


def test_generated_data_matches_warehouse():
    frames = {table: read_csv(table) for table in AUTH_TABLES}
    sales = read_csv("sales").drop_duplicates(["company_code", "sales_org", "sales_office"])
    companies = sorted(sales["company_code"].unique())
    connection = connect_frames(frames, sales[["order_id", "company_code", "sales_org", "sales_office"]])
    tables = model_tables(frames)
    for upn in frames["user_directory"]["upn"]:
        own = secured(tables, upn)
        assert visible_orders(own, upn, sales) == warehouse_orders(connection, upn), upn
        allowed = groups_of(frames, upn) & {STEWARDS, CONTROLLING_ALL}
        expected = warehouse_companies(connection, upn, companies) if allowed else set()
        assert visible_companies(own, upn, companies) == expected, upn
    connection.close()
