import csv
import sys
from collections import defaultdict
from pathlib import Path

KPI_COLUMNS = {
    "COST_OF_SALES": "cost_of_sales_eur",
    "MATERIAL_MARGIN": "material_margin_eur",
}
CLS_OBJECTS = ("dbo.sales", "dbo.sales_agg", "dbo.V_SALES", "dbo.V_SALES_AGG")
FACT_VIEWS = ("V_SALES", "V_SALES_AGG", "V_DQ_RESULT", "V_DQ_KPI")
BASE_TABLES = {
    "V_SALES": ("sales",),
    "V_SALES_AGG": ("sales_agg",),
    "V_DQ_RESULT": ("dq_result", "dq_rule"),
    "V_DQ_KPI": ("dq_kpi",),
}
LOCK_FILE = "00_lock_generated.sql"
LOCKED_SCHEMA = "dbo"
AUTH_SCHEMA = "sec"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def group_members(memberships: list[dict[str, str]]) -> dict[str, set[str]]:
    members: dict[str, set[str]] = defaultdict(set)
    for row in memberships:
        members[row["Usergroup"]].add(row["User"])
    return members


def user_kpis(permissions: list[dict[str, str]]) -> dict[str, set[str]]:
    kpis: dict[str, set[str]] = defaultdict(set)
    for row in permissions:
        if row["Criterion"] == "KPI" and row["Operator"] == "EQ":
            kpis[row["User-ID"]].add(row["First Value"])
    return kpis


def denied_kpis_per_group(members: dict[str, set[str]], kpis: dict[str, set[str]]) -> dict[str, list[str]]:
    denied: dict[str, list[str]] = {}
    for group, users in sorted(members.items()):
        granted_to_all = set.intersection(*(kpis.get(user, set()) for user in users))
        denied[group] = sorted(kpi for kpi in KPI_COLUMNS if kpi not in granted_to_all)
    return denied


def cls_statements(denied: dict[str, list[str]]) -> list[str]:
    statements = []
    for group, kpis in denied.items():
        for kpi in kpis:
            for obj in CLS_OBJECTS:
                statements.append(f"DENY SELECT ON {obj}({KPI_COLUMNS[kpi]}) TO [{group}];")
    return statements


def fact_view_statements(fact_views: list[dict[str, str]], groups: list[str]) -> list[str]:
    allowed = {(row["Usergroup"], row["FactView"]) for row in fact_views}
    statements = []
    for group in groups:
        for view in FACT_VIEWS:
            verb = "GRANT" if (group, view) in allowed else "DENY"
            statements.append(f"{verb} SELECT ON dbo.{view} TO [{group}];")
    return statements


def base_table_statements(fact_views: list[dict[str, str]], groups: list[str]) -> list[str]:
    allowed = {(row["Usergroup"], row["FactView"]) for row in fact_views}
    return [
        f"DENY SELECT ON dbo.{table} TO [{group}];"
        for group in groups
        for view in FACT_VIEWS
        if (group, view) not in allowed
        for table in BASE_TABLES[view]
    ]


def lock_statements(groups: list[str]) -> list[str]:
    return [f"DENY SELECT ON SCHEMA::{LOCKED_SCHEMA} TO [{group}];" for group in groups]


def unlock_statements(groups: list[str]) -> list[str]:
    return [f"REVOKE SELECT ON SCHEMA::{LOCKED_SCHEMA} FROM [{group}];" for group in groups]


def auth_schema_statements(groups: list[str]) -> list[str]:
    return [f"DENY SELECT ON SCHEMA::{AUTH_SCHEMA} TO [{group}];" for group in groups]


def reader_groups(data_dir: Path) -> list[str]:
    return sorted(group_members(read_rows(data_dir / "TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv")))


def build_lock_sql(data_dir: Path) -> str:
    return "\n".join(lock_statements(reader_groups(data_dir))) + "\nGO\n"


def build_sql(data_dir: Path) -> str:
    members = group_members(read_rows(data_dir / "TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv"))
    kpis = user_kpis(read_rows(data_dir / "TR_AUTH_PERMISSIONS.csv"))
    fact_views = read_rows(data_dir / "TR_AUTH_PERMISSIONS_FACT_VIEW.csv")
    statements = cls_statements(denied_kpis_per_group(members, kpis))
    statements += fact_view_statements(fact_views, sorted(members))
    statements += base_table_statements(fact_views, sorted(members))
    statements += auth_schema_statements(sorted(members))
    return "\n".join(statements) + "\nGO\n\n" + "\n".join(unlock_statements(sorted(members))) + "\nGO\n"


def main() -> None:
    data_dir = Path(sys.argv[1])
    out_file = Path(sys.argv[2])
    out_file.write_text(build_sql(data_dir), encoding="utf-8")
    (out_file.parent / LOCK_FILE).write_text(build_lock_sql(data_dir), encoding="utf-8")


if __name__ == "__main__":
    main()
