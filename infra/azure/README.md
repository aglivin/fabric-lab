# infra/azure

Стек Terraform для Azure free trial. Цель: расход ~0 €, максимум 5 € в месяц.
State локальный. Стек читает `../fabric/terraform.tfstate`.

## Что создаёт стек

| Ресурс | Terraform | Ожидаемая цена в месяц |
|---|---|---|
| Budget 5 € (50/80/100 % actual, 100 % forecasted) | `azurerm_consumption_budget_subscription` | 0 € |
| Policy «Allowed resource types» | `azurerm_subscription_policy_assignment` | 0 € |
| Policy «Allowed locations» (`germanywestcentral`, `westeurope`) | `azurerm_subscription_policy_assignment` | 0 € |
| Resource group `rg-fabric-lab` | `azurerm_resource_group` | 0 € |
| SQL server (Entra-only, SAMI, TLS 1.2) | `azurerm_mssql_server` | 0 € |
| Firewall rule «Allow Azure services» | `azurerm_mssql_firewall_rule` | 0 € |
| SQL database free offer, `GP_S_Gen5_2`, 32 GB, backup LRS | `azapi_resource` | 0 € (100 000 vCore-s + 32 GB бесплатно, потом AutoPause) |
| Storage account ADLS Gen2, LRS, Hot | `azurerm_storage_account` | < 0,01 € (CSV ~3 MB) |
| Container `external` + blob `sales/sales.csv` | `azurerm_storage_container`, `azurerm_storage_blob` | < 0,01 € (транзакции) |
| Role assignments (user, workspace identity) | `azurerm_role_assignment` | 0 € |
| Fabric connections ADLS и SQL (WorkspaceIdentity) | `fabric_connection` | 0 € (Fabric trial) |
| Shortcut `lh_bronze/Files/external` | `fabric_shortcut` | 0 € (Fabric trial) |
| Mirrored database `md_sqldb_fabric_lab` | `fabric_mirrored_database` | 0 € (Fabric trial) |

Итого: ~0 €. Budget присылает письмо на `budget_contact_email` при 2,50 €, 4 € и 5 €.

## Защита от расходов

- Free trial: spending limit включён. Azure останавливает ресурсы, когда кредит кончается.
- Budget только присылает письма. Budget ничего не останавливает.
- Сумма budget в валюте billing account. Для EUR-аккаунта это 5 €.
- Policy «Allowed resource types» запрещает все типы, кроме типов этого стека.
- SQL database: `useFreeLimit = true`, `freeLimitExhaustionBehavior = AutoPause`. Когда free limit кончается, база останавливается до 1-го числа. Платы нет.
- Mirroring держит базу активной. Free limit может кончиться за несколько дней. Это не стоит денег, база просто паузится.
- Если `apply` падает с `RequestDisallowedByPolicy`, я добавляю этот тип в `local.allowed_resource_types`.
- Только одна free-база на subscription. Вторую free-базу Azure не создаст.

## Почему `azapi` для SQL database

`azurerm` 4.81 не поддерживает `use_free_limit` и `free_limit_exhaustion_behavior`.
Я создаю базу через `azapi_resource` (`Microsoft.Sql/servers/databases@2025-01-01`).
Флаг free offer задан при создании. База ни минуты не работает как платная.

## Fabric workspace identity

Connections и mirroring используют `WorkspaceIdentity`. Provider не поддерживает `OAuth2`. Shared key у storage выключен.
Стек читает identity workspace `ws-novademo-dev`. Если identity нет, стек пропускает Fabric-ресурсы и role assignment для identity.
Output `next_steps` показывает, что сделать.

Включить identity (стек `infra/fabric`, не этот стек):

```hcl
identity = { type = "SystemAssigned" }
```

в `fabric_workspace.lab` (только для `dev`). Потом снова `terraform apply` здесь.

## Порядок

1. Войти в subscription:
   ```sh
   export AZURE_CONFIG_DIR=$HOME/.azure-fabric-lab
   az login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c \
     --scope api://fabric_terraform_provider/.default
   az login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c
   ```
2. Применить стек. Сначала только cost guard:
   ```sh
   cd infra/azure
   terraform init
   terraform apply -var subscription_id=<id> \
     -target azurerm_consumption_budget_subscription.lab \
     -target azurerm_subscription_policy_assignment.allowed_resource_types \
     -target azurerm_subscription_policy_assignment.allowed_locations
   terraform apply -var subscription_id=<id>
   ```
3. Залить данные в SQL (go-sqlcmd, вход через Azure CLI):
   ```sh
   SERVER=$(terraform output -raw sql_server_fqdn)
   DB=$(terraform output -raw sql_database_name)
   sqlcmd -S "$SERVER" -d "$DB" --authentication-method ActiveDirectoryAzCli -i sql/seed.sql
   sqlcmd -S "$SERVER" -d "$DB" --authentication-method ActiveDirectoryAzCli \
     -v WORKSPACE_NAME=ws-novademo-dev -i sql/grant_fabric.sql
   ```
   `seed.sql` создаёт `dbo.customers` (100 строк) и `dbo.orders` (900 строк). Данные синтетические.
4. Запустить mirroring:
   ```sh
   scripts/start-mirroring.sh start
   scripts/start-mirroring.sh status
   ```
5. Если upload blob падает с 403, RBAC ещё не применился. Подождать 2–5 минут и повторить `apply`.
6. Второй `terraform plan` должен показать `No changes`.

Без identity шаги 3 (`grant_fabric.sql`) и 4 пропустить.

## Teardown

Порядок важен: сначала Fabric, потом Azure, cost guard последним.

```sh
cd infra/azure
scripts/start-mirroring.sh stop
terraform destroy -var subscription_id=<id> \
  -target fabric_mirrored_database.sql \
  -target fabric_shortcut.external
terraform destroy -var subscription_id=<id> \
  -target fabric_connection.sql \
  -target fabric_connection.adls
terraform destroy -var subscription_id=<id> \
  -target azapi_resource.sql_database \
  -target azurerm_storage_account.lab
terraform destroy -var subscription_id=<id>
```

Последний `destroy` удаляет resource group, policy и budget.
Проверка: `az resource list -o table` пустой.

## Проверка без subscription

```sh
terraform fmt -check -recursive infra/azure
terraform -chdir=infra/azure init -backend=false
terraform -chdir=infra/azure validate
```
