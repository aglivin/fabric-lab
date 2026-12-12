import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
STACKS = {path.name for path in (ROOT / "infra").iterdir() if path.is_dir() and any(path.glob("*.tf"))}


def github_terraform_job():
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]["terraform"]


def test_github_ci_checks_every_stack():
    assert set(github_terraform_job()["strategy"]["matrix"]["stack"]) == {f"infra/{name}" for name in STACKS}


def test_ado_ci_checks_every_stack():
    text = (ROOT / "pipelines" / "ci.yml").read_text(encoding="utf-8")
    assert set(re.search(r"for stack in ([\w ]+); do", text).group(1).split()) == STACKS


def test_tflint_is_pinned_and_can_fail_the_job():
    steps = github_terraform_job()["steps"]
    assert not any(step.get("continue-on-error") for step in steps)
    setup = next(step for step in steps if step.get("uses", "").startswith("terraform-linters/setup-tflint@"))
    pinned = dict(line.split() for line in (ROOT / ".tool-versions").read_text(encoding="utf-8").splitlines())["tflint"]
    assert setup["with"]["tflint_version"] == f"v{pinned}"
    assert any("tflint" in step.get("run", "") for step in steps)


@pytest.mark.parametrize(
    "resource",
    [
        "fabric_workspace.lab",
        "fabric_lakehouse.lab",
        "fabric_warehouse.wh_gold",
        "fabric_eventhouse.eh_telemetry",
        "fabric_kql_database.kqldb_telemetry",
        "fabric_sql_database.sqldb_app",
    ],
)
def test_stateful_fabric_resources_cannot_be_destroyed(resource):
    source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "infra" / "fabric").glob("*.tf"))
    kind, name = resource.split(".")
    block = re.search(rf'^resource "{kind}" "{name}" {{\n(.*?)^}}', source, re.MULTILINE | re.DOTALL).group(1)
    assert re.search(r"lifecycle \{\s+prevent_destroy = true\s+\}", block)
