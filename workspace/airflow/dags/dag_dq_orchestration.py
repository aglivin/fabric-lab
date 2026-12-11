import time
from datetime import datetime

import requests
from airflow.decorators import dag, task
from airflow.hooks.base import BaseHook
from airflow.models import Variable

FABRIC_API = "https://api.fabric.microsoft.com/v1"
TOKEN_SCOPE = "https://api.fabric.microsoft.com/.default"
TERMINAL_STATES = {"Completed", "Failed", "Cancelled", "Deduped"}
POLL_SECONDS = 30


def fabric_token() -> str:
    connection = BaseHook.get_connection("fabric_sp")
    tenant_id = connection.extra_dejson["tenant_id"]
    response = requests.post(
        f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token",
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


@dag(
    dag_id="dq_orchestration",
    schedule="0 5 * * *",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    tags=["fabric", "pl_daily"],
)
def dq_orchestration():
    @task
    def run_pl_daily() -> str:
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
        status_url = start.headers["Location"]
        while True:
            state = requests.get(status_url, headers=headers, timeout=30).json()
            if state["status"] in TERMINAL_STATES:
                break
            time.sleep(POLL_SECONDS)
        if state["status"] != "Completed":
            raise RuntimeError(f"pl_daily ended as {state['status']}: {state.get('failureReason')}")
        return state["id"]

    run_pl_daily()


dq_orchestration()
