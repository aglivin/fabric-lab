from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT / "workspace"
CELL_MARKER = "# CELL ********************"
METADATA_MARKER = "# METADATA ********************"


def notebook_cells(notebook):
    text = (WORKSPACE / notebook / "notebook-content.py").read_text(encoding="utf-8")
    return [chunk.split(METADATA_MARKER)[0].strip() for chunk in text.split(CELL_MARKER)[1:]]


def load_cell(notebook, defines):
    matches = [cell for cell in notebook_cells(notebook) if f"def {defines}(" in cell]
    assert len(matches) == 1, f"{notebook}: expected one cell defining {defines}"
    namespace = {"__name__": f"cell_{defines}"}
    exec(compile(matches[0], f"{notebook}:{defines}", "exec"), namespace)  # noqa: S102
    return namespace
