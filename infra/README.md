# infra

Два стека Terraform. State локальный (`terraform.tfstate` в `.gitignore`).

| Стек | Что создаёт | Provider |
|---|---|---|
| `bootstrap` | Entra: app `fabric-terraform-user`, app + SP `fabric-lab-cicd` (OIDC GitHub), группы, test users | `hashicorp/azuread` |
| `fabric` | domain, workspaces dev/test/prod/ado, роли, items | `microsoft/fabric` |

## Порядок

1. Войти в tenant lab как `admin@<tenant>.onmicrosoft.com`:
   ```sh
   az login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c --allow-no-subscriptions
   ```
2. Применить `bootstrap`. Файл `data/users.csv` должен существовать.
   ```sh
   cd infra/bootstrap
   terraform init
   terraform apply
   terraform plan
   ```
   Второй `plan` должен показать `No changes`.
3. Admin portal → Tenant settings: включить «Service principals can use Fabric APIs» для группы `sg-fabric-api-principals`.
4. Войти заново со scope Fabric provider:
   ```sh
   az login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c --allow-no-subscriptions \
     --scope api://fabric_terraform_provider/.default
   ```
5. Применить `fabric`. Имя trial capacity взять в Admin portal → Capacity settings → Trial.
   ```sh
   cd infra/fabric
   terraform init
   terraform apply -var 'capacity_display_name=<trial capacity name>'
   terraform plan -var 'capacity_display_name=<trial capacity name>'
   ```
   Второй `plan` должен показать `No changes`.

## Пароли test users

```sh
terraform -chdir=infra/bootstrap output -json user_passwords
```

Каждый user меняет пароль при первом входе (`force_password_change = true`).

## Проверка без tenant

```sh
terraform fmt -check -recursive infra
terraform -chdir=infra/bootstrap init -backend=false && terraform -chdir=infra/bootstrap validate
terraform -chdir=infra/fabric init -backend=false && terraform -chdir=infra/fabric validate
```
