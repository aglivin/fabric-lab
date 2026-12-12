import argparse
import re
import subprocess
import sys
import time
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
DEV_ONLY_ITEM_TYPES = ["ApacheAirflowJob", "DataAgent", "KQLDashboard"]
MANUAL_ITEM_TYPES = ["Reflex", "SQLDatabase"]
NON_ITEM_FOLDERS = ["airflow", "kql", "warehouse"]
PARAMETER_FILE = Path(__file__).with_name("parameter.yml")
COOLDOWN_PATTERN = re.compile(r"DeployCooldownBlock.*?wait (\d+) second", re.DOTALL)
COOLDOWN_MARGIN_SECONDS = 5
MAX_COOLDOWN_RETRIES = 4
MAX_COOLDOWN_SECONDS = 300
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
            if wait > MAX_COOLDOWN_SECONDS:
                raise RuntimeError(f"Fabric asks to wait {wait} s, above the cap of {MAX_COOLDOWN_SECONDS} s; run the deploy again later") from error
            time.sleep(wait + COOLDOWN_MARGIN_SECONDS)
    return publish(workspace)


def ensure_repo_populated(repo_dir):
    found = sum(1 for _ in Path(repo_dir).rglob(".platform"))
    if found < MIN_PLATFORM_FILES:
        raise RuntimeError(
            f"{repo_dir} has {found} .platform files, fewer than {MIN_PLATFORM_FILES}; refusing to unpublish orphans"
        )


def git_output(folder, *args):
    command = ["git", "-C", str(folder), "-c", "core.quotepath=false", *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def item_names_in_git_history(repo_dir):
    if git_output(repo_dir, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise RuntimeError("The clone is shallow; fetch the full history so that the deploy knows which items it owns")
    added = git_output(repo_dir, "log", "--diff-filter=A", "--no-renames", "--relative", "--name-only", "--format=", "--", ":(glob)*/.platform")
    return {Path(line).parent.name.rsplit(".", 1)[0] for line in added.splitlines() if line}


def keep_items_outside(names):
    if not names:
        raise RuntimeError("Git history has no items; refusing to unpublish orphans")
    return rf"(?!(?:{'|'.join(re.escape(name) for name in sorted(names))})\Z)"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Deploy Fabric items with fabric-cicd")
    parser.add_argument("--environment", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--workspace-id", required=True)
    parser.add_argument("--repo-dir", default="workspace")
    parser.add_argument("--exclude-types", nargs="*", default=[], choices=ITEM_TYPES)
    parser.add_argument("--only-types", nargs="*", default=[], choices=ITEM_TYPES + DEV_ONLY_ITEM_TYPES)
    parser.add_argument("--no-unpublish", action="store_true")
    args = parser.parse_args(argv)
    if args.environment != "dev" and set(args.only_types) & set(DEV_ONLY_ITEM_TYPES):
        parser.error(f"{', '.join(DEV_ONLY_ITEM_TYPES)} are published to dev only")
    return args


def item_types_in_scope(exclude_types=(), only_types=()):
    selected = only_types or ITEM_TYPES
    return [t for t in ITEM_TYPES + DEV_ONLY_ITEM_TYPES if t in selected and t not in exclude_types]


def deploy(environment, workspace_id, repo_dir, exclude_types=(), unpublish=True, only_types=()):
    ensure_repo_populated(repo_dir)
    keep_regex = keep_items_outside(item_names_in_git_history(repo_dir)) if unpublish else None
    from azure.identity import AzureCliCredential
    from fabric_cicd import (
        FabricWorkspace,
        publish_all_items,
        unpublish_all_orphan_items,
    )

    workspace = FabricWorkspace(
        workspace_id=workspace_id,
        environment=environment,
        repository_directory=repo_dir,
        item_type_in_scope=item_types_in_scope(exclude_types, only_types),
        token_credential=AzureCliCredential(),
        parameter_file_path=str(PARAMETER_FILE),
    )
    publish_with_cooldown_retry(publish_all_items, workspace)
    if unpublish:
        unpublish_all_orphan_items(workspace, item_name_exclude_regex=keep_regex)


def main(argv=None):
    args = parse_args(argv)
    deploy(args.environment, args.workspace_id, args.repo_dir, args.exclude_types, not args.no_unpublish, args.only_types)
    return 0


if __name__ == "__main__":
    sys.exit(main())
