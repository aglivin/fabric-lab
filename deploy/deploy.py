import argparse
import re
import time
import sys
from pathlib import Path

ENVIRONMENTS = ("dev", "test", "prod")
ITEM_TYPES = [
    "VariableLibrary",
    "CopyJob",
    "Notebook",
    "Dataflow",
    "SparkJobDefinition",
    "DataPipeline",
    "SemanticModel",
    "Report",
    "Eventstream",
    "UserDataFunction",
    "GraphQLApi",
]
PARAMETER_FILE = Path(__file__).with_name("parameter.yml")
COOLDOWN_PATTERN = re.compile(r"DeployCooldownBlock.*?wait (\d+) second", re.DOTALL)
COOLDOWN_MARGIN_SECONDS = 5
MAX_COOLDOWN_RETRIES = 4
MIN_PLATFORM_FILES = 10


def cooldown_seconds(error):
    causes = [cause for _, cause in getattr(error, "errors", [])] or [error]
    waits = [COOLDOWN_PATTERN.search(str(cause)) for cause in causes]
    if not all(waits):
        return None
    return max(int(match.group(1)) for match in waits)


def publish_with_cooldown_retry(publish, workspace):
    for _ in range(MAX_COOLDOWN_RETRIES):
        try:
            return publish(workspace)
        except Exception as error:
            wait = cooldown_seconds(error)
            if wait is None:
                raise
            time.sleep(wait + COOLDOWN_MARGIN_SECONDS)
    return publish(workspace)


def ensure_repo_populated(repo_dir):
    found = sum(1 for _ in Path(repo_dir).rglob(".platform"))
    if found < MIN_PLATFORM_FILES:
        raise RuntimeError(
            f"{repo_dir} has {found} .platform files, fewer than {MIN_PLATFORM_FILES}; refusing to unpublish orphans"
        )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Deploy Fabric items with fabric-cicd")
    parser.add_argument("--environment", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--workspace-id", required=True)
    parser.add_argument("--repo-dir", default="workspace")
    return parser.parse_args(argv)


def deploy(environment, workspace_id, repo_dir):
    ensure_repo_populated(repo_dir)
    from azure.identity import AzureCliCredential
    from fabric_cicd import FabricWorkspace, publish_all_items, unpublish_all_orphan_items

    workspace = FabricWorkspace(
        workspace_id=workspace_id,
        environment=environment,
        repository_directory=repo_dir,
        item_type_in_scope=ITEM_TYPES,
        token_credential=AzureCliCredential(),
        parameter_file_path=str(PARAMETER_FILE),
    )
    publish_with_cooldown_retry(publish_all_items, workspace)
    unpublish_all_orphan_items(workspace)


def main(argv=None):
    args = parse_args(argv)
    deploy(args.environment, args.workspace_id, args.repo_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
