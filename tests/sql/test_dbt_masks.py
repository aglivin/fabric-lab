import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DBT = ROOT / "dbt"
GOVERNANCE = DBT / "macros" / "governance"


def macro(file_name, macro_name):
    text = (GOVERNANCE / file_name).read_text(encoding="utf-8")
    return re.search(rf"{{% macro {macro_name}\(.*?endmacro", text, re.DOTALL).group(0)


def mart_columns(model_name):
    models = yaml.safe_load((DBT / "models" / "marts" / "_marts_models.yml").read_text(encoding="utf-8"))["models"]
    model = next(model for model in models if model["name"] == model_name)
    return {column["name"]: column for column in model["columns"]}


def test_mart_uses_the_same_mask_as_the_warehouse_table():
    ddm = (ROOT / "workspace" / "warehouse" / "04_ddm.sql").read_text(encoding="utf-8")
    column, mask = re.search(r"ALTER COLUMN (\w+) ADD MASKED WITH \(FUNCTION = '(.+)'\)", ddm).groups()
    assert mart_columns("fct_sales")[column]["config"]["meta"]["mask"] == mask


def test_every_rebuild_of_fct_sales_applies_the_mask():
    text = (DBT / "models" / "marts" / "fct_sales.sql").read_text(encoding="utf-8")
    assert re.search(r"post_hook=.*apply_column_masks\(\)", text)


def test_unlock_requires_the_masks():
    unlock = macro("lock_readers.sql", "unlock_readers")
    assert unlock.index("assert_column_masks()") < unlock.index("revoke select on schema::")


def test_internal_schemas_are_denied_with_the_grants():
    grants = macro("apply_kpi_grants.sql", "kpi_grants_sql")
    assert grants.index("internal_schemas()") < grants.index("deny select on schema::")


def test_other_marts_do_not_expose_customer_id():
    for path in (DBT / "models" / "marts").glob("*.sql"):
        if path.stem != "fct_sales":
            assert "customer_id" not in path.read_text(encoding="utf-8"), path.name
