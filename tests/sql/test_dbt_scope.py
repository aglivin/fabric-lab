import re
from pathlib import Path

import duckdb
import pytest
from test_rls import MEMBERSHIPS, PERMISSIONS, RLS_SQL, SALES, USERS

ROOT = Path(__file__).resolve().parents[2]
MACRO_FILES = [
    ROOT / "dbt" / "macros" / "governance" / "apply_scope_security.sql",
    ROOT / "dbt" / "macros" / "scope_value_matches.sql",
]
MACRO = re.compile(r"\{%\s*macro\s+(\w+)\(([^)]*)\)\s*-?%\}(.*?)\{%-?\s*endmacro\s*%\}", re.S)
EXPRESSION = re.compile(r"\{\{\s*(.*?)\s*\}\}", re.S)
CONTROLLING_ALL = "g-controlling-all"
ALL_DIMENSIONS = {"@company_code": "s.company_code", "@sales_org": "s.sales_org", "@sales_office": "s.sales_office"}
COMPANY_ONLY = {"@company_code": "s.company_code", "@sales_org": "NULL", "@sales_office": "NULL"}
UPNS = [*USERS["upn"], "ghost@lab.test"]


def load_macros():
    macros = {}
    for path in MACRO_FILES:
        for name, params, body in MACRO.findall(path.read_text(encoding="utf-8")):
            macros[name] = ([p.strip() for p in params.split(",") if p.strip()], body)
    return macros


def render_macro(name, *args):
    params, body = MACROS[name]
    scope = dict(zip(params, args), **HELPERS)
    return EXPRESSION.sub(lambda match: str(eval(match.group(1), {}, scope)), body)


MACROS = load_macros()
HELPERS = {
    "schema_bound_name": lambda model: model,
    "scope_function_name": lambda: "fn_scope",
    "var": lambda name: {"controlling_all_group": CONTROLLING_ALL}[name],
    "scope_criterion_check": lambda *args: render_macro("scope_criterion_check", *args),
    "scope_value_matches": lambda *args: render_macro("scope_value_matches", *args),
}


def bind(body, parameters):
    for name, value in parameters.items():
        body = body.replace(name, value)
    return body


def dbt_predicate(parameters):
    body = render_macro("scope_function_sql").split("\nreturn\n", 1)[1]
    return bind(body.replace("user_name()", "(SELECT upn FROM session_ctx)"), parameters)


def warehouse_predicate(parameters):
    text = RLS_SQL.read_text(encoding="utf-8")
    body = re.search(r"CREATE OR ALTER FUNCTION sec\.fn_scope.*?\nRETURN\n(.*?);\s*\nGO", text, re.S).group(1)
    body = re.sub(r"\[([A-Za-z][\w -]*)\]", r'"\1"', body)
    return bind(body.replace("USER_NAME()", "(SELECT upn FROM session_ctx)"), parameters)


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect()
    connection.execute("CREATE SCHEMA sec")
    tables = {
        "sec.user_directory": USERS,
        "sec.TR_AUTH_PERMISSIONS": PERMISSIONS,
        "sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS": MEMBERSHIPS,
        "sec_user_directory": USERS,
        "sec_auth_permissions": PERMISSIONS.rename(columns={
            "Permission-ID": "permission_id", "User-ID": "user_id", "Restriction": "restriction",
            "Criterion": "criterion", "Operator": "operator", "First Value": "first_value",
            "Second Values": "second_value", "Comment": "comment",
        }),
        "sec_auth_user_usergroups": MEMBERSHIPS.rename(columns={"User": "user_id", "Usergroup": "usergroup"}),
        "sales": SALES,
    }
    for name, frame in tables.items():
        connection.register("frame_view", frame)
        connection.execute(f"CREATE TABLE {name} AS SELECT * FROM frame_view")
        connection.unregister("frame_view")
    connection.execute("CREATE TABLE session_ctx (upn VARCHAR)")
    yield connection
    connection.close()


def visible(con, upn, predicate):
    con.execute("DELETE FROM session_ctx")
    con.execute("INSERT INTO session_ctx VALUES (?)", [upn])
    return {row[0] for row in con.execute(f"SELECT s.order_id FROM sales AS s WHERE EXISTS ({predicate})").fetchall()}


@pytest.mark.parametrize("upn", UPNS)
@pytest.mark.parametrize("parameters", [ALL_DIMENSIONS, COMPANY_ONLY], ids=["all_dimensions", "company_only"])
def test_dbt_scope_function_matches_warehouse(con, upn, parameters):
    assert visible(con, upn, dbt_predicate(parameters)) == visible(con, upn, warehouse_predicate(parameters))


def test_dbt_hides_null_value_on_restricted_dimension(con):
    assert visible(con, "org.only@lab.test", dbt_predicate(ALL_DIMENSIONS)) == {"SO1", "SO2", "SO13"}


def test_dbt_hides_tables_without_a_restricted_dimension(con):
    assert visible(con, "and.rule@lab.test", dbt_predicate(COMPANY_ONLY)) == {"SO6"}


def test_dbt_hooks_lock_readers_while_the_policy_is_missing():
    import yaml

    project = yaml.safe_load((ROOT / "dbt" / "dbt_project.yml").read_text(encoding="utf-8"))
    assert project["on-run-start"] == ["{{ lock_readers() }}", "{{ drop_scope_security() }}"]
    assert project["on-run-end"] == [
        "{{ apply_scope_security() }}",
        "{{ apply_kpi_grants() }}",
        "{{ unlock_readers() }}",
    ]


def test_dbt_unlock_requires_the_policy():
    text = (ROOT / "dbt" / "macros" / "governance" / "lock_readers.sql").read_text(encoding="utf-8")
    unlock = text[text.index("macro unlock_readers"):]
    assert unlock.index("raise_compiler_error") < unlock.index("revoke select on schema::")
