import os
import pandas as pd
import pytest

from datagen.generate import generate

DOMAIN = "@aglivinngmail.onmicrosoft.com"
GROUPS = {"g-sales-at", "g-sales-de", "g-controlling-all", "g-dq-stewards", "g-viewers"}
PERMISSION_COLUMNS = [
    "Permission-ID", "User-ID", "Restriction", "Criterion",
    "Operator", "First Value", "Second Values", "Comment",
]


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    return generate(42, tmp_path_factory.mktemp("data"), n_sales=2000)


@pytest.fixture(scope="module")
def tables(paths):
    return {name: pd.read_csv(path, dtype=str, keep_default_na=False) for name, path in paths.items() if path.suffix == ".csv"}


def test_deterministic_by_seed(tmp_path):
    a = generate(7, tmp_path / "a", n_sales=500)
    b = generate(7, tmp_path / "b", n_sales=500)
    c = generate(8, tmp_path / "c", n_sales=500)
    for name in a:
        assert a[name].read_bytes() == b[name].read_bytes()
    assert a["sales"].read_bytes() != c["sales"].read_bytes()


def test_parquet_copy_per_table(paths):
    tables = [name for name in paths if not name.endswith(".parquet") and name != "users"]
    for name in tables:
        assert paths[name].with_suffix(".parquet").exists()


def test_three_datasphere_tables_exact_columns(tables):
    assert list(tables["TR_AUTH_PERMISSIONS"].columns) == PERMISSION_COLUMNS
    assert list(tables["TR_AUTH_PERMISSIONS_FACT_VIEW"].columns) == ["Usergroup", "FactView", "Comment"]
    assert list(tables["TR_AUTH_PERMISSIONS_USER_USERGROUPS"].columns) == ["User", "Usergroup"]


def test_five_groups_exactly(tables):
    assert set(tables["TR_AUTH_PERMISSIONS_USER_USERGROUPS"]["Usergroup"]) == GROUPS
    assert set(tables["TR_AUTH_PERMISSIONS_FACT_VIEW"]["Usergroup"]) == GROUPS


def test_fact_views_are_gold_views(tables):
    views = set(tables["TR_AUTH_PERMISSIONS_FACT_VIEW"]["FactView"])
    assert views == {"V_SALES", "V_SALES_AGG", "V_DQ_RESULT", "V_DQ_KPI"}


def test_permission_domains(tables):
    perms = tables["TR_AUTH_PERMISSIONS"]
    assert set(perms["Criterion"]) == {"CompanyCode", "SalesOrg", "SalesOffice", "KPI"}
    assert set(perms["Operator"]) <= {"EQ", "BT", "CP"}
    assert perms["User-ID"].str.fullmatch(r"USR\d{4}").all()
    assert perms["Permission-ID"].is_unique
    kpis = set(perms.loc[perms["Criterion"] == "KPI", "First Value"])
    assert kpis == {"NET_SALES", "COST_OF_SALES", "MATERIAL_MARGIN"}


def test_between_operator_rows(tables):
    perms = tables["TR_AUTH_PERMISSIONS"]
    bt = perms[perms["Operator"] == "BT"]
    assert len(bt) > 0
    assert (bt["Second Values"] != "").all()
    assert (bt["First Value"] <= bt["Second Values"]).all()


def test_cp_pattern(tables):
    perms = tables["TR_AUTH_PERMISSIONS"]
    cp = perms[perms["Operator"] == "CP"]
    assert len(cp) > 0
    assert cp["First Value"].str.contains("*", regex=False).all()
    assert "AT*" in set(cp["First Value"])


def test_every_mapped_user_in_a_group(tables):
    mapped = set(tables["user_directory"]["user_id"])
    grouped = set(tables["TR_AUTH_PERMISSIONS_USER_USERGROUPS"]["User"])
    assert mapped <= grouped


def test_exactly_one_user_without_mapping(tables):
    all_users = set(tables["TR_AUTH_PERMISSIONS_USER_USERGROUPS"]["User"])
    mapped = set(tables["user_directory"]["user_id"])
    assert len(all_users - mapped) == 1


def test_user_without_permission_rows_exists_in_groups(tables):
    mapped = set(tables["user_directory"]["user_id"])
    with_rows = set(tables["TR_AUTH_PERMISSIONS"]["User-ID"])
    assert len(mapped - with_rows) >= 1


def test_foreign_keys(tables):
    users = set(tables["TR_AUTH_PERMISSIONS_USER_USERGROUPS"]["User"])
    assert set(tables["TR_AUTH_PERMISSIONS"]["User-ID"]) <= users
    assert set(tables["user_directory"]["user_id"]) <= users
    sales = tables["sales"]
    rules, assets = tables["dq_rule"], tables["dq_data_asset"]
    assert set(assets["domain_id"]) <= set(tables["dq_domain"]["domain_id"])
    assert set(rules["asset_id"]) <= set(assets["asset_id"])
    assert set(rules["owner_group"]) <= GROUPS
    assert set(tables["dq_result"]["rule_id"]) <= set(rules["rule_id"])
    assert set(tables["dq_result"]["company_code"]) <= set(sales["company_code"])
    ownership = tables["dq_ownership"]
    assert set(ownership["asset_id"]) <= set(assets["asset_id"])
    assert set(ownership["owner_upn"]) <= set(tables["user_directory"]["upn"])
    assert set(ownership["steward_group"]) <= GROUPS


def test_rule_types(tables):
    assert set(tables["dq_rule"]["rule_type"]) == {"check_table", "condition", "reusable", "movement"}


def test_sales_shape(tables):
    sales = tables["sales"]
    assert list(sales.columns) == [
        "order_id", "order_date", "company_code", "sales_org", "sales_office", "customer_id",
        "material_id", "quantity_kg", "net_sales_eur", "cost_of_sales_eur", "material_margin_eur",
    ]
    assert sales["order_id"].is_unique
    assert set(sales["company_code"]) == {"AT01", "DE01", "DE02", "CH01", "PL01", "US01"}
    assert sales["order_date"].min() < "2024-02-01" and sales["order_date"].max() > "2025-11-30"
    net, cost, margin = (sales[c].astype(float) for c in ("net_sales_eur", "cost_of_sales_eur", "material_margin_eur"))
    assert ((net - cost - margin).abs() < 0.011).all()


def test_users_csv_for_terraform(tables):
    users = tables["users"]
    assert list(users.columns) == ["upn", "display_name", "user_group"]
    assert set(users["user_group"]) == GROUPS
    assert set(users["upn"]) == set(tables["user_directory"]["upn"])
    assert not users.duplicated().any()


def test_no_client_markers(paths):
    markers = tuple(m for m in os.environ.get("CLIENT_MARKERS", "").lower().split(",") if m)
    for path in paths.values():
        raw = path.read_bytes().lower()
        assert not any(m.encode() in raw for m in markers), path
    for name in ("user_directory", "users"):
        frame = pd.read_csv(paths[name])
        assert frame["upn"].str.endswith(DOMAIN).all()
