import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DIAGRAMS = ROOT / "docs" / "diagrams"
sys.path.insert(0, str(DIAGRAMS))

import build  # noqa: E402

SVG_NS = "{http://www.w3.org/2000/svg}"
STYLE = json.loads((DIAGRAMS / "style.json").read_text())
SPECS = sorted((DIAGRAMS / "specs").glob("*.json"))
NAMES = ["architecture", "realtime", "terraform", "governance", "environments", "dbt"]


def spec_of(path):
    return json.loads(path.read_text())


def repo_path(href):
    assert href.startswith(STYLE["base_url"])
    return ROOT / href[len(STYLE["base_url"]):].split("/", 2)[2]


def node_groups(root):
    for anchor in root.iter(f"{SVG_NS}a"):
        group = anchor.find(f"{SVG_NS}g")
        yield anchor, group


def test_six_diagrams_exist():
    assert sorted(path.stem for path in SPECS) == sorted(NAMES)
    for name in NAMES:
        assert (DIAGRAMS / f"{name}.svg").is_file()


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_svg_parses(spec_path):
    ET.parse(DIAGRAMS / f"{spec_path.stem}.svg")


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_node_ids_unique(spec_path):
    ids = [node["id"] for node in spec_of(spec_path)["nodes"]]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_edges_reference_nodes(spec_path):
    spec = spec_of(spec_path)
    ids = {node["id"] for node in spec["nodes"]}
    assert all(edge["from"] in ids and edge["to"] in ids for edge in spec["edges"])


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_hrefs_exist_in_repo(spec_path):
    root = ET.parse(DIAGRAMS / f"{spec_path.stem}.svg").getroot()
    hrefs = [anchor.get("href") for anchor, _ in node_groups(root)]
    assert hrefs
    missing = [href for href in hrefs if not repo_path(href).exists()]
    assert not missing


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_href_kind_matches_path(spec_path):
    root = ET.parse(DIAGRAMS / f"{spec_path.stem}.svg").getroot()
    for anchor, _ in node_groups(root):
        href = anchor.get("href")
        kind = href[len(STYLE["base_url"]):].split("/", 1)[0]
        assert kind == ("tree" if repo_path(href).is_dir() else "blob")


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_text_fits_boxes(spec_path):
    root = ET.parse(DIAGRAMS / f"{spec_path.stem}.svg").getroot()
    fonts = STYLE["fonts"]
    defaults = {"t": fonts["title"], "s": fonts["subtitle"]}
    too_wide = []
    for _, group in node_groups(root):
        box = group.find(f"{SVG_NS}rect")
        width = float(box.get("width"))
        for text in group.findall(f"{SVG_NS}text"):
            size = float(text.get("font-size") or defaults[text.get("class")])
            if build.text_width(text.text or "", size, STYLE) > build.room(width, STYLE):
                too_wide.append(text.text)
    assert not too_wide


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_nodes_do_not_overlap(spec_path):
    nodes = [build.fit_node(node, STYLE) for node in spec_of(spec_path)["nodes"]]
    for index, a in enumerate(nodes):
        for b in nodes[index + 1:]:
            apart = (
                a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"]
                or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
            )
            assert apart, (a["id"], b["id"])


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_nodes_inside_canvas(spec_path):
    spec = spec_of(spec_path)
    for node in (build.fit_node(n, STYLE) for n in spec["nodes"]):
        assert node["x"] + node["w"] <= spec["width"]
        assert node["y"] + node["h"] <= spec["height"]


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_svg_matches_generator(spec_path):
    expected = build.build(spec_of(spec_path), STYLE)
    assert (DIAGRAMS / f"{spec_path.stem}.svg").read_text() == expected


def test_architecture_has_45_nodes():
    assert len(spec_of(DIAGRAMS / "specs" / "architecture.json")["nodes"]) == 45


def test_realtime_shows_live_numbers():
    text = (DIAGRAMS / "realtime.svg").read_text()
    assert "800 events" in text and "p50 0.43 s" in text and "p95 1.03 s" in text
