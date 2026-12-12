import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "ops" / "git_sync_branch.sh"
ITEMS = [
    "nb_01.Notebook",
    "vl_settings.VariableLibrary",
    "df_calendar.Dataflow",
    "pl_api_weather.DataPipeline",
    "pl_daily.DataPipeline",
    "act_dq_alert.Reflex",
    "udf_scope.UserDataFunction",
]
SYNCED = {f"workspace/{name}/.platform" for name in ITEMS[:4]}


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


def sync(repo, remote):
    subprocess.run(["bash", str(SCRIPT), remote.as_uri(), "HEAD"], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repos(tmp_path):
    repo, remote = tmp_path / "repo", tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    for name in ITEMS:
        item = repo / "workspace" / name
        item.mkdir(parents=True)
        (item / ".platform").write_text(name)
    (repo / "README.md").write_text("readme")
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "add")
    return repo, remote


def test_branch_has_only_items_that_git_integration_can_create(repos):
    repo, remote = repos
    sync(repo, remote)
    assert set(git(remote, "ls-tree", "-r", "--name-only", "fabric-git-sync").splitlines()) == SYNCED


def test_second_sync_adds_a_commit_on_top_and_skips_when_nothing_changed(repos):
    repo, remote = repos
    sync(repo, remote)
    first = git(remote, "rev-parse", "fabric-git-sync")
    sync(repo, remote)
    assert git(remote, "rev-parse", "fabric-git-sync") == first
    (repo / "workspace" / ITEMS[0] / ".platform").write_text("changed")
    git(repo, "commit", "-q", "-a", "-m", "change")
    sync(repo, remote)
    assert git(remote, "rev-parse", "fabric-git-sync^") == first
