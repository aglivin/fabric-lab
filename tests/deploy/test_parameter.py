import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy"))

import deploy  # noqa: E402

PLACEHOLDER = re.compile(r"00000000-0000-0000-0000-0000000000[0-9a-fA-F]{2}")
TARGET_ENVIRONMENTS = ("test", "prod")


def workspace_guids():
    found = set()
    for path in (ROOT / "workspace").rglob("*"):
        if not path.is_file() or path.name == ".platform":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found.update(g.lower() for g in PLACEHOLDER.findall(text))
    return found


def parameter_entries():
    document = yaml.safe_load((ROOT / "deploy" / "parameter.yml").read_text(encoding="utf-8"))
    return {entry["find_value"].lower(): entry["replace_value"] for entry in document["find_replace"]}


def test_parameter_covers_all_ids():
    entries = parameter_entries()
    missing = workspace_guids() - set(entries)
    assert not missing
    for guid in workspace_guids():
        for environment in TARGET_ENVIRONMENTS:
            assert entries[guid].get(environment), f"{guid} has no {environment} replacement"


def test_parse_args_accepts_valid_arguments():
    args = deploy.parse_args(["--environment", "test", "--workspace-id", "abc", "--repo-dir", "ws"])
    assert (args.environment, args.workspace_id, args.repo_dir) == ("test", "abc", "ws")


def test_parse_args_defaults_repo_dir():
    args = deploy.parse_args(["--environment", "prod", "--workspace-id", "abc"])
    assert args.repo_dir == "workspace"


def test_parse_args_rejects_unknown_environment():
    with pytest.raises(SystemExit):
        deploy.parse_args(["--environment", "staging", "--workspace-id", "abc"])


def test_parse_args_requires_workspace_id():
    with pytest.raises(SystemExit):
        deploy.parse_args(["--environment", "dev"])
