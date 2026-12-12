# CI/CD for the Fabric lab

This page describes how code moves from a developer to prod in this repo, on GitHub and on Azure DevOps (ADO).

## 1. Three deployment mechanisms

Microsoft documents two built-in ways to do CI/CD in Fabric: Git integration (source control, the "CI" half) and deployment pipelines (promotion, the "CD" half). It also supports a code-first path: the Fabric REST APIs, `fabric-cicd` and Terraform. This repo uses all three.

| Mechanism | Where in this repo | What it does | Use it for | Do not use it for |
|---|---|---|---|---|
| Fabric Git integration | `infra/release` (`fabric_workspace_git.dev`), `infra/devops` (`fabric_workspace_git.ado`) | Syncs one workspace with one branch and one folder (`/workspace`). Items are stored as folders with `.platform` and definition files | Developing in the Fabric UI, versioning item definitions, review of diffs | Promoting to test or prod. It has no parameterization and no stage rules |
| Fabric deployment pipelines | `infra/release` (`dp-fabriclab`, stages Development, Test, Production) | Copies items between workspaces inside Fabric. Deployment rules rewrite data sources and parameters per stage | UI-driven promotion, side-by-side comparison of stages, rules for data sources | Anything that must be reviewed as code, or run from CI without a UI user |
| `fabric-cicd` | `deploy/deploy.py`, `deploy/parameter.yml`, `.github/workflows/deploy.yml`, `pipelines/deploy.yml` | Python library. Publishes items from the repo folder `workspace/` to a target workspace and removes orphan items. `parameter.yml` rewrites ids per environment | The default path in this repo: main branch to test to prod, fully scripted, approval gates | Items that `fabric-cicd` does not support (see `ITEM_TYPES` in `deploy/deploy.py`) |

Other documented options: Fabric REST APIs (Git APIs and deployment pipeline APIs) for custom automation, the Fabric Terraform provider for workspaces, roles and item shells (used here in `infra/*`), and Fabric CLI. Terraform owns the workspaces, roles, connections and the deployment pipeline. It does not own item content.

Decision rule:

```mermaid
flowchart TD
    A[Change to item content] --> B{Who edits it?}
    B -->|Developer in Fabric UI| C[Git integration on dev workspace]
    B -->|Developer in an editor| D[Feature branch in git]
    C --> E[Commit to the bound branch]
    E --> F[PR to main]
    D --> F2[PR feature to main]
    F --> G[PR validation]
    F2 --> G
    G --> H[Merge to main]
    H --> I[fabric-cicd: test]
    I --> J[Approval]
    J --> K[fabric-cicd: prod]
    L[Infra: workspaces, roles, pipeline] --> M[Terraform in infra/*]
    N[Ad hoc UI promotion or comparison] --> O[Deployment pipeline dp-fabriclab]
```

Rules:

- One mechanism promotes to test and prod: `fabric-cicd`. Using the deployment pipeline UI in parallel creates drift between workspaces and git.
- The deployment pipeline `dp-fabriclab` stays as a read-only comparison tool and as a documented alternative.
- Never click **Deploy** to the Production stage of `dp-fabriclab`. It copies items without `deploy/parameter.yml` and without the seed order. Reason and recovery: [`infra/release/README.md`](../infra/release/README.md).
- Git integration is never bound to test or prod workspaces. Those receive items only through `fabric-cicd`.

## 2. Branching strategy

```mermaid
gitGraph
    commit id: "main"
    branch feature/dbt-model
    checkout feature/dbt-model
    commit id: "edit in editor"
    checkout main
    merge feature/dbt-model id: "PR + checks"
    commit id: "UI commit from dev workspace"
```

- `main` is protected: PR only, required checks, no direct push. In ADO, `infra/devops/repo.tf` sets the minimum reviewers and a build validation policy.
- Fabric Git integration in the dev workspace is optional: Terraform connects it only when `TF_VAR_github_pat` is set, and it is not connected now. When connected, it is bound to branch `main` (`infra/release/main.tf`, `fabric_workspace_git.dev`, `branch_name = "main"`, folder `/workspace`). A commit from the Fabric UI goes straight to `main`, so it must pass the branch rules of `main` or be pushed by a user with bypass rights.
- A dedicated branch `fabric-dev` is a possible change, not the current state. Its reason: UI commits would never touch `main`, and every UI change would go through a PR with checks. To switch, create `fabric-dev` from `main`, set `branch_name = "fabric-dev"` in `infra/release/main.tf`, and apply the stack. The ADO binding of the `ado` workspace takes its branch from `var.fabric_git_branch` (`infra/devops/variables.tf`).
- Alternative for several developers: one workspace per developer, each bound to its own branch (Microsoft's recommended model for teams). Use "Branch out to a new workspace" in the UI. Each developer merges through a PR.

How a UI commit reaches `main` today:

1. The developer edits an item in the dev workspace.
2. In Source control the developer commits. Fabric pushes to `main`.
3. The push triggers the deploy workflow (`.github/workflows/deploy.yml`) to test, then prod after approval.
4. Code changes made in an editor still go through a feature branch and a PR with validation. A failed check blocks the merge.

With a `fabric-dev` branch the flow would be: commit to `fabric-dev`, PR `fabric-dev` to `main` (`gh pr create --base main --head fabric-dev`), PR validation, merge, then Update in Source control in the dev workspace.

### Will the repo break?

Fabric can write content that does not pass our rules. Checks catch it before `main`.

| Risk | Check | Where |
|---|---|---|
| Item folder name does not match `.platform` type or displayName | `tests/items/test_items.py` | pytest job |
| Duplicate `logicalId` (two items collide on publish) | `test_logical_ids_unique` | pytest job |
| Broken JSON or Python in item definitions | `test_json_files_parse`, `test_python_files_compile` | pytest job |
| Orphan item folder without `.platform` | `tests/cicd/test_pr_validation.py` | pytest job |
| New id in an item that `parameter.yml` does not know | `tests/deploy/test_parameter.py` | pytest job |
| Broken report binding or field reference | `tests/reports/test_pbir.py` | pytest job |
| Terraform syntax, formatting, provider schema | `terraform fmt -check`, `init -backend=false`, `validate` for every `infra/*` stack | terraform job |
| dbt project does not parse | `dbt parse` when `dbt/dbt_project.yml` exists | dbt-parse job |
| Secret in the diff or history | gitleaks (action pinned by SHA) | secret-scan job |
| A new `infra/*` stack or `tests/*` suite not run by PR checks | `tests/cicd/test_pr_validation.py` | pytest job |

Orphan items in a workspace (items deleted from git but still in test or prod) are removed by `fabric-cicd` (`unpublish_all_orphan_items` in `deploy/deploy.py`). An item is removed only if its name was in `workspace/` at some point of the Git history (`item_names_in_git_history`). Items that users make stay, whatever their name. The deploy needs a full clone (`fetch-depth: 0`) and stops on a shallow one. The check above covers the other direction: folders in git without `.platform`.

Merge conflicts on item definitions:

- Conflicts happen in `.platform`, notebook `.py` files and JSON definitions. Resolve them in git, never in the Fabric UI.
- Keep `logicalId` stable. Never regenerate it when you resolve a conflict: a changed `logicalId` makes Fabric treat the item as new and `fabric-cicd` creates a duplicate.
- Merge `main` into your feature branch before the PR. Then resolve and re-run the checks.
- If the dev workspace and the branch diverge, use "Update all" (git wins) or "Commit" (workspace wins). Choose on purpose, then open a PR.

Required checks (branch protection on `main`): `pytest` (all matrix legs), `terraform` (all legs), `dbt-parse`, `secret-scan`. In ADO, add `pipelines/pr.yml` as a build validation policy on `main`.

## 3. GitHub and Azure DevOps parity

| Topic | GitHub | Azure DevOps |
|---|---|---|
| PR validation | `.github/workflows/pr.yml`, `on: pull_request` | `pipelines/pr.yml`, attached as a build validation policy on `main` (the YAML `pr:` block works only for GitHub and Bitbucket repos) |
| Main CI | `.github/workflows/ci.yml` | `pipelines/ci.yml` |
| Deploy | `.github/workflows/deploy.yml`, on a push to `main` | `pipelines/deploy.yml`, started by hand. Only one system deploys a commit on its own, so two loads never run on one warehouse at the same time |
| Auth to Azure and Fabric | OIDC: `azure/login` with `id-token: write`, one app per stage (`fabric-lab-cicd-test`, `fabric-lab-cicd-prod`). No secret | Workload identity federation, one service connection per stage (`sc-fabric-lab-test`, `sc-fabric-lab-prod`), usable only from `main`. No secret |
| Environments and approvals | GitHub environments `test`, `prod`; required reviewers on `prod` | ADO environments `test`, `prod` (`infra/devops/environments.tf`); approval check on `prod` |
| Variables | GitHub variables `FABRIC_WS_TEST`, `FABRIC_WS_PROD`; `AZURE_CLIENT_ID` is set per environment (`test`, `prod`) and the repository value is the dev identity | Variable groups `fabric-lab-test`, `fabric-lab-prod` (`FABRIC_ENVIRONMENT`, `FABRIC_WS_ID`) |
| Secrets | Not needed with OIDC. Repository secrets only as a last resort | Not needed with WIF. Key Vault-linked variable group if one appears |
| Fabric Git integration | Supported (provider GitHub, connection `conn-github-fabric-lab`, PAT or app token) | Supported (provider AzureDevOps, automatic credentials, same Entra identity) |
| Hosted agents | `ubuntu-latest`, free minutes on public repos; 6 h job limit | Microsoft-hosted needs a parallel-job grant on new organizations; 6 h job limit on hosted, no limit on self-hosted |
| Self-hosted | Not used | Mac agent in pool `fabric-lab-local`, started with `scripts/ado-agent/agent.sh`; `pipelines/pool.yml` switches the pool |
| Pinning | Actions pinned by commit SHA with a version comment | Task versions (`AzureCLI@2`); tools installed by `pipelines/install-tool.sh`, checked against `pipelines/checksums.txt` |
| Tool versions | `.tool-versions` (uv, Terraform, tflint) | `.tool-versions` (uv, Terraform, gitleaks) |
| Python packages | `deploy/requirements.txt`, `ops/requirements.txt`, `pipelines/requirements-dbt.txt` | The same files |
| Concurrency | `concurrency:` group, cancel old PR runs | Pipeline runs queue; use exclusive lock on the environment |

Bump the Python packages in a PR: edit the `.in` file when a direct package changes, then run this command for each lock and let the PR and the test stage prove the new versions.

```sh
uv pip compile --universal --python-version 3.12 --no-header --no-annotate --upgrade \
  deploy/requirements.in -o deploy/requirements.txt
```

A new version in `.tool-versions` needs the matching SHA-256 values from the official release in `pipelines/checksums.txt`.

## 4. Promotion, parameterization, rollback, secrets

```mermaid
flowchart LR
    PR[PR merged to main] --> T[Deploy test]
    T --> TT[Post-deploy integration tests]
    TT --> A{Approval on prod}
    A --> P[Deploy prod]
    P --> R[(Rollback: revert PR)]
```

Promotion dev to test to prod:

- Dev is edited in the UI (Git integration). Test and prod are written only by `fabric-cicd` from the `main` commit.
- Both pipelines run `deploy/deploy.py --environment <env> --workspace-id <id> --repo-dir workspace`. The same commit goes to test first, then to prod after approval.

Parameterization:

- `deploy/parameter.yml` holds `find_replace` rules. The placeholder GUIDs stored in the items (for example `00000000-0000-0000-0000-000000000003` for `lh_gold`) become the real ids of the target workspace through `$items.<Type>.<name>.$id` and `$workspace.$id`.
- Every placeholder GUID must have a rule for each environment. `tests/deploy/test_parameter.py` enforces this.
- Values that differ per stage and are not ids (paths, thresholds, flags) belong in a Variable Library with one value set per stage (`dev`, `test`, `prod`). `fabric-cicd` activates the value set that matches the environment. Items read the library at run time, so the item definition stays identical across stages.
- Deployment pipeline rules are the UI equivalent. Do not mix them with `parameter.yml` for the same item.

Rollback:

1. Find the last good commit on `main`.
2. Open a PR that reverts the bad commits (`git revert`) and merge it.
3. The push starts the normal deploy to `test` and, after approval, to `prod`. `fabric-cicd` republishes the old definitions and removes the items that the revert deleted.

The deploy jobs run only on `main`, so a run on an older tag or branch is skipped.

Limits: data and lakehouse tables are not rolled back by a redeploy. Only item definitions are. Use Delta time travel for data.

SQL database `sqldb_app`: `ops/seed_env.py` creates missing objects and changes nothing that exists. It compares column names, types and nullability of the tables, and column names of the views, with `workspace/sqldb_app.SQLDatabase`. A difference fails the seed with the list of columns. Run the `ALTER` by hand in that stage, then run the deploy again. The check does not see changed constraints, defaults, indexes or the filter of a view.

Secrets policy:

- No secret in git, workflow files, variable groups or item definitions. gitleaks runs on every PR with full history.
- Pipelines authenticate by OIDC or workload identity federation. Ids (client id, tenant id, workspace ids) are not secrets and live in variables.
- The Git connection to GitHub is the only credential that Terraform may hold (`var.github_pat`, no default, from an environment variable). Prefer ADO with automatic credentials.
- Connection strings for real-time producers come from environment variables only.

## 5. Running tests

```mermaid
flowchart LR
    L[Local: uv run pytest] --> PRV[PR: pr.yml / pipelines/pr.yml]
    PRV --> D[Deploy to test]
    D --> I[Post-deploy integration tests]
    I --> U[Fabric UI: test notebook]
```

| Stage | What runs | Command or trigger | Needs Fabric |
|---|---|---|---|
| Local | All suites: `datagen/tests`, `tests/*` | `uv run --with-requirements deploy/requirements.txt --with pyyaml pytest -q` | No |
| Local, one suite | Example: item format | `uv run --with pyyaml pytest -q tests/items` | No |
| PR | Every suite as a matrix leg, terraform fmt and validate for every stack, dbt parse, gitleaks | `pr.yml` on `pull_request` | No |
| Post-deploy (integration) | `tests/integration` against the test workspace after `fabric-cicd` | `integration.yml` (phase 2, task P3) after the deploy to test | Yes |
| Fabric UI | A test notebook in the workspace (`workspace/nb_90_tests.Notebook`) that runs notebooks and asserts results | Run manually in the dev workspace | Yes |

PR checks need no Fabric access and no secrets. A fork PR can run them safely.

`tests/cicd/test_pr_validation.py` keeps the PR checks complete: it fails when an `infra/*` directory with `.tf` files or a `tests/*` suite is missing from the matrix in `pr.yml` or in `pipelines/pr.yml`. `tests/integration` is the only suite excluded, because it needs a deployed workspace. When you add a stack or a suite, add it to both files.
