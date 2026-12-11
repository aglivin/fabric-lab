import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

DOMAIN = "aglivinngmail.onmicrosoft.com"
GROUPS = ["g-sales-at", "g-sales-de", "g-controlling-all", "g-dq-stewards", "g-viewers"]
KPIS = ["NET_SALES", "COST_OF_SALES", "MATERIAL_MARGIN"]
SALES_ORGS = {"AT01": "AT10", "DE01": "DE10", "DE02": "DE20", "CH01": "CH10", "PL01": "PL10", "US01": "US10"}
COMPANY_WEIGHTS = [3, 4, 2, 2, 2, 3]
OFFICES = sorted(f"{org}{n}" for org in SALES_ORGS.values() for n in (1, 2))
FACT_VIEWS = {
    "g-sales-at": ["V_SALES", "V_SALES_AGG"],
    "g-sales-de": ["V_SALES", "V_SALES_AGG"],
    "g-controlling-all": ["V_SALES", "V_SALES_AGG", "V_DQ_RESULT", "V_DQ_KPI"],
    "g-dq-stewards": ["V_DQ_RESULT", "V_DQ_KPI"],
    "g-viewers": ["V_SALES_AGG"],
}
FIRST_NAMES = ["anna", "ben", "clara", "david", "elena", "felix", "greta", "hugo", "iris", "jonas",
               "kira", "lukas", "mara", "nico", "olga", "paul", "rita", "simon", "tina", "viktor"]
LAST_NAMES = ["adler", "berger", "classen", "dorner", "eckert", "fuchs", "gruber", "haller", "imhof",
              "jaeger", "keller", "lorenz", "maier", "neumann", "obermann", "pichler", "quast",
              "reiter", "steiner", "thaler"]
DOMAINS = ["Sales", "Finance", "Master Data"]
ASSETS = [("sales", 0), ("sales_agg", 0), ("customer", 2), ("material", 2), ("cost_center", 1), ("dq_result", 1)]
RULE_TYPES = ["check_table", "condition", "reusable", "movement"]
RULE_FIELDS = ["order_id", "company_code", "net_sales_eur", "customer_id", "material_id", "order_date"]
OWNER_GROUPS = ["g-dq-stewards", "g-controlling-all", "g-sales-at", "g-sales-de"]
RUN_DAYS = 30
START_DATE = date(2024, 1, 1)
SALES_DAYS = 730


def make_users(rng: random.Random, n_users: int) -> pd.DataFrame:
    names = [(f, l) for f in FIRST_NAMES for l in LAST_NAMES]
    rng.shuffle(names)
    rows = [
        {"user_id": f"USR{i:04d}", "upn": f"{f}.{l}@{DOMAIN}", "display_name": f"{f.title()} {l.title()}"}
        for i, (f, l) in enumerate(names[:n_users], start=1)
    ]
    return pd.DataFrame(rows)


def make_memberships(rng: random.Random, user_ids: list[str]) -> pd.DataFrame:
    rows = [(user_ids[0], "g-viewers"), (user_ids[-1], "g-sales-at"), (user_ids[-2], "g-viewers")]
    for index, user_id in enumerate(user_ids[1:-2]):
        rows.append((user_id, GROUPS[index % len(GROUPS)]))
        if rng.random() < 0.2:
            rows.append((user_id, "g-viewers"))
    unique = sorted(set(rows))
    return pd.DataFrame(unique, columns=["User", "Usergroup"])


def group_rules(group: str, rng: random.Random) -> list[tuple[str, str, str, str, str]]:
    if group == "g-sales-at":
        return [("R_SALES_AT", "CompanyCode", "EQ", "AT01", ""), ("R_SALES_AT", "SalesOrg", "CP", "AT*", "")] + kpi_rules("R_SALES_AT", KPIS)
    if group == "g-sales-de":
        return [("R_SALES_DE", "CompanyCode", "BT", "DE01", "DE02"), ("R_SALES_DE", "SalesOrg", "CP", "DE*", "")] + kpi_rules("R_SALES_DE", KPIS[::2])
    if group == "g-controlling-all":
        return [("R_CONTROLLING_ALL", "CompanyCode", "CP", "*", "")] + kpi_rules("R_CONTROLLING_ALL", KPIS)
    if group == "g-dq-stewards":
        return [("R_DQ_STEWARD", "CompanyCode", "EQ", code, "") for code in ("CH01", "PL01")] + kpi_rules("R_DQ_STEWARD", KPIS[:1])
    low, high = sorted(rng.sample(OFFICES, 2))
    return [("R_VIEWER_OFFICE", "SalesOffice", "BT", low, high)] + kpi_rules("R_VIEWER_OFFICE", KPIS[:1])


def kpi_rules(restriction: str, kpis: list[str]) -> list[tuple[str, str, str, str, str]]:
    return [(restriction, "KPI", "EQ", kpi, "") for kpi in kpis]


def make_permissions(rng: random.Random, memberships: pd.DataFrame, user_ids: list[str]) -> pd.DataFrame:
    rows = []
    for user_id, group in memberships.itertuples(index=False):
        if user_id == user_ids[-2]:
            continue
        for restriction, criterion, operator, first, second in group_rules(group, rng):
            rows.append([user_id, restriction, criterion, operator, first, second, f"{group} access"])
    columns = ["User-ID", "Restriction", "Criterion", "Operator", "First Value", "Second Values", "Comment"]
    frame = pd.DataFrame(rows, columns=columns).sort_values(["User-ID", "Restriction", "Criterion", "First Value"], kind="stable")
    frame.insert(0, "Permission-ID", [f"PRM{i:05d}" for i in range(1, len(frame) + 1)])
    return frame.reset_index(drop=True)


def make_fact_views() -> pd.DataFrame:
    rows = [(group, view, f"{group} may open {view}") for group, views in FACT_VIEWS.items() for view in views]
    return pd.DataFrame(rows, columns=["Usergroup", "FactView", "Comment"])


def make_sales(rng: random.Random, n_sales: int) -> pd.DataFrame:
    companies = rng.choices(list(SALES_ORGS), weights=COMPANY_WEIGHTS, k=n_sales)
    rows = []
    for i, company in enumerate(companies, start=1):
        org = SALES_ORGS[company]
        quantity = round(rng.uniform(5, 2500), 1)
        net = round(quantity * rng.uniform(2.5, 14.0), 2)
        cost = round(net * rng.uniform(0.55, 0.82), 2)
        rows.append({
            "order_id": f"SO{i:07d}",
            "order_date": (START_DATE + timedelta(days=rng.randrange(SALES_DAYS))).isoformat(),
            "company_code": company,
            "sales_org": org,
            "sales_office": f"{org}{rng.choice((1, 2))}",
            "customer_id": f"C{rng.randrange(1, 401):05d}",
            "material_id": f"M{rng.randrange(1, 151):05d}",
            "quantity_kg": quantity,
            "net_sales_eur": net,
            "cost_of_sales_eur": cost,
            "material_margin_eur": round(net - cost, 2),
        })
    return pd.DataFrame(rows).sort_values(["order_date", "order_id"]).reset_index(drop=True)


def make_dq_domains() -> pd.DataFrame:
    return pd.DataFrame({"domain_id": [f"D{i}" for i in range(len(DOMAINS))], "domain_name": DOMAINS})


def make_dq_assets() -> pd.DataFrame:
    rows = [(f"A{i}", name, f"D{domain}") for i, (name, domain) in enumerate(ASSETS)]
    return pd.DataFrame(rows, columns=["asset_id", "asset_name", "domain_id"])


def make_dq_rules(rng: random.Random, assets: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for number, asset_id in enumerate(assets["asset_id"].tolist() * 3, start=1):
        rule_type = RULE_TYPES[number % len(RULE_TYPES)]
        field = rng.choice(RULE_FIELDS)
        rows.append({
            "rule_id": f"R{number:03d}",
            "asset_id": asset_id,
            "rule_type": rule_type,
            "field": field,
            "description": f"{rule_type} rule on {field}",
            "owner_group": OWNER_GROUPS[number % len(OWNER_GROUPS)],
        })
    return pd.DataFrame(rows)


def make_dq_results(rng: random.Random, rules: pd.DataFrame) -> pd.DataFrame:
    last_day = START_DATE + timedelta(days=SALES_DAYS - 1)
    rows = []
    for offset in range(RUN_DAYS):
        run_date = (last_day - timedelta(days=offset)).isoformat()
        for rule_id in rules["rule_id"]:
            for company in SALES_ORGS:
                checked = rng.randrange(800, 5000)
                rows.append([run_date, rule_id, company, checked, int(checked * rng.random() ** 4 * 0.1)])
    return pd.DataFrame(rows, columns=["run_date", "rule_id", "company_code", "records_checked", "records_failed"])


def make_dq_ownership(rng: random.Random, assets: pd.DataFrame, directory: pd.DataFrame) -> pd.DataFrame:
    upns = directory["upn"].tolist()
    rows = [(asset_id, rng.choice(upns), OWNER_GROUPS[0]) for asset_id in assets["asset_id"]]
    return pd.DataFrame(rows, columns=["asset_id", "owner_upn", "steward_group"])


def make_terraform_users(directory: pd.DataFrame, memberships: pd.DataFrame) -> pd.DataFrame:
    joined = memberships.merge(directory, left_on="User", right_on="user_id")
    result = joined[["upn", "display_name", "Usergroup"]].rename(columns={"Usergroup": "user_group"})
    return result.sort_values(["upn", "user_group"]).reset_index(drop=True)


def build_tables(seed: int, n_users: int, n_sales: int) -> dict[str, pd.DataFrame]:
    rng = random.Random(seed)
    users = make_users(rng, n_users)
    user_ids = users["user_id"].tolist()
    memberships = make_memberships(rng, user_ids)
    directory = users.iloc[:-1][["user_id", "upn"]].reset_index(drop=True)
    assets = make_dq_assets()
    rules = make_dq_rules(rng, assets)
    return {
        "TR_AUTH_PERMISSIONS": make_permissions(rng, memberships, user_ids),
        "TR_AUTH_PERMISSIONS_FACT_VIEW": make_fact_views(),
        "TR_AUTH_PERMISSIONS_USER_USERGROUPS": memberships,
        "user_directory": directory,
        "users": make_terraform_users(users.iloc[:-1], memberships),
        "sales": make_sales(rng, n_sales),
        "dq_domain": make_dq_domains(),
        "dq_data_asset": assets,
        "dq_rule": rules,
        "dq_result": make_dq_results(rng, rules),
        "dq_ownership": make_dq_ownership(rng, assets, directory),
    }


def generate(seed: int, out_dir: Path, n_users: int = 40, n_sales: int = 50000) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, frame in build_tables(seed, n_users, n_sales).items():
        csv_path = out_dir / f"{name}.csv"
        frame.to_csv(csv_path, index=False)
        frame.to_parquet(csv_path.with_suffix(".parquet"), index=False)
        paths[name] = csv_path
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--users", type=int, default=40)
    parser.add_argument("--sales", type=int, default=50000)
    args = parser.parse_args()
    generate(args.seed, args.out, args.users, args.sales)


if __name__ == "__main__":
    main()
