# infra/devops

Стек Terraform для Azure DevOps. State локальный.

| Что | Ресурс |
|---|---|
| Project `fabric-lab` (Git, Agile) | `azuredevops_project.lab` |
| Repo `fabric-lab` (пустой, зеркало GitHub) | `azuredevops_git_repository.lab` |
| Право owner обходить policies при push | `azuredevops_git_permissions.owner_bypass` |
| Branch policies на `main`: build validation (`fabric-lab-pr`), min reviewers (только если `min_reviewers > 0`) | `azuredevops_branch_policy_*` |
| SP `fabric-lab-cicd` как user ADO (Basic), Contributors, `PolicyExempt` на repo: push зеркала из GitHub | `azuredevops_service_principal_entitlement.mirror`, `azuredevops_git_permissions.mirror_push` |
| Service connection `sc-fabric-lab-cicd` (WIF, app `fabric-lab-cicd`) | `azuredevops_serviceendpoint_azurerm.cicd` |
| Service connections `sc-fabric-lab-test`, `sc-fabric-lab-prod` (WIF, отдельный app на каждый stage, только с `main`) | `azuredevops_serviceendpoint_azurerm.stage`, `azuredevops_check_branch_control.stage_connection` |
| Environments `test`, `prod`; approval на `prod` | `azuredevops_environment`, `azuredevops_check_approval` |
| Variable groups `fabric-lab-test`, `fabric-lab-prod` (`FABRIC_ENVIRONMENT`, `FABRIC_WS_ID`) | `azuredevops_variable_group` |
| Pipelines `fabric-lab-ci`, `fabric-lab-deploy`, `fabric-lab-pr` (YAML из `pipelines/`) | `azuredevops_build_definition` |
| Fabric Git integration `ws-fabriclab-ado` → repo, `/workspace`, ветка `fabric-git-sync` | `fabric_workspace_git.ado` |
| Tenant setting `GitIntegrationCrossGeoTenantSwitch` (ADO org и capacity в разных geo) | `fabric_tenant_setting.git_cross_geo` |
| Self-hosted pool (опция) | `azuredevops_agent_pool`, `azuredevops_agent_queue` |

## Аутентификация

- Provider `azuredevops`: Entra token из Azure CLI (`use_cli = true`). PAT не нужен.
- Provider `fabric`: тот же Azure CLI login.
- Org должна быть подключена к tenant lab (Organization settings → Microsoft Entra).
- Fallback без Entra: `export AZDO_PERSONAL_ACCESS_TOKEN=<PAT>`. Provider берёт PAT, если переменная задана.

## Решение по WIF

- Service connection использует workload identity federation. Secret нет.
- Подписки нет. Scope = management group, id = tenant id (Tenant Root Group).
- `features.validate = false`: ADO не проверяет scope в Azure.
- `AzureCLI@2` при scope ManagementGroup должен делать `az login` без подписки. Это проверить в первом run deploy.
- `deploy.py` берёт token через `AzureCliCredential`.
- Issuer и subject приходят из ресурса service connection (`ado_service_connection_wif`).
- Federated credential создаёт `infra/bootstrap/ado.tf`. Он читает `../devops/terraform.tfstate`.
- Если state devops нет, `ado.tf` ничего не создаёт. Поэтому порядок: devops → bootstrap.
- Fallback, если WIF не работает: client secret на `fabric-lab-cicd` в secret variable. Сейчас он не нужен.

## Порядок

1. Создать org на `https://dev.azure.com` как `admin@<tenant>.onmicrosoft.com` в tenant lab.
2. Войти в Azure CLI:
   ```sh
   export AZURE_CONFIG_DIR=$HOME/.azure-fabric-lab
   az login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c --allow-no-subscriptions \
     --scope api://fabric_terraform_provider/.default
   ```
3. Применить devops, фаза 1 (project, repo, service connection, environments, variable groups):
   ```sh
   terraform -chdir=infra/devops init
   terraform -chdir=infra/devops apply -var ado_org_name=<org>
   ```
4. Применить bootstrap. Он создаёт federated credentials `ado-sc-fabric-lab-*`:
   ```sh
   terraform -chdir=infra/bootstrap apply
   terraform -chdir=infra/bootstrap output ado_federated_credential
   ```
5. Отправить зеркало GitHub repo в Azure Repos (Entra token, без PAT):
   ```sh
   git remote add ado https://dev.azure.com/<org>/fabric-lab/_git/fabric-lab
   ADO_TOKEN=$(az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 --query accessToken -o tsv)
   git -c http.extraheader="AUTHORIZATION: bearer $ADO_TOKEN" push ado --all
   git -c http.extraheader="AUTHORIZATION: bearer $ADO_TOKEN" push ado --tags
   ```
   Шаг 5 нужен только один раз. Дальше workflow `.github/workflows/mirror-ado.yml` делает push `main` в Azure Repos после каждого push в GitHub.
   Он входит через OIDC как `fabric-lab-cicd`. Push без force: если ADO `main` разошёлся с GitHub, job падает.
6. Применить devops, фаза 2 (pipelines, policies, authorizations, Fabric Git):
   ```sh
   terraform -chdir=infra/devops apply -var ado_org_name=<org> -var repo_seeded=true
   ```
7. Запустить `fabric-lab-ci`, потом `fabric-lab-deploy`. Stage `prod` ждёт approval.

## Parallel jobs

Org `aglivin-fabric-lab` уже имеет 1 бесплатный Microsoft-hosted job (1800 минут в месяц). Проверка:
`GET https://dev.azure.com/<org>/_apis/distributedtask/resourceusage?parallelismTag=Private&poolIsHosted=true`.
Если в новой org `totalCount` = 0, есть два пути.

- Запросить free grant: `https://aka.ms/azpipelines-parallelism-request`. Ответ приходит за 2–3 рабочих дня.
- Использовать локальный macOS agent:
  1. Применить devops с `-var self_hosted_pool_name=fabric-lab-local`.
  2. В `pipelines/pool.yml` записать `agentPool: fabric-lab-local`. Сделать commit и push (шаг 5).
  3. Установить инструменты: `brew install azure-cli terraform`. `uv` pipeline ставит сам.
  4. Скачать agent: Organization settings → Agent pools → `fabric-lab-local` → New agent → macOS.
  5. Зарегистрировать agent. PAT нужен только здесь: scope «Agent Pools (Read & manage)», срок 1 день.
     ```sh
     mkdir ~/ado-agent && cd ~/ado-agent && tar zxf ~/Downloads/vsts-agent-osx-arm64-*.tar.gz
     ./config.sh --url https://dev.azure.com/<org> --auth pat --pool fabric-lab-local --agent $(hostname -s) --acceptTeeEula
     ./run.sh
     ```
  6. Удалить PAT после регистрации.

## Ограничения

- Fabric Git integration с `git_credentials.source = Automatic` работает только с identity user. Поэтому apply делает owner (`owner_upn`), не SP.
- Commit из Fabric в `main` проходит только у owner (bypass policies). Остальные работают через branch.
- Service connection name `sc-fabric-lab-cicd` записан и в Terraform, и в `pipelines/deploy.yml`. Менять в двух местах.

## Проверка без org

```sh
terraform -chdir=infra/devops init -backend=false
terraform -chdir=infra/devops validate
```
