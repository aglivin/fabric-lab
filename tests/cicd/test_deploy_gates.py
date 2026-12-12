from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
MAIN_ONLY = "github.ref == 'refs/heads/main'"


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def test_deploy_runs_integration_between_test_and_prod():
    jobs = workflow("deploy.yml")["jobs"]
    assert jobs["integration"]["uses"] == "./.github/workflows/integration.yml"
    assert jobs["integration"]["needs"] == "test"
    assert set(jobs["prod"]["needs"]) == {"test", "integration"}


def test_integration_job_gets_the_permissions_of_the_called_workflow():
    called = workflow("integration.yml")["permissions"]
    assert workflow("deploy.yml")["jobs"]["integration"]["permissions"] == called


def test_integration_is_called_or_dispatched_not_chained_after_deploy():
    triggers = workflow("integration.yml")[True]
    assert set(triggers) == {"workflow_call", "workflow_dispatch"}
    assert "workflow_run" not in str(workflow("integration.yml")["jobs"])


def test_deploy_triggers_on_data_changes():
    assert "data/**" in workflow("deploy.yml")[True]["push"]["paths"]


@pytest.mark.parametrize(
    ("name", "job"),
    [("deploy.yml", "test"), ("deploy.yml", "integration"), ("deploy.yml", "prod"), ("dbt.yml", "test"), ("dbt.yml", "prod")],
)
def test_environment_jobs_run_only_on_main(name, job):
    assert MAIN_ONLY in workflow(name)["jobs"][job]["if"]


def test_ado_deploy_runs_prod_only_from_main():
    text = (ROOT / "pipelines" / "deploy.yml").read_text()
    assert "eq(variables['Build.SourceBranch'], 'refs/heads/main')" in text
