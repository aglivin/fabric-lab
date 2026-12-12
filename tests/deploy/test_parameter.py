import logging
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy"))

import deploy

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


def test_default_scope_has_no_dev_only_types():
    assert deploy.item_types_in_scope() == deploy.ITEM_TYPES


def test_dev_only_types_are_refused_outside_dev():
    arguments = ["--workspace-id", "ws", "--only-types", "ApacheAirflowJob"]
    assert deploy.parse_args(["--environment", "dev", *arguments]).only_types == ["ApacheAirflowJob"]
    with pytest.raises(SystemExit):
        deploy.parse_args(["--environment", "test", *arguments])


def test_only_types_limits_scope():
    assert deploy.item_types_in_scope(only_types=["GraphQLApi"]) == ["GraphQLApi"]


def test_exclude_types_removes_from_full_scope():
    scope = deploy.item_types_in_scope(exclude_types=["GraphQLApi"])
    assert "GraphQLApi" not in scope and "UserDataFunction" in scope


def test_publish_fails_when_the_cooldown_is_above_the_cap(monkeypatch):
    sleeps = []

    def publish(workspace):
        raise RuntimeError("DeployCooldownBlock. Please wait 7200 second(s) before publishing again.")

    monkeypatch.setattr(deploy.time, "sleep", sleeps.append)
    with pytest.raises(RuntimeError, match="7200 s.*cap of 300 s"):
        deploy.publish_with_cooldown_retry(publish, "ws")
    assert sleeps == []


def test_cooldown_read_from_the_real_publish_error():
    exceptions = pytest.importorskip("fabric_cicd._common._exceptions")
    cause = RuntimeError("DeployCooldownBlock. Please wait 78 second(s) before publishing again.")
    error = exceptions.PublishError([("udf_scope", cause)], logging.getLogger("test"))
    assert deploy.cooldown_seconds(error) == 78


USER_NAMES = [
    "My Report",
    "rpt_finance",
    "nb_scratch",
    "rpt_My Report",
    "Report rpt_sales",
    "rpt-finance",
    "rptfinance",
    "nb",
    "Notebook 1",
    "pl_daily copy",
    "nb_03_gold (1)",
    "NB_scratch",
    "sales_dashboard",
    "Продажи",
    "rpt_sales\n",
    "",
]


def workspace_items():
    folders = [path for path in (ROOT / "workspace").iterdir() if (path / ".platform").is_file()]
    return [tuple(folder.name.rsplit(".", 1)) for folder in sorted(folders)]


def lab_filter():
    return deploy.keep_items_outside({name for name, _ in workspace_items()})


def orphans(deployed, repository):
    publisher = pytest.importorskip("fabric_cicd._items._base_publisher").ItemPublisher
    workspace = SimpleNamespace(deployed_items=deployed, repository_items=repository)
    return {
        item_type: set(publisher.get_orphaned_items(workspace, item_type, item_name_exclude_regex=lab_filter()))
        for item_type in deployed
    }


@pytest.mark.parametrize("name", [name for name, item_type in workspace_items() if item_type in deploy.ITEM_TYPES])
def test_unpublish_still_removes_a_lab_item_that_left_git(name):
    assert orphans({"Notebook": {name: None}}, {}) == {"Notebook": {name}}


@pytest.mark.parametrize("name", USER_NAMES)
def test_unpublish_keeps_items_that_users_made(name):
    assert orphans({"Report": {name: None}}, {}) == {"Report": set()}


def test_unpublish_keeps_lab_items_that_are_in_git():
    items = {"Report": {"rpt_sales": None}}
    assert orphans(items, items) == {"Report": set()}


def test_deploy_passes_the_user_item_filter_to_unpublish(monkeypatch):
    calls = []
    fabric_cicd = SimpleNamespace(
        FabricWorkspace=lambda **kwargs: "workspace",
        publish_all_items=lambda workspace: calls.append("publish"),
        unpublish_all_orphan_items=lambda workspace, **kwargs: calls.append(kwargs),
    )
    monkeypatch.setattr(deploy, "item_names_in_git_history", lambda repo_dir: {"rpt_sales"})
    monkeypatch.setitem(sys.modules, "fabric_cicd", fabric_cicd)
    monkeypatch.setitem(sys.modules, "azure.identity", SimpleNamespace(AzureCliCredential=lambda: None))
    deploy.deploy("test", "ws", str(ROOT / "workspace"))
    assert calls == ["publish", {"item_name_exclude_regex": deploy.keep_items_outside({"rpt_sales"})}]


def git(folder, *args):
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(folder), *identity, *args], check=True, capture_output=True)


@pytest.fixture
def repo_with_removed_item(tmp_path):
    repo = tmp_path / "repo"
    items = make_repo(repo / "workspace", 2)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "add")
    git(repo, "rm", "-q", "-r", "workspace/item_1.Notebook")
    git(repo, "commit", "-q", "-m", "remove")
    return items


def test_git_history_keeps_the_names_of_removed_items(repo_with_removed_item):
    assert deploy.item_names_in_git_history(repo_with_removed_item) == {"item_0", "item_1"}


def test_git_history_is_refused_in_a_shallow_clone(repo_with_removed_item, tmp_path):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo_with_removed_item.parent.as_uri(), str(clone)], check=True, capture_output=True)
    with pytest.raises(RuntimeError, match="shallow"):
        deploy.item_names_in_git_history(clone / "workspace")


def test_unpublish_is_refused_without_item_names():
    with pytest.raises(RuntimeError, match="refusing to unpublish"):
        deploy.keep_items_outside(set())


def test_every_item_type_is_deployed_or_listed_as_manual():
    found = {item_type for _, item_type in workspace_items()}
    assert found == set(deploy.ITEM_TYPES) | set(deploy.DEV_ONLY_ITEM_TYPES) | set(deploy.MANUAL_ITEM_TYPES)
    assert not set(deploy.ITEM_TYPES) & set(deploy.MANUAL_ITEM_TYPES)


def test_every_other_workspace_folder_is_listed():
    folders = {path.name for path in (ROOT / "workspace").iterdir() if path.is_dir() and not (path / ".platform").is_file()}
    assert folders == set(deploy.NON_ITEM_FOLDERS)
