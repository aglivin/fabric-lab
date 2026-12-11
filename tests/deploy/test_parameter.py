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


def test_cooldown_wait_seconds_parsed_from_error():
    error = RuntimeError("Error Code: DeployCooldownBlock. Error Message: Please wait 78 second(s) before publishing again.")
    assert deploy.cooldown_seconds(error) == 78


def test_cooldown_wait_none_for_other_errors():
    assert deploy.cooldown_seconds(RuntimeError("MetadataValidationError")) is None


def test_publish_retries_after_cooldown(monkeypatch):
    calls = []
    sleeps = []

    def publish(workspace):
        calls.append(workspace)
        if len(calls) == 1:
            raise RuntimeError("DeployCooldownBlock. Please wait 3 second(s) before publishing again.")

    monkeypatch.setattr(deploy.time, "sleep", sleeps.append)
    deploy.publish_with_cooldown_retry(publish, "ws")
    assert len(calls) == 2
    assert sleeps == [8]


class FakePublishError(Exception):
    def __init__(self, errors):
        super().__init__("Failed to publish item(s)")
        self.errors = errors


def test_cooldown_read_from_aggregated_publish_error():
    error = FakePublishError([("udf_a", RuntimeError("DeployCooldownBlock. Please wait 78 second(s)")), ("udf_b", RuntimeError("DeployCooldownBlock. Please wait 12 second(s)"))])
    assert deploy.cooldown_seconds(error) == 78


def test_no_retry_when_any_failure_is_not_cooldown():
    error = FakePublishError([("udf_a", RuntimeError("DeployCooldownBlock. Please wait 78 second(s)")), ("nb", RuntimeError("MetadataValidationError"))])
    assert deploy.cooldown_seconds(error) is None


def make_repo(root, count):
    for index in range(count):
        item = root / f"item_{index}.Notebook"
        item.mkdir(parents=True)
        (item / ".platform").write_text("{}", encoding="utf-8")
    return root


def test_guard_rejects_nearly_empty_repo(tmp_path):
    with pytest.raises(RuntimeError, match="refusing to unpublish"):
        deploy.ensure_repo_populated(make_repo(tmp_path, deploy.MIN_PLATFORM_FILES - 1))


def test_guard_accepts_populated_repo(tmp_path):
    deploy.ensure_repo_populated(make_repo(tmp_path, deploy.MIN_PLATFORM_FILES))


def test_deploy_aborts_before_any_fabric_call_on_empty_repo(tmp_path):
    with pytest.raises(RuntimeError):
        deploy.deploy("dev", "ws", str(tmp_path))


def test_sql_database_is_not_deployed():
    assert "SQLDatabase" not in deploy.ITEM_TYPES


def test_only_types_limits_scope():
    assert deploy.item_types_in_scope(only_types=["GraphQLApi"]) == ["GraphQLApi"]


def test_exclude_types_removes_from_full_scope():
    scope = deploy.item_types_in_scope(exclude_types=["GraphQLApi"])
    assert "GraphQLApi" not in scope and "UserDataFunction" in scope
