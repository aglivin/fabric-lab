import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GITHUB_PR = ROOT / ".github" / "workflows" / "pr.yml"
ADO_PR = ROOT / "pipelines" / "pr.yml"
POST_DEPLOY_SUITES = {"integration"}
SHA_PINNED = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def infra_stacks():
    return sorted(f"infra/{path.name}" for path in (ROOT / "infra").iterdir() if path.is_dir() and any(path.glob("*.tf")))


def expected_suites():
    found = [f"tests/{path.name}" for path in sorted((ROOT / "tests").iterdir()) if path.is_dir() and any(path.glob("test_*.py"))]
    return ["datagen/tests"] + [suite for suite in found if suite.split("/")[1] not in POST_DEPLOY_SUITES]


def github_workflow():
    return yaml.safe_load(GITHUB_PR.read_text())


def ado_pipeline():
    return yaml.safe_load(ADO_PR.read_text())


def ado_lists():
    return [match.group(1).split(",") for match in re.finditer(r"split\('([^']+)', ','\)", ADO_PR.read_text())]


def test_github_workflow_triggers_on_pull_request():
    triggers = github_workflow()[True]
    assert "pull_request" in triggers


def test_ado_pipeline_has_pr_trigger_and_no_ci_trigger():
    pipeline = ado_pipeline()
    assert pipeline["trigger"] == "none"
    assert "main" in pipeline["pr"]["branches"]["include"]


@pytest.mark.parametrize("stack", infra_stacks())
def test_github_matrix_covers_stack(stack):
    assert stack in github_workflow()["jobs"]["terraform"]["strategy"]["matrix"]["stack"]


@pytest.mark.parametrize("stack", infra_stacks())
def test_ado_covers_stack(stack):
    assert any(stack in values for values in ado_lists())


def test_github_matrix_has_no_unknown_stack():
    assert set(github_workflow()["jobs"]["terraform"]["strategy"]["matrix"]["stack"]) <= set(infra_stacks())


@pytest.mark.parametrize("suite", expected_suites())
def test_github_matrix_covers_suite(suite):
    assert suite in github_workflow()["jobs"]["pytest"]["strategy"]["matrix"]["suite"]


@pytest.mark.parametrize("suite", expected_suites())
def test_ado_covers_suite(suite):
    assert any(suite in values for values in ado_lists())


def test_github_pytest_step_uses_matrix_suite():
    steps = github_workflow()["jobs"]["pytest"]["steps"]
    assert any("pytest" in step.get("run", "") and "matrix.suite" in step["run"] for step in steps)


def test_github_runs_terraform_fmt_init_validate():
    commands = " ".join(step.get("run", "") for step in github_workflow()["jobs"]["terraform"]["steps"])
    assert "terraform fmt -check" in commands
    assert "terraform init -backend=false" in commands
    assert "terraform validate" in commands


def test_github_secret_scan_is_pinned_and_scans_history():
    steps = github_workflow()["jobs"]["secret-scan"]["steps"]
    uses = [step["uses"].split(" ")[0] for step in steps if "uses" in step]
    assert any(item.startswith("gitleaks/gitleaks-action@") for item in uses)
    assert any(step.get("with", {}).get("fetch-depth") == 0 for step in steps)


def test_github_actions_are_sha_pinned():
    for job in github_workflow()["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert SHA_PINNED.match(step["uses"]), step["uses"]


def test_github_workflow_has_read_only_permissions():
    assert github_workflow()["permissions"] == {"contents": "read"}


def test_dbt_parse_present_in_both():
    assert "dbt parse" in GITHUB_PR.read_text()
    assert "dbt parse" in ADO_PR.read_text()


WORKSPACE = ROOT / "workspace"


def item_folders():
    return sorted(path for path in WORKSPACE.iterdir() if path.is_dir() and "." in path.name)


def test_no_orphan_item_folder_without_platform():
    orphans = [path.name for path in item_folders() if not (path / ".platform").is_file()]
    assert orphans == []


def test_every_platform_file_belongs_to_item_folder():
    stray = [str(path.relative_to(WORKSPACE)) for path in WORKSPACE.glob("*/.platform") if "." not in path.parent.name]
    assert stray == []


def test_platform_files_are_valid_json():
    for folder in item_folders():
        json.loads((folder / ".platform").read_text())


MIRROR = ROOT / ".github" / "workflows" / "mirror-ado.yml"


def mirror_workflow():
    return yaml.safe_load(MIRROR.read_text())


def test_mirror_runs_on_push_to_main():
    assert mirror_workflow()[True]["push"]["branches"] == ["main"]


def test_mirror_actions_are_sha_pinned():
    for job in mirror_workflow()["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert SHA_PINNED.match(step["uses"].split(" ")[0]), step["uses"]


def test_mirror_push_is_plain_without_force():
    script = " ".join(step.get("run", "") for step in mirror_workflow()["jobs"]["mirror"]["steps"])
    assert "git" in script and " push " in script
    assert "--force" not in script and "+refs" not in script
