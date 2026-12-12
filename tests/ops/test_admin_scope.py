import csv
import shutil
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops"))

import admin_scope  # noqa: E402

DATA = ROOT / "data"
UPN = "owner@example.com"


def copy_of_data(folder):
    for name in admin_scope.scope_rows([]):
        shutil.copy(DATA / name, folder / name)
    return folder


def rows_of(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_only_human_admins_are_returned():
    session = MagicMock()
    session.get.return_value.json.return_value = {
        "value": [
            {"role": "Admin", "principal": {"type": "User", "userDetails": {"userPrincipalName": "Owner@Example.com"}}},
            {"role": "Admin", "principal": {"type": "ServicePrincipal"}},
            {"role": "Viewer", "principal": {"type": "User", "userDetails": {"userPrincipalName": "reader@example.com"}}},
        ]
    }
    assert admin_scope.workspace_admin_upns(session, "ws") == [UPN]


def test_admin_gets_the_same_rules_as_a_controlling_user(tmp_path):
    data = copy_of_data(tmp_path)
    assert admin_scope.add_admins(data, [UPN]) == 1
    permissions = rows_of(data / "TR_AUTH_PERMISSIONS.csv")
    columns = ("Restriction", "Criterion", "Operator", "First Value", "Second Values")

    def rules(user):
        return sorted(tuple(row[column] for column in columns) for row in permissions if row["User-ID"] == user)

    assert rules("ADM0001") == rules("USR0004")
    assert len({row["Permission-ID"] for row in permissions}) == len(permissions)
    assert rows_of(data / "user_directory.csv")[-1] == {"user_id": "ADM0001", "upn": UPN}
    assert rows_of(data / "TR_AUTH_PERMISSIONS_USER_USERGROUPS.csv")[-1] == {"User": "ADM0001", "Usergroup": "g-controlling-all"}


def test_known_user_is_not_added_twice(tmp_path):
    data = copy_of_data(tmp_path)
    admin_scope.add_admins(data, [UPN])
    before = {path.name: path.read_bytes() for path in data.iterdir()}
    assert admin_scope.add_admins(data, [UPN]) == 0
    assert {path.name: path.read_bytes() for path in data.iterdir()} == before
