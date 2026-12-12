import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOUR = (ROOT / "docs" / "site" / "index.html").read_text(encoding="utf-8")


def test_tour_links_exist_in_repo():
    paths = re.findall(r'"(?:blob|tree)/main/([^"`]+)"', TOUR)
    assert len(paths) > 20
    assert [path for path in paths if not (ROOT / path).exists()] == []


def test_tour_has_both_languages_in_every_step():
    steps = TOUR.count('{ id: "')
    assert steps == 13
    assert TOUR.count('bullets: { en: ["') == steps
    assert TOUR.count('], ru: ["') == 2 * steps


def test_tour_rules_match_the_auth_table():
    with open(ROOT / "data" / "TR_AUTH_PERMISSIONS.csv", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for user in ("USR0002", "USR0003", "USR0004"):
        block = re.search(rf"{user}: {{.*?rules: {{ (\w+): \[(.*)\] }} }}", TOUR)
        shown = [tuple(re.findall(r'"([^"]*)"', rule)) for rule in re.findall(r"\[([^\[\]]+)\]", block.group(2))]
        expected = [
            (row["Criterion"], row["Operator"], row["First Value"], row["Second Values"])
            for row in rows
            if row["User-ID"] == user and row["Restriction"] == block.group(1)
        ]
        assert sorted(shown) == sorted(expected)


def test_public_page_has_no_live_links():
    assert "const LIVE = {};" in TOUR
    assert "app.fabric.microsoft.com" not in TOUR
