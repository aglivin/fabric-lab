# Azure Pipelines self-hosted agent (macOS arm64)

Скрипт `agent.sh` скачивает agent, регистрирует его в pool `fabric-lab-local` и запускает его.
Agent работает на Mac. Microsoft-hosted parallel jobs не нужны. Цена 0 €.

## Подготовка

1. Azure DevOps → Organization settings → Agent pools → создать pool `fabric-lab-local` (Self-hosted).
2. Создать PAT со scope «Agent Pools: Read & manage». Срок жизни PAT: 1–7 дней.
3. Положить PAT в Keychain:
   ```sh
   security add-generic-password -a "$USER" -s ado-agent-pat -w
   ```

## Запуск

```sh
export AZP_URL=https://dev.azure.com/<org>
AZP_TOKEN=$(security find-generic-password -a "$USER" -s ado-agent-pat -w) \
  scripts/ado-agent/agent.sh up
```

| Команда | Что делает |
|---|---|
| `up` (default) | `configure` + `run` |
| `configure` | скачивает agent (если нет) и регистрирует его |
| `run` | запускает agent в foreground; `Ctrl+C` останавливает |
| `remove` | удаляет agent из pool |

## Переменные

| Переменная | Default | Обязательно |
|---|---|---|
| `AZP_URL` | — | да |
| `AZP_TOKEN` | — | да для `configure`, `up`, `remove` |
| `AZP_POOL` | `fabric-lab-local` | нет |
| `AZP_AGENT_NAME` | `<hostname>-fabric-lab` | нет |
| `AZP_AGENT_DIR` | `~/.ado-agent/fabric-lab` | нет |
| `AZP_AGENT_VERSION` | последний release на GitHub | нет |

## Безопасность PAT

- Скрипт не пишет PAT в файл и не передаёт его в командной строке.
- `config.sh` получает PAT через env `VSTS_AGENT_INPUT_TOKEN`.
- После регистрации agent хранит свой OAuth token в `.credentials`, а не PAT.
- `run.sh` стартует без `AZP_TOKEN` и `VSTS_AGENT_INPUT_TOKEN`. Jobs не видят PAT.
- Agent работает только в foreground. Скрипт не ставит launchd service.

## Удаление

```sh
AZP_TOKEN=$(security find-generic-password -a "$USER" -s ado-agent-pat -w) \
  scripts/ado-agent/agent.sh remove
rm -rf ~/.ado-agent/fabric-lab
```
