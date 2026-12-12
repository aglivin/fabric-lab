import importlib.util
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "workspace" / "warehouse"
DATA_DIR = ROOT / "data"
sys.path.insert(0, str(ROOT / "ops"))

import seed_env  # noqa: E402


def load_gen_grants():
    spec = importlib.util.spec_from_file_location("gen_grants", SQL_DIR / "gen_grants.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen_grants = load_gen_grants()


def applied_batches(fail_on=None):
    executed = []

    def execute(batch):
        if fail_on and fail_on in batch:
            raise RuntimeError(f"failed: {fail_on}")
        executed.append(batch)

    connection = MagicMock()
    connection.cursor.return_value.execute.side_effect = execute
    try:
        seed_env.apply_sql_files(connection, SQL_DIR)
    except RuntimeError:
        pass
    return "\n".join(executed)


def reader_groups():
    text = (SQL_DIR / "05_cls_factview_generated.sql").read_text(encoding="utf-8")
    return set(re.findall(r"^GRANT SELECT ON dbo\.\w+ TO \[([^\]]+)\];", text, re.M))


def test_generated_files_match_data():
    assert (SQL_DIR / "05_cls_factview_generated.sql").read_text(encoding="utf-8") == gen_grants.build_sql(DATA_DIR)
    assert (SQL_DIR / gen_grants.LOCK_FILE).read_text(encoding="utf-8") == gen_grants.build_lock_sql(DATA_DIR)


def test_lock_and_unlock_statements():
    assert gen_grants.lock_statements(["g-a", "g-b"]) == [
        "DENY SELECT ON SCHEMA::dbo TO [g-a];",
        "DENY SELECT ON SCHEMA::dbo TO [g-b];",
    ]
    assert gen_grants.unlock_statements(["g-a"]) == ["REVOKE SELECT ON SCHEMA::dbo FROM [g-a];"]


def test_every_reader_group_is_locked_before_the_policy_is_dropped():
    batches = applied_batches()
    first_drop = batches.index("DROP SECURITY POLICY")
    for group in reader_groups():
        assert batches.index(f"DENY SELECT ON SCHEMA::dbo TO [{group}];") < first_drop


def test_unlock_runs_after_policy_and_grants():
    batches = applied_batches()
    policy = batches.index("CREATE SECURITY POLICY")
    last_grant = max(match.start() for match in re.finditer(r"^GRANT SELECT ON dbo\.", batches, re.M))
    for group in reader_groups():
        unlock = batches.index(f"REVOKE SELECT ON SCHEMA::dbo FROM [{group}];")
        assert unlock > policy and unlock > last_grant


def test_auth_schema_stays_denied_after_the_seed():
    batches = applied_batches()
    for group in reader_groups():
        assert batches.index(f"DENY SELECT ON SCHEMA::sec TO [{group}];") > batches.index("CREATE SCHEMA sec")
    assert "REVOKE SELECT ON SCHEMA::sec" not in batches
    assert "GRANT SELECT ON SCHEMA::sec" not in batches


def test_policy_keeps_schema_binding_so_readers_need_no_rights_on_sec():
    text = (SQL_DIR / "03_rls.sql").read_text(encoding="utf-8")
    assert re.search(r"CREATE OR ALTER FUNCTION sec\.fn_scope.*?WITH SCHEMABINDING", text, re.DOTALL)
    assert "SCHEMABINDING = OFF" not in text.upper()


@pytest.mark.parametrize("failing", ["FROM lh_gold.dbo.sales_agg", "CREATE SECURITY POLICY", "GRANT UNMASK"])
def test_failed_reload_keeps_reader_groups_locked(failing):
    batches = applied_batches(fail_on=failing)
    assert "DENY SELECT ON SCHEMA::dbo TO" in batches
    assert "REVOKE SELECT ON SCHEMA::dbo" not in batches


def test_group_without_a_view_cannot_read_its_base_table():
    rows = [{"Usergroup": "g-a", "FactView": "V_SALES_AGG"}, {"Usergroup": "g-b", "FactView": "V_SALES"}]
    statements = gen_grants.base_table_statements(rows, ["g-a", "g-b"])
    assert "DENY SELECT ON dbo.sales TO [g-a];" in statements
    assert "DENY SELECT ON dbo.sales_agg TO [g-a];" not in statements
    assert "DENY SELECT ON dbo.sales TO [g-b];" not in statements
    for table in ("dq_result", "dq_rule", "dq_kpi"):
        assert f"DENY SELECT ON dbo.{table} TO [g-a];" in statements


def test_every_base_table_of_a_view_is_listed():
    text = (SQL_DIR / "02_views.sql").read_text(encoding="utf-8")
    for view, tables in gen_grants.BASE_TABLES.items():
        body = re.search(rf"VIEW dbo\.{view} AS(.*?)\nGO", text, re.DOTALL).group(1)
        assert set(re.findall(r"(?:FROM|JOIN) dbo\.(\w+)", body)) == set(tables)
