# infra

Six Terraform stacks. State is local (`terraform.tfstate` in each stack folder, ignored by git). Each stack reads the state of earlier stacks with `terraform_remote_state`. Resource list and provider coverage: [`docs/terraform.md`](../docs/terraform.md).

## Stacks in apply order

| # | Stack | Reads state of | What it creates |
|---|---|---|---|
| 1 | `bootstrap` | `devops` (optional, for the ADO federated credential) | Entra apps `fabric-terraform-user`, `fabric-lab-cicd` (dev and mirror), `fabric-lab-cicd-test` and `fabric-lab-cicd-prod` with service principals and GitHub OIDC credentials, groups `g-*`, test users from `testdata/users.csv` |
| 2 | `fabric` | `bootstrap` | Workspaces `dev`, `test`, `prod`, `ado` with workspace identity, roles, domain, lakehouses, warehouse, eventhouse and KQL database, SQL database, environment, Spark pool, variable library, connections |
| 3 | `release` | `fabric` | Deployment pipeline `dp-fabriclab`, folders, tags, a shortcut, and the GitHub connection and Git binding of the `dev` workspace to branch `main` (only when `github_pat` is set) |
| 4 | `governance` | `fabric` | One Entra group per restriction, OneLake security roles on `lh_gold`, workspace Viewer roles for usergroups. One Terraform workspace per stage: `default` = dev, `test`, `prod` ([usage](governance/README.md#usage)) |
| 5 | `azure` | `fabric` | Budget, policies, resource group, Azure SQL server and free database, ADLS Gen2 storage, Fabric connections, shortcut and mirrored database for one `fabric_stage` (default `dev`) |
| 6 | `devops` | `bootstrap`, `fabric` | Azure DevOps project, repo, branch policies, service connection, pipelines, environments `test` and `prod`, Git binding of the `ado` workspace |

`bootstrap` reads the `devops` state only if the file exists. Apply `bootstrap` again after `devops` to add the ADO federated credentials.

Set the client id of each stage app in its GitHub environment: `gh variable set AZURE_CLIENT_ID --env <stage> --body "<client id>"`. The ids are in `terraform -chdir=infra/bootstrap output stage_sps`.

## Sign-in

```sh
az login --tenant <tenant-id> --allow-no-subscriptions
az login --tenant <tenant-id> --allow-no-subscriptions --scope api://fabric_terraform_provider/.default
```

- `bootstrap` needs the first form. The Fabric provider (`fabric`, `release`, `governance`, `azure`, `devops`) needs the second.
- Admin portal, Tenant settings: enable "Service principals can use Fabric APIs" for `sg-fabric-api-principals` before the first `fabric` apply.
- `fabric` needs `-var 'capacity_display_name=<trial capacity name>'`.

## Plan and apply rule

Run in every stack, never with `-auto-approve`:

```sh
terraform init
terraform plan -input=false -out=tfplan
terraform apply tfplan
```

Read the plan before the apply. A second `terraform plan` must show `No changes`.

In `fabric`, workspaces, lakehouses, the warehouse, the eventhouse, the KQL database and the SQL database have `prevent_destroy`. A plan that removes or replaces one of them fails. To retire a stage on purpose, remove the `lifecycle` block in a reviewed PR first.

## Test user passwords

```sh
terraform -chdir=infra/bootstrap output -json user_passwords
```

Each user changes the password at the first sign-in (`force_password_change = true`).

## Check without a tenant

```sh
terraform fmt -check -recursive infra
terraform -chdir=infra/<stack> init -backend=false && terraform -chdir=infra/<stack> validate
```

CI runs this for `bootstrap` and `fabric` only (`.github/workflows/ci.yml`).

## Stack READMEs

- [`governance`](governance/README.md)
- [`azure`](azure/README.md)
- [`devops`](devops/README.md)
