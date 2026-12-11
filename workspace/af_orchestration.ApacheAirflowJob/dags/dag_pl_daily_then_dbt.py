import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

import requests
from airflow.decorators import dag, task
from airflow.hooks.base import BaseHook
from airflow.models import Variable

FABRIC_API = "https://api.fabric.microsoft.com/v1"
TOKEN_SCOPE = "https://api.fabric.microsoft.com/.default"
TERMINAL_STATES = {"Completed", "Failed", "Cancelled", "Deduped"}
POLL_SECONDS = 30
DBT_PROJECT_DIR = Path(os.environ.get("DBT_PROJECT_DIR", Path(__file__).parent / "dbt"))
DBT_PROFILE = os.environ.get("DBT_PROFILE", "fabric_lab")
DBT_TARGET = os.environ.get("DBT_TARGET", "dev")

PROFILE_TEMPLATE = """{profile}:
  target: {target}
  outputs:
    {target}:
      type: fabric
      driver: "ODBC Driver 18 for SQL Server"
      server: "{{{{ env_var('FABRIC_WAREHOUSE_HOST') }}}}"
      port: 1433
      database: "{{{{ env_var('FABRIC_WAREHOUSE_DATABASE', 'wh_gold') }}}}"
      schema: "{{{{ env_var('FABRIC_WAREHOUSE_SCHEMA', 'dbo') }}}}"
      authentication: ServicePrincipal
      tenant_id: "{{{{ env_var('AZURE_TENANT_ID') }}}}"
      client_id: "{{{{ env_var('AZURE_CLIENT_ID') }}}}"
      client_secret: "{{{{ env_var('AZURE_CLIENT_SECRET') }}}}"
      threads: 4
"""


def env_only_profiles_yml(profile, target):
    folder = Path(tempfile.gettempdir()) / "fabric_lab_dbt_profiles"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "profiles.yml"
    path.write_text(PROFILE_TEMPLATE.format(profile=profile, target=target))
    return path


def fabric_token():
    connection = BaseHook.get_connection("fabric_sp")
    response = requests.post(
        f"https://login.microsoftonline.com/{connection.extra_dejson['tenant_id']}/oauth2/v2.0/token",
        data={
            "grant_type": "client_credentials",
            "client_id": connection.login,
            "client_secret": connection.password,
            "scope": TOKEN_SCOPE,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def wait_for_job(status_url, headers):
    while True:
        response = requests.get(status_url, headers=headers, timeout=30)
        if response.status_code == 429:
            time.sleep(int(response.headers.get("Retry-After", POLL_SECONDS)))
            continue
        response.raise_for_status()
        state = response.json()
        if state["status"] in TERMINAL_STATES:
            return state
        time.sleep(POLL_SECONDS)


def dbt_build_group():
    from cosmos import (
        DbtTaskGroup,
        ExecutionConfig,
        ProfileConfig,
        ProjectConfig,
        RenderConfig,
    )
    from cosmos.constants import TestBehavior

    return DbtTaskGroup(
        group_id="dbt_build",
        project_config=ProjectConfig(DBT_PROJECT_DIR),
        profile_config=ProfileConfig(
            profile_name=DBT_PROFILE,
            target_name=DBT_TARGET,
            profiles_yml_filepath=env_only_profiles_yml(DBT_PROFILE, DBT_TARGET),
        ),
        execution_config=ExecutionConfig(),
        render_config=RenderConfig(test_behavior=TestBehavior.AFTER_EACH),
        operator_args={"install_deps": True},
    )


@dag(
    dag_id="pl_daily_then_dbt",
    schedule="0 5 * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    tags=["fabric", "pl_daily", "dbt", "cosmos"],
)
def pl_daily_then_dbt():
    @task(retries=1)
    def run_pl_daily():
        workspace_id = Variable.get("fabric_workspace_id")
        pipeline_id = Variable.get("fabric_pl_daily_id")
        headers = {"Authorization": f"Bearer {fabric_token()}"}
        start = requests.post(
            f"{FABRIC_API}/workspaces/{workspace_id}/items/{pipeline_id}/jobs/instances",
            params={"jobType": "Pipeline"},
            headers=headers,
            timeout=30,
        )
        start.raise_for_status()
        state = wait_for_job(start.headers["Location"], headers)
        if state["status"] != "Completed":
            raise RuntimeError(f"pl_daily ended as {state['status']}: {state.get('failureReason')}")
        return state["id"]

    pipeline_run = run_pl_daily()
    if (DBT_PROJECT_DIR / "dbt_project.yml").is_file():
        pipeline_run >> dbt_build_group()


pl_daily_then_dbt()
