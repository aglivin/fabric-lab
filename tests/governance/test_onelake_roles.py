import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import types
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
FIXTURE_DIR = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "workspace" / "nb_05_security_sync.Notebook" / "notebook-content.py"
DIMENSION_VALUES = ROOT / "infra" / "governance" / "dimension_values.json"
TENANT_ID = "00000000-0000-0000-0000-000000000000"


def read_csv(name: str) -> list[dict[str, str]]:
    with (DATA_DIR / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def object_id_for(user_id: str) -> str:
    return f"oid-{user_id}"


def group_object_id_for(restriction: str) -> str:
    return f"oid-gov-{restriction.lower()}"


@pytest.fixture(scope="module")
def terraform_roles() -> list[dict]:
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed")
    if not (FIXTURE_DIR / ".terraform").exists():
        subprocess.run(
            ["terraform", "init", "-backend=false", "-input=false"],
            cwd=FIXTURE_DIR,
            check=True,
            capture_output=True,
        )
    result = subprocess.run(
        ["terraform", "console"],
        cwd=FIXTURE_DIR,
        input="module.onelake_roles.data_access_roles_json\n",
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(json.loads(result.stdout.strip()))["value"]


class FakeFrame:
    def __init__(self, rows: list[dict[str, str]]):
        self.rows = rows
        self.selected = None

    def collect(self):
        if self.selected is None:
            return [FakeRow(row) for row in self.rows]
        return [(value,) for value in sorted({row[self.selected] for row in self.rows})]

    def select(self, column: str):
        frame = FakeFrame(self.rows)
        frame.selected = column
        return frame

    def distinct(self):
        return self


class FakeRow(dict):
    def asDict(self):
        return dict(self)

    def __getattr__(self, name):
        return self[name]


def notebook_cells() -> list[str]:
    cells = []
    for chunk in NOTEBOOK.read_text(encoding="utf-8").split(
        "# CELL ********************"
    )[1:]:
        cells.append(chunk.split("# METADATA ********************")[0])
    return cells


def run_notebook(dry_run: bool, cells: slice) -> tuple[dict, list[str], list[str]]:
    tokens, exits = [], []
    tables = {
        "lh_gold.dbo.TR_AUTH_PERMISSIONS": read_csv("TR_AUTH_PERMISSIONS.csv"),
        "lh_gold.dbo.TR_AUTH_PERMISSIONS_USER_USERGROUPS": read_csv(
            "TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv"
        ),
        "lh_gold.dbo.user_directory": read_csv("user_directory.csv"),
        "lh_gold.dbo.sales": read_csv("sales.csv"),
    }
    user_by_upn = {
        row["upn"]: row["user_id"] for row in tables["lh_gold.dbo.user_directory"]
    }

    def stop(value):
        exits.append(value)
        raise SystemExit

    settings = types.SimpleNamespace(lh_gold="lh_gold", tenant_id=TENANT_ID)
    notebookutils = types.SimpleNamespace(
        variableLibrary=types.SimpleNamespace(getLibrary=lambda name: settings),
        runtime=types.SimpleNamespace(context={"currentWorkspaceId": "ws"}),
        lakehouse=types.SimpleNamespace(
            get=lambda name: types.SimpleNamespace(id="lh")
        ),
        credentials=types.SimpleNamespace(getToken=lambda audience: tokens.append(audience) or "token"),
        notebook=types.SimpleNamespace(exit=stop),
    )

    def fake_get(url, **kwargs):
        upn = url.split("/users/")[1].split("?")[0]
        return types.SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"id": object_id_for(user_by_upn[upn])},
        )

    fake_requests = types.ModuleType("requests")
    fake_requests.get = fake_get
    namespace = {
        "dry_run": dry_run,
        "notebookutils": notebookutils,
        "spark": types.SimpleNamespace(table=lambda name: FakeFrame(tables[name])),
        "print": lambda *args, **kwargs: None,
    }
    previous = sys.modules.get("requests")
    sys.modules["requests"] = fake_requests
    try:
        for cell in notebook_cells()[cells]:
            exec(cell, namespace)  # noqa: S102
    except SystemExit:
        pass
    finally:
        if previous is None:
            sys.modules.pop("requests")
        else:
            sys.modules["requests"] = previous
    return namespace, tokens, exits


@pytest.fixture(scope="module")
def notebook_roles() -> list[dict]:
    return run_notebook(dry_run=False, cells=slice(4))[0]["roles"]


def test_dry_run_computes_the_roles_without_any_token(notebook_roles):
    namespace, tokens, exits = run_notebook(dry_run=True, cells=slice(None))
    assert tokens == []
    assert json.loads(exits[0]) == {"status": "computed only", "roles": len(notebook_roles), "dry_run": True}
    assert [role["decisionRules"] for role in namespace["roles"]] == [role["decisionRules"] for role in notebook_roles]


def test_every_stage_leaves_the_roles_to_terraform():
    library = ROOT / "workspace" / "vl_settings.VariableLibrary"
    default = json.loads((library / "variables.json").read_text())["variables"]
    assert {item["name"]: item["value"] for item in default}["security_sync_dry_run"] is True
    for path in (library / "valueSets").glob("*.json"):
        overrides = json.loads(path.read_text())["variableOverrides"]
        assert {item["name"]: item["value"] for item in overrides}.get("security_sync_dry_run", True) is True


@pytest.fixture(scope="module")
def sales_db() -> sqlite3.Connection:
    rows = read_csv("sales.csv")
    columns = list(rows[0])
    connection = sqlite3.connect(":memory:")
    connection.execute("ATTACH DATABASE ':memory:' AS dbo")
    for table in ("main.sales", "dbo.sales"):
        connection.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
        connection.executemany(
            f"INSERT INTO {table} VALUES ({', '.join('?' for _ in columns)})",
            [tuple(row.values()) for row in rows],
        )
    return connection


def resolve_members(role: dict, users_by_group: dict[str, set[str]]) -> set[str]:
    members = set()
    for member in role["members"]["microsoftEntraMembers"]:
        object_id = member["objectId"]
        members |= users_by_group.get(object_id, {object_id.removeprefix("oid-")})
    return members


def effective_access(
    roles: list[dict], users_by_group: dict[str, set[str]], db: sqlite3.Connection
) -> dict:
    all_rows = {row[0] for row in db.execute("SELECT order_id FROM main.sales")}
    access = defaultdict(lambda: {"rows": set(), "columns": defaultdict(set)})
    for role in roles:
        rule = role["decisionRules"][0]
        tables = [path for path in rule["permission"][0]["attributeValueIncludedIn"]]
        constraints = rule.get("constraints", {})
        row_rules = {
            item["tablePath"]: item["value"] for item in constraints.get("rows", [])
        }
        column_rules = {
            item["tablePath"]: item["columnNames"]
            for item in constraints.get("columns", [])
        }
        sales_path = next(path for path in tables if path.endswith("/sales"))
        if sales_path in row_rules:
            query = row_rules[sales_path].replace("SELECT *", "SELECT order_id", 1)
            visible = {row[0] for row in db.execute(query)}
        else:
            visible = all_rows
        for user in resolve_members(role, users_by_group):
            access[user]["rows"] |= visible
            for path in tables:
                table = path.rsplit("/", 1)[1]
                access[user]["columns"][table] |= set(column_rules.get(path, ["*"]))
    return access


def normalise_columns(
    columns: dict[str, set[str]], full: dict[str, set[str]]
) -> dict[str, set[str]]:
    return {
        table: (full[table] if "*" in names else names)
        for table, names in columns.items()
    }


def test_dimension_values_match_sales():
    sales = read_csv("sales.csv")
    expected = {
        column: sorted({row[column] for row in sales})
        for column in ("company_code", "sales_org", "sales_office")
    }
    assert json.loads(DIMENSION_VALUES.read_text(encoding="utf-8")) == expected


def test_terraform_roles_grant_same_access_as_notebook(
    terraform_roles, notebook_roles, sales_db
):
    permissions = read_csv("TR_AUTH_PERMISSIONS.csv")
    mapped = {row["user_id"] for row in read_csv("user_directory.csv")}
    users_by_group = defaultdict(set)
    for row in permissions:
        if row["User-ID"] in mapped:
            users_by_group[group_object_id_for(row["Restriction"])].add(row["User-ID"])

    full = {
        "sales": {
            "order_id",
            "order_date",
            "company_code",
            "sales_org",
            "sales_office",
            "customer_id",
            "material_id",
            "quantity_kg",
            "net_sales_eur",
            "cost_of_sales_eur",
            "material_margin_eur",
        },
        "sales_agg": {
            "order_month",
            "company_code",
            "sales_org",
            "sales_office",
            "quantity_kg",
            "net_sales_eur",
            "cost_of_sales_eur",
            "material_margin_eur",
        },
    }
    from_terraform = effective_access(terraform_roles, users_by_group, sales_db)
    from_notebook = effective_access(notebook_roles, {}, sales_db)

    assert set(from_terraform) == set(from_notebook)
    for user in from_notebook:
        assert from_terraform[user]["rows"] == from_notebook[user]["rows"], user
        assert normalise_columns(
            from_terraform[user]["columns"], full
        ) == normalise_columns(from_notebook[user]["columns"], full), user


def test_unmapped_user_gets_no_role(terraform_roles):
    members = {
        member["objectId"]
        for role in terraform_roles
        for member in role["members"]["microsoftEntraMembers"]
    }
    assert object_id_for("USR0040") not in members


def test_kpi_rows_hide_cost_columns(terraform_roles):
    by_name = {role["name"]: role for role in terraform_roles}
    columns = {
        item["tablePath"]: item["columnNames"]
        for item in by_name["GovRDqSteward"]["decisionRules"][0]["constraints"][
            "columns"
        ]
    }
    assert "cost_of_sales_eur" not in columns["/Tables/dbo/sales"]
    assert "material_margin_eur" not in columns["/Tables/dbo/sales"]


def test_apply_roles_defaults_to_dry_run(terraform_roles):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "apply_roles", ROOT / "infra" / "governance" / "apply_roles.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    body = json.dumps({"value": terraform_roles})
    request = module.build_request(
        "ws",
        "lh",
        body,
        "token",
        dry_run=not module.parse_args(
            ["--workspace-id", "ws", "--lakehouse-id", "lh"]
        ).apply,
    )
    assert request.get_method() == "PUT"
    assert request.full_url.endswith(
        "/workspaces/ws/items/lh/dataAccessRoles?dryRun=true"
    )
    assert json.loads(request.data)["value"] == terraform_roles


def run_terraform(*args, stage=None):
    environment = {key: value for key, value in os.environ.items() if key != "TF_WORKSPACE"}
    if stage:
        environment["TF_WORKSPACE"] = stage
    return subprocess.run(
        ["terraform", *args],
        cwd=FIXTURE_DIR,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("stage", "directory"),
    [(None, "tests"), ("test", "stage_tests"), ("prod", "stage_tests")],
    ids=["dev", "test", "prod"],
)
def test_terraform_suite(stage, directory):
    if shutil.which("terraform") is None:
        pytest.skip("terraform is not installed")
    init = run_terraform("init", "-backend=false", "-input=false", "-no-color", f"-test-directory={directory}")
    assert init.returncode == 0, init.stderr
    result = run_terraform("test", "-no-color", f"-test-directory={directory}", stage=stage)
    assert result.returncode == 0, result.stdout + result.stderr


def test_customer_id_reaches_only_controlling(terraform_roles, notebook_roles):
    for roles, unrestricted in ((terraform_roles, "GovRControllingAll"), (notebook_roles, "ScopeControllingAll")):
        for role in roles:
            constraints = role["decisionRules"][0].get("constraints", {})
            columns = {name for item in constraints.get("columns", []) for name in item["columnNames"]}
            if role["name"] != unrestricted:
                assert columns and "customer_id" not in columns, role["name"]
