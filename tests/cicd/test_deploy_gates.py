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


@pytest.mark.parametrize("stage", ["test", "prod"])
def test_deploy_rebuilds_the_dbt_marts_after_the_seed(stage):
    job = workflow("deploy.yml")["jobs"][stage]
    runs = [step.get("run", "") for step in job["steps"]]
    seed = next(i for i, run in enumerate(runs) if "ops/seed_env.py" in run)
    build = next(i for i, run in enumerate(runs) if "dbt build" in run)
    assert build > seed
    assert job["env"]["DBT_TARGET"] == stage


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


def ado_pipeline(name):
    return (ROOT / "pipelines" / name).read_text()


def test_deploy_clones_the_full_history_to_know_its_own_items():
    for job in ("test", "prod"):
        checkout = workflow("deploy.yml")["jobs"][job]["steps"][0]
        assert checkout["with"]["fetch-depth"] == 0
    assert "fetchDepth: 0" in ado_pipeline("deploy.yml")


def test_ado_stages_use_their_own_service_connection():
    assert "azureSubscription: sc-fabric-lab-${{ stage }}" in ado_pipeline("deploy.yml")
    assert "azureSubscription: sc-fabric-lab-${{ stage }}" in ado_pipeline("dbt.yml")
    assert "sc-fabric-lab-cicd" not in ado_pipeline("deploy.yml")


def test_the_dev_identity_has_no_test_or_prod_subject():
    shared = (ROOT / "infra" / "bootstrap" / "apps.tf").read_text()
    assert "environment:test" not in shared and "environment:prod" not in shared


@pytest.mark.parametrize(
    ("name", "job", "environment"),
    [
        ("deploy.yml", "test", "test"),
        ("deploy.yml", "prod", "prod"),
        ("dbt.yml", "test", "test"),
        ("dbt.yml", "prod", "prod"),
        ("integration.yml", "test", "test"),
    ],
)
def test_stage_jobs_take_the_client_id_from_their_environment(name, job, environment):
    config = workflow(name)["jobs"][job]
    assert config["environment"] == environment
    login = next(step for step in config["steps"] if step.get("uses", "").startswith("azure/login@"))
    assert login["with"]["client-id"] == "${{ vars.AZURE_CLIENT_ID }}"


@pytest.mark.parametrize("name", ["deploy.yml", "dbt.yml"])
def test_ado_deploy_pipelines_start_only_by_hand(name):
    assert yaml.safe_load(ado_pipeline(name))["trigger"] == "none"
