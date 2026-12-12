import csv
import io
from pathlib import Path

from fabric_auth import FABRIC_API

USERGROUP = "g-controlling-all"
RESTRICTION = "R_CONTROLLING_ALL"
KPIS = ("COST_OF_SALES", "MATERIAL_MARGIN", "NET_SALES")
DIRECTORY_FILE = "user_directory.csv"


def workspace_admin_upns(session, workspace_id):
    response = session.get(f"{FABRIC_API}/workspaces/{workspace_id}/roleAssignments")
    response.raise_for_status()
    principals = [item["principal"] for item in response.json()["value"] if item["role"] == "Admin"]
    upns = [(principal.get("userDetails") or {}).get("userPrincipalName") for principal in principals]
    return sorted({upn.lower() for upn in upns if upn})


def scope_rows(upns):
    rows = {DIRECTORY_FILE: [], "TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv": [], "TR_AUTH_PERMISSIONS.csv": []}
    for number, upn in enumerate(upns, start=1):
        user = f"ADM{number:04d}"
        rows[DIRECTORY_FILE].append([user, upn])
        rows["TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv"].append([user, USERGROUP])
        rules = [("CompanyCode", "CP", "*"), *(("KPI", "EQ", kpi) for kpi in KPIS)]
        for rule, (criterion, operator, value) in enumerate(rules, start=1):
            rows["TR_AUTH_PERMISSIONS.csv"].append(
                [f"{user}R{rule}", user, RESTRICTION, criterion, operator, value, "", "workspace admin"]
            )
    return rows


def known_upns(data_dir):
    with open(Path(data_dir) / DIRECTORY_FILE, encoding="utf-8", newline="") as handle:
        return {row["upn"].lower() for row in csv.DictReader(handle)}


def append_rows(path, rows):
    content = path.read_text(encoding="utf-8")
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    separator = "" if content.endswith("\n") else "\n"
    path.write_text(content + separator + buffer.getvalue(), encoding="utf-8")


def add_admins(data_dir, upns):
    new = [upn for upn in upns if upn not in known_upns(data_dir)]
    if new:
        for name, rows in scope_rows(new).items():
            append_rows(Path(data_dir) / name, rows)
    return len(new)
