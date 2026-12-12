# Monitoring и governance в Fabric: how-to

Все шаги делает администратор tenant или владелец workspace. Роль указана в каждом шаге.

## 1. Monitoring hub

Роль: любой участник workspace.

1. Открой Fabric portal. Слева выбери **Monitor**.
2. Включи фильтр по workspace `ws-fabriclab-dev`.
3. Найди запуск `pl_daily` или `nb_01_bronze_ingest`. Колонки: Status, Start time, Duration, Submitted by.
4. Открой запуск. Читай ошибку во вкладке Details.
5. Для истории дольше 30 дней используй workspace monitoring (шаг 3).

## 2. Capacity Metrics app

Роль: администратор capacity.

1. Открой AppSource. Найди **Microsoft Fabric Capacity Metrics**.
2. Нажми Get it now. Приложение появится в Apps.
3. Открой приложение. Выбери capacity из variable `capacity_display_name`.
4. Укажи Workspace и нажми Connect. Войди как администратор capacity.
5. Смотри вкладки: Utilization, Throttling, Overages.
6. Ищи пики CU по items. Это основа для решения о размере SKU.

## 3. Workspace monitoring

Роль: Admin workspace. Tenant setting «Workspace monitoring» включён (шаг U1).

1. Открой workspace `ws-fabriclab-dev`. Workspace settings, затем **Monitoring**.
2. Нажми Add monitoring. Fabric создаёт Eventhouse `Monitoring Eventhouse` и KQL database.
3. Открой KQL database. Пример запроса:

```kql
ItemJobEvents
| where Timestamp > ago(1d)
| summarize runs = count() by ItemName, JobStatus
```

4. Таблицы: `ItemJobEvents`, `SemaphoreEvents`, `SparkLogs` и другие. Точный список смотри в базе.

## 4. Purview hub

Роль: Fabric administrator или владелец item.

1. Открой **Purview hub** (меню слева, раздел Governance).
2. Вкладка Overview: число items, процент с sensitivity label, процент endorsed.
3. Вкладка Data catalog и Data map требует Microsoft Purview account.
4. Sensitivity labels требуют лицензию Microsoft Purview Information Protection. Без лицензии метки не применяются. Опиши в guide, не настраивай.
5. Endorsement: открой item, Settings, **Endorsement**, выбери Promoted. Статус Certified требует включённый tenant setting и группу сертификаторов. Terraform provider не имеет ресурса endorsement. Используй UI или REST.

## 5. Audit log

Роль: Audit Logs в Microsoft Purview compliance portal.

1. Открой compliance.microsoft.com, затем **Audit**.
2. Фильтры: Activities = Fabric activities, период, пользователь.
3. Нажми Search. Экспортируй результат в CSV.
4. Через PowerShell: `Search-UnifiedAuditLog -StartDate <дата> -EndDate <дата> -RecordType PowerBIAudit`.
5. Задержка появления событий: до 90 минут.

## 6. Admin Scanner API

Скрипт `ops/scan.py` сканирует все workspaces. Результат: `ops/out/scan.json`.

```bash
az login
uv run --with-requirements ops/requirements.txt python ops/scan.py
```

Tenant setting: «Enhance admin APIs responses with detailed metadata» и «with DAX and mashup expressions».

## 7. `fab` CLI

Установка:

```bash
pip install ms-fabric-cli
```

Вход:

```bash
fab auth login
fab auth login --tenant 6f6343d0-358e-4001-990f-296c3a8f588c
fab auth login -u <client_id> -p <client_secret> --tenant <tenant_id>
```

Просмотр:

```bash
fab ls
fab ls -l
fab ls ws-fabriclab-dev.Workspace
fab ls ws-fabriclab-dev.Workspace -q "[?contains(name, 'lh_')]"
```

Копирование item между workspaces:

```bash
fab cp ws-fabriclab-dev.Workspace/nb_03_gold.Notebook ws-fabriclab-test.Workspace
fab cp ws-fabriclab-dev.Workspace/nb_03_gold.Notebook ws-fabriclab-test.Workspace/nb_03_gold_copy.Notebook
```

Экспорт definition:

```bash
fab export ws-fabriclab-dev.Workspace/nb_03_gold.Notebook -o ./out
```

Запуск job и ожидание результата:

```bash
fab job run ws-fabriclab-dev.Workspace/pl_daily.DataPipeline --timeout 3600
fab job run ws-fabriclab-dev.Workspace/nb_01_bronze_ingest.Notebook -P input_date:string=2026-12-11
```

Справка по команде: `fab <команда> --help`.

## 8. Скрипты lab

| Задача | Команда |
|---|---|
| Загрузить CSV в `lh_bronze/Files/landing` | `python ops/upload_landing.py --workspace ws-fabriclab-dev` |
| Запустить pipeline | `python ops/run_item.py pipeline pl_daily` |
| Запустить notebook | `python ops/run_item.py notebook nb_01_bronze_ingest` |
| Просканировать tenant | `python ops/scan.py` |
