import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PIPELINES = sorted((ROOT / "pipelines").glob("*.yml"))
LOCKS = ["deploy/requirements", "ops/requirements", "pipelines/requirements-dbt"]
PINNED = re.compile(r"^([a-z0-9-]+)==[0-9][\w.]*( ; .+)?$")
DIRECT = re.compile(r"^[a-z0-9-]+")
DEPLOY_TOOLS = ("fabric-cicd", "azure-identity", "mssql-python", "dbt-fabric", "dbt-core")
CHECKSUM = re.compile(r"^[0-9a-f]{64}  \S+$")
PLATFORMS = {
    "uv": ["aarch64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-apple-darwin", "x86_64-unknown-linux-gnu"],
    "terraform": ["darwin_amd64", "darwin_arm64", "linux_amd64", "linux_arm64"],
    "gitleaks": ["darwin_arm64", "darwin_x64", "linux_arm64", "linux_x64"],
}


def lines(path):
    return (ROOT / path).read_text(encoding="utf-8").splitlines()


def tool_versions():
    return dict(line.split() for line in lines(".tool-versions"))


def workflow_steps(action):
    for path in WORKFLOWS:
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith(action):
                    yield path.name, step.get("with", {})


@pytest.mark.parametrize("lock", LOCKS)
def test_lock_pins_every_package_and_covers_the_direct_ones(lock):
    matches = [PINNED.match(line) for line in lines(f"{lock}.txt")]
    assert all(matches)
    locked = {match.group(1) for match in matches}
    assert {DIRECT.match(line).group() for line in lines(f"{lock}.in")} <= locked


@pytest.mark.parametrize("path", WORKFLOWS + PIPELINES, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_no_deploy_tool_is_installed_outside_the_locks(path):
    requested = re.findall(r"--with [\"']?([\w$().-]+)", path.read_text(encoding="utf-8"))
    assert not [name for name in requested if name.startswith(DEPLOY_TOOLS) or name.startswith("$")]


def test_github_and_ado_use_the_same_locks():
    github = "\n".join(path.read_text(encoding="utf-8") for path in WORKFLOWS)
    ado = "\n".join(path.read_text(encoding="utf-8") for path in PIPELINES)
    for lock in LOCKS:
        assert f"{lock}.txt" in github and f"{lock}.txt" in ado


def test_github_installs_the_pinned_uv():
    steps = list(workflow_steps("astral-sh/setup-uv@"))
    assert steps and all(options.get("version-file") == ".tool-versions" for _, options in steps)


def test_github_installs_the_pinned_terraform():
    steps = list(workflow_steps("hashicorp/setup-terraform@"))
    assert steps and all(options.get("terraform_version") == tool_versions()["terraform"] for _, options in steps)


def test_ado_tools_have_a_checksum_per_platform():
    entries = lines("pipelines/checksums.txt")
    assert all(CHECKSUM.match(entry) for entry in entries)
    archives = {entry.split()[1] for entry in entries}
    versions = tool_versions()
    expected = {f"uv-{platform}.tar.gz" for platform in PLATFORMS["uv"]}
    expected |= {f"terraform_{versions['terraform']}_{platform}.zip" for platform in PLATFORMS["terraform"]}
    expected |= {f"gitleaks_{versions['gitleaks']}_{platform}.tar.gz" for platform in PLATFORMS["gitleaks"]}
    assert archives == expected


def test_ado_never_pipes_a_download_into_a_shell():
    for path in PIPELINES:
        assert "curl" not in path.read_text(encoding="utf-8"), path.name


@pytest.mark.parametrize("name", ["deploy.yml", "dbt.yml"])
def test_ado_jobs_that_open_sql_connections_install_the_driver_libraries(name):
    text = (ROOT / "pipelines" / name).read_text(encoding="utf-8")
    assert "sqlDriver: true" in text
    assert "libltdl7" in (ROOT / "pipelines" / "setup-tools.yml").read_text(encoding="utf-8")
