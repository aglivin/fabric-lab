import importlib.util
from pathlib import Path

import pytest

from fabriclab_lib.scope import AuthTables, allowed, matches

ROOT = Path(__file__).resolve().parents[2]

DIRECTORY = [
    {"user_id": "USR0001", "upn": "kpi.only@lab.test"},
    {"user_id": "USR0002", "upn": "between.de@lab.test"},
    {"user_id": "USR0003", "upn": "pattern.at@lab.test"},
    {"user_id": "USR0004", "upn": "controller@lab.test"},
    {"user_id": "USR0006", "upn": "and.rule@lab.test"},
]


def permission(user, restriction, criterion, operator, low, high=None):
    return {
        "User-ID": user, "Restriction": restriction, "Criterion": criterion,
        "Operator": operator, "First Value": low, "Second Values": high,
    }


PERMISSIONS = [
    permission("USR0001", "R_KPI", "KPI", "EQ", "NET_SALES"),
    permission("USR0002", "R_DE", "CompanyCode", "BT", "DE01", "DE02"),
    permission("USR0003", "R_AT", "SalesOrg", "CP", "AT*"),
    permission("USR0005", "R_GHOST", "CompanyCode", "CP", "*"),
    permission("USR0006", "R_AND", "CompanyCode", "EQ", "AT01"),
    permission("USR0006", "R_AND", "SalesOffice", "EQ", "AT102"),
    permission("USR0006", "R_US", "CompanyCode", "EQ", "US01"),
]

MEMBERSHIPS = [
    {"User": "USR0004", "Usergroup": "g-controlling-all"},
    {"User": "USR0005", "Usergroup": "g-controlling-all"},
]

SALES = [
    ("SO1", "AT01", "AT10", "AT101"),
    ("SO2", "AT01", "AT10", "AT102"),
    ("SO3", "DE01", "DE10", "DE101"),
    ("SO4", "DE02", "DE20", "DE201"),
    ("SO5", "DE03", "DE30", "DE301"),
    ("SO6", "US01", "US10", "US101"),
    ("SO7", "CH01", "XAT1", "CH101"),
]

TABLES = AuthTables.from_rows(DIRECTORY, PERMISSIONS, MEMBERSHIPS)


def visible(upn, tables=TABLES, sales=SALES):
    return {order for order, company, org, office in sales if allowed(tables, upn, company, org, office)}


@pytest.mark.parametrize(
    ("operator", "value", "low", "high", "expected"),
    [
        ("EQ", "AT01", "AT01", None, True),
        ("EQ", "at01", "AT01", None, False),
        ("BT", "DE02", "DE01", "DE02", True),
        ("BT", "DE03", "DE01", "DE02", False),
        ("BT", "DE01", "DE01", None, False),
        ("CP", "AT10", "AT*", None, True),
        ("CP", "XAT1", "AT*", None, False),
        ("CP", "A.10", "A.*", None, True),
        ("CP", "AX10", "A.*", None, False),
        ("CP", "AT10", "A_10", None, False),
        ("CP", "A_10", "A_10", None, True),
        ("CP", "AT10", "AT%", None, False),
        ("CP", "BRK1", "BRK[1]", None, False),
        ("CP", "BRK[1]", "BRK[1]", None, True),
        ("EQ", "AT01", None, None, False),
        ("XX", "AT01", "AT01", None, False),
    ],
)
def test_matches(operator, value, low, high, expected):
    assert matches(operator, value, low, high) is expected


def test_kpi_only_user_sees_nothing():
    assert visible("kpi.only@lab.test") == set()


def test_between_operator():
    assert visible("between.de@lab.test") == {"SO3", "SO4"}


def test_cp_pattern_is_anchored():
    assert visible("pattern.at@lab.test") == {"SO1", "SO2"}


def test_criteria_and_within_restriction_or_across():
    assert visible("and.rule@lab.test") == {"SO2", "SO6"}


def test_controller_sees_all_and_upn_is_case_insensitive():
    assert visible("Controller@LAB.test") == {row[0] for row in SALES}


def test_unmapped_user_sees_nothing_even_with_bypass_group():
    assert visible("ghost@lab.test") == set()


def test_null_value_on_restricted_dimension_is_denied():
    assert allowed(TABLES, "between.de@lab.test", "DE01", None, None)
    assert not allowed(TABLES, "between.de@lab.test", None, None, None)
    assert not allowed(TABLES, "pattern.at@lab.test", "AT01", None, None)
    assert not allowed(TABLES, "between.de@lab.test", "US01", None, None)


def load_duckdb_reference():
    pytest.importorskip("duckdb")
    pandas = pytest.importorskip("pandas")
    spec = importlib.util.spec_from_file_location("rls_reference", ROOT / "tests" / "sql" / "test_rls.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, pandas


@pytest.mark.skipif(not (ROOT / "data" / "sales.csv").exists(), reason="synthetic data not generated")
def test_python_scope_equals_warehouse_sql_scope_for_every_user():
    reference, pandas = load_duckdb_reference()

    def read(name):
        frame = pandas.read_csv(ROOT / "data" / f"{name}.csv", dtype=str, keep_default_na=False)
        return frame.astype(object).where(frame != "", None)

    users, permissions, memberships = read("user_directory"), read("TR_AUTH_PERMISSIONS"), read("TR_AUTH_PERMISSIONS_USER_USERGROUPS")
    sales = read("sales")[["order_id", "company_code", "sales_org", "sales_office"]]
    tables = AuthTables.from_rows(
        users.to_dict("records"), permissions.to_dict("records"), memberships.to_dict("records")
    )
    sales_rows = list(sales.itertuples(index=False, name=None))
    connection = reference.connect(users, permissions, memberships, sales)
    try:
        for upn in list(users["upn"]) + ["nobody@lab.test"]:
            assert visible(upn, tables, sales_rows) == reference.visible_orders(connection, upn), upn
    finally:
        connection.close()
