import argparse
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

FABRIC_API = "https://api.fabric.microsoft.com/v1"
GOVERNANCE_DIR = Path(__file__).resolve().parent


def terraform_output(name: str) -> str:
    result = subprocess.run(
        ["terraform", f"-chdir={GOVERNANCE_DIR}", "output", "-raw", name],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def fabric_token() -> str:
    result = subprocess.run(
        [
            "az",
            "account",
            "get-access-token",
            "--resource",
            "https://api.fabric.microsoft.com",
            "--query",
            "accessToken",
            "-o",
            "tsv",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def build_request(
    workspace_id: str, lakehouse_id: str, body: str, token: str, dry_run: bool
) -> urllib.request.Request:
    query = urllib.parse.urlencode({"dryRun": str(dry_run).lower()})
    return urllib.request.Request(
        f"{FABRIC_API}/workspaces/{workspace_id}/items/{lakehouse_id}/dataAccessRoles?{query}",
        data=body.encode("utf-8"),
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PUT the Terraform-rendered OneLake roles to a lakehouse."
    )
    parser.add_argument("--workspace-id", required=True)
    parser.add_argument("--lakehouse-id", required=True)
    parser.add_argument(
        "--roles-file",
        type=Path,
        help="JSON body; default is terraform output data_access_roles_json",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the roles; without it the API runs with dryRun=true",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    body = (
        args.roles_file.read_text(encoding="utf-8")
        if args.roles_file
        else terraform_output("data_access_roles_json")
    )
    roles = json.loads(body)["value"]
    request = build_request(
        args.workspace_id,
        args.lakehouse_id,
        body,
        fabric_token(),
        dry_run=not args.apply,
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        print(
            json.dumps(
                {
                    "status": response.status,
                    "roles": len(roles),
                    "dry_run": not args.apply,
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
