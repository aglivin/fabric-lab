import json
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
STYLE_PATH = HERE / "style.json"
SPECS_DIR = HERE / "specs"
FONT_FAMILY = '-apple-system, "system-ui", "Segoe UI", Inter, Roboto, sans-serif'


def num(value):
    return f"{value:.1f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def text_width(text, font_size, style):
    return style["fonts"]["char_width"] * font_size * len(text)


def room(width, style):
    return width - style["fonts"]["pad_left"] - style["fonts"]["pad_right"]


def fit_line(text, width, size, min_size, style):
    if text_width(text, size, style) <= room(width, style):
        return size, width
    if text_width(text, min_size, style) <= room(width, style):
        return min_size, width
    needed = text_width(text, min_size, style) + style["fonts"]["pad_left"] + style["fonts"]["pad_right"]
    return min_size, math.ceil(needed)


def fit_node(node, style):
    fonts = style["fonts"]
    title_size, width = fit_line(node["title"], node["w"], fonts["title"], fonts["min_title"], style)
    sub_size, width = fit_line(node.get("subtitle", ""), width, fonts["subtitle"], fonts["min_subtitle"], style)
    title_size, width = fit_line(node["title"], width, title_size, fonts["min_title"], style)
    return {**node, "w": width, "title_size": title_size, "sub_size": sub_size}


def resolve_color(color, style):
    return style["colors"].get(color, color)


def anchor(node, side):
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    return {
        "r": (x + w, y + h / 2),
        "l": (x, y + h / 2),
        "b": (x + w / 2, y + h),
        "t": (x + w / 2, y),
    }[side]


def pick_sides(a, b):
    if b["x"] >= a["x"] + a["w"] - 5:
        return "r", "l"
    if b["x"] + b["w"] <= a["x"] + 5:
        return "l", "r"
    if b["y"] > a["y"]:
        return "b", "t"
    return "t", "b"


def control(point, side, other, reach):
    x, y = point
    ox, oy = other
    if side in "rl":
        d = max(30, abs(ox - x) * reach)
        return (x + d if side == "r" else x - d, y)
    d = max(30, abs(oy - y) * reach)
    return (x, y + d if side == "b" else y - d)


def edge_path(edge, nodes):
    a, b = nodes[edge["from"]], nodes[edge["to"]]
    sides = edge.get("sides") or "".join(pick_sides(a, b))
    p1, p2 = anchor(a, sides[0]), anchor(b, sides[1])
    if "ctrl" in edge:
        c1, c2 = (edge["ctrl"][0], edge["ctrl"][1]), (edge["ctrl"][2], edge["ctrl"][3])
    else:
        c1, c2 = control(p1, sides[0], p2, 0.45), control(p2, sides[1], p1, 0.45)
    pts = [p1, c1, c2, p2]
    return "M{},{} C{},{} {},{} {},{}".format(*[num(float(v)) for p in pts for v in p])


def render_lane(lane, style):
    color = resolve_color(lane["color"], style)
    return (
        f'<rect x="{lane["x"]}" y="{lane["y"]}" width="{lane["w"]}" height="{lane["h"]}" rx="12" class="lanebg" '
        f'stroke="{color}" stroke-opacity="0.35"/>'
        f'<text x="{lane["x"] + 12}" y="{lane["y"] + 16}" class="lanelbl">{escape(lane["label"])}</text>'
    )


def render_node(node, style):
    color = resolve_color(node["color"], style)
    base = style["base_url"]
    tip = node.get("tip") or f'{node["title"]} — {node.get("subtitle", "")}'
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    title_y = y + 18 + (h - 44) / 2
    sub_y = y + 34 + (h - 44) * 0.75
    tx = x + style["fonts"]["pad_left"]
    title_attr = "" if node["title_size"] == style["fonts"]["title"] else f' font-size="{num(node["title_size"])}"'
    sub_attr = "" if node["sub_size"] == style["fonts"]["subtitle"] else f' font-size="{num(node["sub_size"])}"'
    return (
        f'<a href={quoteattr(base + node["href"])} target="_top"><title>{escape(tip)}</title>'
        f'<g class="node" data-id={quoteattr(node["id"])}>'
        f'<rect class="box" x="{x}" y="{y}" width="{w}" height="{h}" rx="9" stroke="{color}"/>'
        f'<rect x="{x}" y="{y + 8}" width="3" height="{h - 16}" rx="1.5" fill="{color}"/>'
        f'<text x="{tx}" y="{num(title_y)}" class="t"{title_attr}>{escape(node["title"])}</text>'
        f'<text x="{tx}" y="{num(sub_y)}" class="s"{sub_attr}>{escape(node.get("subtitle", ""))}</text>'
        f"</g></a>"
    )


def render_edges(spec, nodes, style):
    paths, dots = [], []
    for index, edge in enumerate(spec["edges"]):
        kind = style["kinds"][edge.get("kind", "default")]
        animated = edge.get("animated", True)
        classes = " ".join(part for part in ["edge", kind["class"], "anim" if animated else ""] if part)
        d = edge_path(edge, nodes)
        ends = f'data-f={quoteattr(edge["from"])} data-t={quoteattr(edge["to"])}'
        marker = f' marker-end="url(#arrow-{edge.get("kind", "default")})"' if style.get("arrows") else ""
        paths.append(f'<path d="{d}" class="{classes}" {ends}{marker}/>')
        if not animated:
            continue
        dur = 2.4 + 0.3 * (index % 8)
        for offset in (0.0, dur / 2):
            begin = f"-{num(round(offset, 2))}s" if offset else "0s"
            dots.append(
                f'<circle r="2.8" fill="{kind["dot"]}" opacity="0.9" {ends}>'
                f'<animateMotion dur="{num(round(dur, 2))}s" repeatCount="indefinite" begin="{begin}" path="{d}"/></circle>'
            )
    return "<g>" + "".join(paths) + '</g><g class="dots">' + "".join(dots) + "</g>"


def render_markers(style):
    if not style.get("arrows"):
        return ""
    markers = "".join(
        f'<marker id="arrow-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" '
        f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{kind["dot"]}"/></marker>'
        for name, kind in style["kinds"].items()
    )
    return f"<defs>{markers}</defs>"


def build(spec, style):
    width, height = spec["width"], spec["height"]
    nodes_list = [fit_node(node, style) for node in spec["nodes"]]
    nodes = {node["id"]: node for node in nodes_list}
    parts = [
        f'<svg viewBox="0 0 {width} {height}" aria-label={quoteattr(spec.get("aria", spec["name"]))} '
        f'xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
        "<style>" + "\n".join(style["css"]) + f"\nsvg{{font-family:{FONT_FAMILY}}}</style>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{style["background"]}" rx="{style["card_radius"]}"/>',
    ]
    parts.append(render_markers(style))
    parts += [render_lane(lane, style) for lane in spec.get("lanes", [])]
    parts += [
        f'<rect x="{f["x"]}" y="{f["y"]}" width="{f["w"]}" height="{f["h"]}" rx="12" class="frame"/>'
        for f in spec.get("frames", [])
    ]
    parts += [f'<text x="{t["x"]}" y="{t["y"]}" class="lanelbl">{escape(t["text"])}</text>' for t in spec.get("labels", [])]
    parts.append(render_edges(spec, nodes, style))
    parts.append("<g>" + "".join(render_node(node, style) for node in nodes_list) + "</g>")
    parts.append("</svg>")
    return "".join(parts) + "\n"


def main():
    style = json.loads(STYLE_PATH.read_text())
    for path in sorted(SPECS_DIR.glob("*.json")):
        spec = json.loads(path.read_text())
        out = HERE / f"{path.stem}.svg"
        out.write_text(build(spec, style))
        print(out.relative_to(HERE.parent.parent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
