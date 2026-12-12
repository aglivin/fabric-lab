import argparse
import sys
import time

from fabric_auth import FABRIC_API, build_session

TERMINAL = {"Completed", "Failed", "Cancelled", "Deduped"}
JOB_TYPES = {
    "pipeline": "Pipeline",
    "notebook": "RunNotebook",
    "sparkjob": "sparkjob",
}


def paged(session, url, params=None):
    params = dict(params or {})
    while True:
        response = session.get(url, params=params)
        response.raise_for_status()
        body = response.json()
        yield from body["value"]
        token = body.get("continuationToken")
        if not token:
            return
        params["continuationToken"] = token


def find_item(session, workspace_id, display_name, item_type):
    for item in paged(session, f"{FABRIC_API}/workspaces/{workspace_id}/items", {"type": item_type}):
        if item["displayName"] == display_name:
            return item["id"]
    raise LookupError(f"{item_type} {display_name} not found in {workspace_id}")


def find_workspace(session, display_name):
    for workspace in paged(session, f"{FABRIC_API}/workspaces"):
        if workspace["displayName"] == display_name:
            return workspace["id"]
    raise LookupError(f"workspace {display_name} not found")


def start_job(session, workspace_id, item_id, job_type, parameters=None):
    url = f"{FABRIC_API}/workspaces/{workspace_id}/items/{item_id}/jobs/instances"
    body = {"executionData": {"parameters": parameters}} if parameters else None
    response = session.post(url, params={"jobType": job_type}, json=body)
    response.raise_for_status()
    return response.headers["Location"]


def wait_for_job(session, location, interval=10, attempts=180, sleep=time.sleep):
    for _ in range(attempts):
        response = session.get(location)
        response.raise_for_status()
        body = response.json()
        if body["status"] in TERMINAL:
            return body
        sleep(interval)
    raise TimeoutError(location)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=sorted(JOB_TYPES))
    parser.add_argument("name")
    parser.add_argument("--workspace", default="ws-fabriclab-dev")
    args = parser.parse_args()
    session = build_session()
    workspace_id = find_workspace(session, args.workspace)
    item_type = {"pipeline": "DataPipeline", "notebook": "Notebook", "sparkjob": "SparkJobDefinition"}[args.kind]
    item_id = find_item(session, workspace_id, args.name, item_type)
    location = start_job(session, workspace_id, item_id, JOB_TYPES[args.kind])
    result = wait_for_job(session, location)
    print(f"{args.name}: {result['status']}")
    if result["status"] != "Completed":
        print(result.get("failureReason"))
        sys.exit(1)


if __name__ == "__main__":
    main()
