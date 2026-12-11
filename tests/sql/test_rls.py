import re
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
RLS_SQL = ROOT / "workspace" / "warehouse" / "03_rls.sql"
DATA_DIR = ROOT / "data"

PERMISSION_COLUMNS = [
    "Permission-ID", "User-ID", "Restriction", "Criterion", "Operator",
    "First Value", "Second Values", "Comment",
]

USERS = pd.DataFrame(
    [
        ("USR0001", "kpi.only@lab.test"),
        ("USR0002", "between.de@lab.test"),
        ("USR0003", "pattern.at@lab.test"),
        ("USR0004", "controller@lab.test"),
        ("USR0006", "and.rule@lab.test"),
        ("USR0007", "underscore@lab.test"),
        ("USR0008", "bracket@lab.test"),
        ("USR0009", "org.only@lab.test"),
    ],
    columns=["user_id", "upn"],
)

PERMISSIONS = pd.DataFrame(
    [
        ("P01", "USR0001", "R_KPI", "KPI", "EQ", "NET_SALES", None, ""),
        ("P02", "USR0002", "R_DE", "CompanyCode", "BT", "DE01", "DE02", ""),
        ("P03", "USR0003", "R_AT", "SalesOrg", "CP", "AT*", None, ""),
        ("P04", "USR0004", "R_ALL", "KPI", "EQ", "COST_OF_SALES", None, ""),
        ("P05", "USR0005", "R_GHOST", "CompanyCode", "CP", "*", None, ""),
        ("P06", "USR0006", "R_AND", "CompanyCode", "EQ", "AT01", None, ""),
        ("P07", "USR0006", "R_AND", "SalesOffice", "EQ", "AT102", None, ""),
        ("P08", "USR0006", "R_US", "CompanyCode", "EQ", "US01", None, ""),
        ("P09", "USR0007", "R_U", "SalesOrg", "CP", "A_10", None, ""),
        ("P10", "USR0008", "R_B", "SalesOrg", "CP", "BRK[1]", None, ""),
        ("P11", "USR0009", "R_O", "SalesOrg", "EQ", "AT10", None, ""),
    ],
    columns=PERMISSION_COLUMNS,
)

MEMBERSHIPS = pd.DataFrame(
    [
        ("USR0001", "g-viewers"),
        ("USR0002", "g-sales-de"),
        ("USR0003", "g-sales-at"),
        ("USR0004", "g-controlling-all"),
        ("USR0005", "g-controlling-all"),
        ("USR0006", "g-sales-at"),
    ],
    columns=["User", "Usergroup"],
)

SALES = pd.DataFrame(
    [
        ("SO1", "AT01", "AT10", "AT101"),
        ("SO2", "AT01", "AT10", "AT102"),
        ("SO3", "DE01", "DE10", "DE101"),
        ("SO4", "DE02", "DE20", "DE201"),
        ("SO5", "DE03", "DE30", "DE301"),
        ("SO6", "US01", "US10", "US101"),
        ("SO7", "CH01", "XAT1", "CH101"),
        ("SO8", "ZZ01", "A_10", "ZZ1"),
        ("SO9", "ZZ01", "AX10", "ZZ1"),
        ("SO10", "ZZ01", "BRK[1]", "ZZ1"),
        ("SO11", "ZZ01", "BRK1", "ZZ1"),
        ("SO12", "DE01", None, None),
        ("SO13", None, "AT10", "AT101"),
    ],
    columns=["order_id", "company_code", "sales_org", "sales_office"],
)


def scope_predicate_sql() -> str:
    text = RLS_SQL.read_text(encoding="utf-8")
    body = re.search(r"CREATE OR ALTER FUNCTION sec\.fn_scope.*?\nRETURN\n(.*?);\s*\nGO", text, re.S).group(1)
    body = re.sub(r"\[([A-Za-z][\w -]*)\]", r'"\1"', body)
    body = body.replace("USER_NAME()", "(SELECT upn FROM session_ctx)")
    return (
        body.replace("@company_code", "s.company_code")
        .replace("@sales_org", "s.sales_org")
        .replace("@sales_office", "s.sales_office")
    )


def connect(users, permissions, memberships, sales) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE SCHEMA sec")
    for name, frame in {
        "sec.user_directory": users,
        "sec.TR_AUTH_PERMISSIONS": permissions,
        "sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS": memberships,
        "dbo_sales": sales,
    }.items():
        con.register("frame_view", frame)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM frame_view")
        con.unregister("frame_view")
    con.execute("CREATE TABLE session_ctx (upn VARCHAR)")
    return con


@pytest.fixture
def con():
    connection = connect(USERS, PERMISSIONS, MEMBERSHIPS, SALES)
    yield connection
    connection.close()


def visible_orders(con: duckdb.DuckDBPyConnection, upn: str) -> set[str]:
    con.execute("DELETE FROM session_ctx")
    con.execute("INSERT INTO session_ctx VALUES (?)", [upn])
    query = f"SELECT s.order_id FROM dbo_sales AS s WHERE EXISTS ({scope_predicate_sql()})"
    return {row[0] for row in con.execute(query).fetchall()}


def test_rls_empty_scope_returns_zero(con):
    assert visible_orders(con, "kpi.only@lab.test") == set()


def test_between_operator(con):
    assert visible_orders(con, "between.de@lab.test") == {"SO3", "SO4", "SO12"}


def test_cp_pattern(con):
    assert visible_orders(con, "pattern.at@lab.test") == {"SO1", "SO2", "SO13"}


def test_criteria_in_one_restriction_are_and_restrictions_are_or(con):
    assert visible_orders(con, "and.rule@lab.test") == {"SO2", "SO6"}


def test_null_value_on_restricted_dimension_is_hidden(con):
    assert visible_orders(con, "between.de@lab.test") == {"SO3", "SO4", "SO12"}
    assert visible_orders(con, "pattern.at@lab.test") == {"SO1", "SO2", "SO13"}
    assert visible_orders(con, "org.only@lab.test") == {"SO1", "SO2", "SO13"}


def test_cp_underscore_is_literal(con):
    assert visible_orders(con, "underscore@lab.test") == {"SO8"}


def test_cp_bracket_is_literal(con):
    assert visible_orders(con, "bracket@lab.test") == {"SO10"}


def test_controlling_all_sees_all(con):
    assert visible_orders(con, "controller@lab.test") == set(SALES["order_id"])


def test_upn_match_is_case_insensitive(con):
    assert visible_orders(con, "Controller@LAB.test") == set(SALES["order_id"])


def test_unmapped_user_sees_nothing(con):
    assert visible_orders(con, "ghost@lab.test") == set()


@pytest.mark.skipif(not (DATA_DIR / "sales.csv").exists(), reason="synthetic data not generated")
def test_generated_data_scopes():
    def read(name: str) -> pd.DataFrame:
        return pd.read_csv(DATA_DIR / f"{name}.csv", dtype=str, keep_default_na=False).replace("", None)

    users = read("user_directory")
    memberships = read("TR_AUTH_PERMISSIONS_USER_USERGROUPS")
    sales = read("sales")[["order_id", "company_code", "sales_org", "sales_office"]]
    connection = connect(users, read("TR_AUTH_PERMISSIONS"), memberships, sales)
    controllers = set(memberships.loc[memberships["Usergroup"] == "g-controlling-all", "User"])
    controller_upn = users.loc[users["user_id"].isin(controllers), "upn"].iloc[0]
    at_member = memberships.loc[memberships["Usergroup"] == "g-sales-at", "User"].iloc[0]
    at_upn = users.loc[users["user_id"] == at_member, "upn"].iloc[0]

    assert len(visible_orders(connection, controller_upn)) == len(sales)
    at_orders = visible_orders(connection, at_upn)
    assert at_orders
    assert set(sales.loc[sales["order_id"].isin(at_orders), "sales_org"].str[:2]) == {"AT"}
    connection.close()


def test_gen_grants_denies_kpi_missing_for_any_member():
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen_grants", ROOT / "workspace" / "warehouse" / "gen_grants.py")
    gen_grants = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen_grants)
    members = {"g-a": {"U1", "U2"}, "g-b": {"U1"}}
    kpis = {"U1": {"COST_OF_SALES", "MATERIAL_MARGIN"}, "U2": {"MATERIAL_MARGIN"}}

    assert gen_grants.denied_kpis_per_group(members, kpis) == {"g-a": ["COST_OF_SALES"], "g-b": []}
