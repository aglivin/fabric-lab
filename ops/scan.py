import argparse
import json
import time
from collections import Counter
from pathlib import Path

from fabric_auth import POWERBI_ADMIN_API, POWERBI_SCOPE, build_session

ITEM_KEYS = (
    "Lakehouse",
    "Warehouse",
    "Eventhouse",
    "KQLDatabase",
    "Notebook",
    "DataPipeline",
    "SemanticModel",
    "Report",
    "Dataflow",
    "Eventstream",
    "Reflex",
    "GraphQLApi",
    "SparkJobDefinition",
    "VariableLibrary",
)
BATCH_SIZE = 100
SCAN_PARAMS = {
    "lineage": "true",
    "datasourceDetails": "true",
    "datasetSchema": "true",
    "datasetExpressions": "true",
    "getArtifactUsers": "true",
}


def chunked(values, size=BATCH_SIZE):
    return [values[i : i + size] for i in range(0, len(values), size)]


def start_scan(session, workspace_ids, api):
    response = session.post(
        f"{api}/workspaces/getInfo",
        params=SCAN_PARAMS,
        json={"workspaces": workspace_ids},
    )
    response.raise_for_status()
    return response.json()["id"]


def wait_for_scan(session, scan_id, api, interval=5, attempts=60, sleep=time.sleep):
    for _ in range(attempts):
        response = session.get(f"{api}/workspaces/scanStatus/{scan_id}")
        response.raise_for_status()
        status = response.json()["status"]
        if status == "Succeeded":
            return
        if status == "Failed":
            raise RuntimeError(f"scan {scan_id} failed")
        sleep(interval)
    raise TimeoutError(f"scan {scan_id} did not finish")


def read_scan_result(session, scan_id, api):
    response = session.get(f"{api}/workspaces/scanResult/{scan_id}")
    response.raise_for_status()
    return response.json()


def scan_workspaces(session, workspace_ids, api, sleep=time.sleep):
    merged = {"workspaces": []}
    for batch in chunked(workspace_ids):
        scan_id = start_scan(session, batch, api)
        wait_for_scan(session, scan_id, api, sleep=sleep)
        merged["workspaces"].extend(read_scan_result(session, scan_id, api)["workspaces"])
    return merged


def summarize(result):
    items = Counter()
    principals = {}
    for workspace in result["workspaces"]:
        for key in ITEM_KEYS:
            items[key] += len(workspace.get(key, []))
        for user in workspace.get("users", []):
            identifier = user.get("emailAddress") or user.get("displayName") or user.get("graphId")
            principals.setdefault(identifier, set()).add(
                (workspace["name"], user.get("groupUserAccessRight"))
            )
    return {
        "workspaces": [workspace["name"] for workspace in result["workspaces"]],
        "items": {key: count for key, count in items.items() if count},
        "principals": {
            name: sorted(access) for name, access in sorted(principals.items(), key=lambda x: str(x[0]))
        },
    }


def print_summary(summary):
    print(f"workspaces: {len(summary['workspaces'])}")
    for name in summary["workspaces"]:
        print(f"  {name}")
    print("items by type:")
    for key, count in sorted(summary["items"].items()):
        print(f"  {key}: {count}")
    print(f"users and groups with access: {len(summary['principals'])}")
    for name, access in summary["principals"].items():
        print(f"  {name}: " + ", ".join(f"{ws}={right}" for ws, right in access))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="ops/out/scan.json")
    args = parser.parse_args()
    api = POWERBI_ADMIN_API
    session = build_session(POWERBI_SCOPE)
    response = session.get(f"{api}/workspaces/modified", params={"excludePersonalWorkspaces": "true"})
    response.raise_for_status()
    workspace_ids = [item["id"] for item in response.json()]
    result = scan_workspaces(session, workspace_ids, api)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print_summary(summarize(result))


if __name__ == "__main__":
    main()
