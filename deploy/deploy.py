import argparse
import sys
from pathlib import Path

ENVIRONMENTS = ("dev", "test", "prod")
ITEM_TYPES = [
    "VariableLibrary",
    "SQLDatabase",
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Deploy Fabric items with fabric-cicd")
    parser.add_argument("--environment", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--workspace-id", required=True)
    parser.add_argument("--repo-dir", default="workspace")
    return parser.parse_args(argv)


def deploy(environment, workspace_id, repo_dir):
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
    publish_all_items(workspace)
    unpublish_all_orphan_items(workspace)


def main(argv=None):
    args = parse_args(argv)
    deploy(args.environment, args.workspace_id, args.repo_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
