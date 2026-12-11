import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

BYPASS_GROUP = "g-controlling-all"
DIMENSIONS = {"CompanyCode": "company_code", "SalesOrg": "sales_org", "SalesOffice": "sales_office"}


@lru_cache(maxsize=512)
def like_pattern(pattern: str) -> re.Pattern:
    translated = "".join(
        ".*" if char in "*%" else "." if char == "_" else re.escape(char) for char in pattern
    )
    return re.compile(translated, re.S)


def matches(operator: str, value: str, low: str | None, high: str | None) -> bool:
    if low is None:
        return False
    if operator == "EQ":
        return value == low
    if operator == "BT":
        return high is not None and low <= value <= high
    if operator == "CP":
        return like_pattern(low).fullmatch(value) is not None
    return False


@dataclass(frozen=True)
class AuthTables:
    user_ids_by_upn: dict[str, frozenset[str]]
    groups_by_user: dict[str, frozenset[str]]
    restrictions_by_user: dict[str, dict[str, tuple[dict, ...]]]

    @classmethod
    def from_rows(cls, user_directory, permissions, memberships) -> "AuthTables":
        user_ids = defaultdict(set)
        for row in user_directory:
            if row.get("upn") and row.get("user_id"):
                user_ids[row["upn"].lower()].add(row["user_id"])
        groups = defaultdict(set)
        for row in memberships:
            groups[row["User"]].add(row["Usergroup"])
        restrictions = defaultdict(lambda: defaultdict(list))
        for row in permissions:
            restrictions[row["User-ID"]][row["Restriction"]].append(row)
        return cls(
            user_ids_by_upn={upn: frozenset(ids) for upn, ids in user_ids.items()},
            groups_by_user={user: frozenset(names) for user, names in groups.items()},
            restrictions_by_user={
                user: {name: tuple(rows) for name, rows in by_name.items()}
                for user, by_name in restrictions.items()
            },
        )


def restriction_allows(rows: tuple[dict, ...], values: dict[str, str | None]) -> bool:
    if not any(row["Criterion"] in DIMENSIONS for row in rows):
        return False
    for criterion, column in DIMENSIONS.items():
        value = values.get(column)
        criterion_rows = [row for row in rows if row["Criterion"] == criterion]
        if value is None or not criterion_rows:
            continue
        if not any(
            matches(row["Operator"], value, row.get("First Value"), row.get("Second Values"))
            for row in criterion_rows
        ):
            return False
    return True


def user_allows(tables: AuthTables, user_id: str, values: dict[str, str | None]) -> bool:
    if BYPASS_GROUP in tables.groups_by_user.get(user_id, frozenset()):
        return True
    return any(
        restriction_allows(rows, values) for rows in tables.restrictions_by_user.get(user_id, {}).values()
    )


def allowed(
    tables: AuthTables,
    upn: str,
    company_code: str | None,
    sales_org: str | None = None,
    sales_office: str | None = None,
) -> bool:
    values = {"company_code": company_code, "sales_org": sales_org, "sales_office": sales_office}
    return any(user_allows(tables, user_id, values) for user_id in tables.user_ids_by_upn.get(upn.lower(), ()))
