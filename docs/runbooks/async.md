# Проверка фонового импорта и восстановление после сбоя

Проверяйте остановку служб на отдельном учебном стенде. Загрузка изменяет каталог. Команды ниже рассчитаны на PowerShell 7, стандартный порт API и запуск из корня репозитория. Для нестандартного порта измените `$api`. Сначала подготовьте `.env` по [инструкции запуска](../../README.md#postgresql).

## 1. Запуск и контрольная загрузка

```powershell
docker compose up --build -d
docker compose ps
$api = 'http://127.0.0.1:8080'
Invoke-RestMethod "$api/ready"
docker compose exec -T broker rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
docker compose exec -T cache valkey-cli ping
```

Дождитесь готовности API и запуска обработчика. В норме `/ready` возвращает `ok`, у `techscout.imports` есть потребитель, а Valkey отвечает `PONG`. В первые секунды обработчик ещё может создавать очереди. Проверка готовности сама их не создаёт.

Войдите под администратором из `.env`. Если адрес изменён, укажите свой. Маркер действует 15 минут. После истечения срока повторите вход.

```powershell
$admin = Get-Credential -UserName 'admin@example.test' -Message 'Учебный стенд TechScout'
$login = @{ email = $admin.UserName; password = $admin.GetNetworkCredential().Password }
$auth = Invoke-RestMethod "$api/v1/auth/token" -Method Post -ContentType 'application/json' -Body ($login | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($auth.access_token)" }
Remove-Variable admin, login, auth

function Submit-TechScoutCatalog {
    $form = @{ file = Get-Item './seeds/demo-catalog.csv'; kind = 'catalog' }
    $job = Invoke-RestMethod "$api/v1/imports" -Method Post -Headers $headers -Form $form -StatusCodeVariable code
    if ($code -ne 202) { throw "Ответ API $code, ожидался 202" }
    $job.id
}

function Wait-TechScoutReport([string]$JobId) {
    $end = (Get-Date).AddSeconds(60)
    do {
        $report = Invoke-RestMethod "$api/v1/imports/$JobId" -Headers $headers -TimeoutSec 5
        if ($report.status -in 'completed', 'failed') { return $report }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $end)
    throw "За минуту задание $JobId не завершилось. Проверьте журнал worker."
}

$jobId = Submit-TechScoutCatalog
Wait-TechScoutReport $jobId
```

Проверьте `status`, `accepted_count`, `rejected_count` и `rows`. Статус `completed` означает, что обработчик закончил разбор файла. У отклонённых строк причины указаны отдельно. Минутный предел нужен для остановки проверки при зависании.

## 2. Проверки с отключением служб

Каждый сценарий начинайте после восстановления предыдущего. Ожидаемое поведение приведено для учебного стенда.

| Служба | Действие | Что проверить | Как восстановить |
| --- | --- | --- | --- |
| Обработчик | Выполните `docker compose stop worker`, затем `$jobId = Submit-TechScoutCatalog`. | Запрос `Invoke-RestMethod "$api/v1/imports/$jobId" -Headers $headers` показывает `uploaded`. В очереди растёт число готовых сообщений. | Выполните `docker compose start worker` и `Wait-TechScoutReport $jobId`. Ожидается `completed`. |
| RabbitMQ | Выполните `docker compose stop broker`, затем `$jobId = Submit-TechScoutCatalog`. | До запуска брокера выполните `Wait-TechScoutReport $jobId`. Задание должен завершить обход базы. В журнале API появится `import_wakeup_unavailable`, а `/ready` вернёт HTTP 200 и `degraded`. | Выполните `docker compose start broker`. Дождитесь восстановления подписки и проверьте обе очереди. |
| Valkey | Выполните `docker compose stop cache`. | В `/ready` поле `checks.cache` принимает значение `down`. Ручная анкета по-прежнему работает. Если настроена модель, повторное распознавание обращается к ней напрямую. | Выполните `docker compose start cache`. Проверьте ответ `PONG`. |
| PostgreSQL | Выполните `docker compose stop db`. | Запрос `Invoke-WebRequest "$api/ready" -SkipHttpErrorCheck` возвращает 503. На `/health` ожидается 200. | Выполните `docker compose start db`, дождитесь готовности, затем повторите контрольную загрузку. |

## 3. Как найти причину задержки

```powershell
docker compose logs --since 10m api worker
docker compose exec -T broker rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
(Invoke-WebRequest "$api/metrics").Content -split "`n" | Select-String '^techscout_(dependency_up|queue_messages|pending_oldest_seconds)'
docker compose exec -T db psql -U techscout -d techscout -c "SELECT id,status,created_at,finished_at FROM imports WHERE status IN ('uploaded','processing','failed') ORDER BY created_at DESC LIMIT 20"
```

- При росте `techscout_pending_oldest_seconds` проверьте число потребителей и события `pending_scan_failed`, `broker_unavailable` и `import_retry`. Сопоставляйте задания по `import_id`.
- Метрика `techscout_queue_messages` показывает готовые сообщения. Количество уже выданных обработчику видно в `messages_unacknowledged`. Значение `NaN` означает ошибку измерения.
- Если растёт очередь `techscout.imports.dlq`, откройте [локальную панель RabbitMQ](http://127.0.0.1:15672) и просмотрите сообщение с возвратом в очередь (`Nack message requeue true`). Для диагностики нужны `message_id`, `x-attempts`, `x-failure-kind`, `x-failure-reason`, `x-failed-at` и `x-original-routing-key`. Не очищайте очередь при разборе.
- Если появился `import_delivery_unconfirmed`, проверьте подключение к БД и возможность записи в очередь отказов. Исходная доставка может вернуться повторно.
- При `failed` найдите `import_failed` в журнале и устраните причину. Если файл корректен и сбой устранён, загрузите его заново и сохраните новый номер. Повторная отправка старого UUID не перезапустит завершённое задание. Если задание подобрал опрос базы, запись об отказе может существовать только в базе и журнале.

## 4. Воспроизводимые автоматические проверки

Для проверок повторной доставки и отката используйте [Import reliability](../../.github/workflows/import-reliability.yml). Задание поднимает отдельные PostgreSQL 17, RabbitMQ 4 и Valkey 8, применяет миграции и запускает тесты. Результат в формате JUnit сохраняется на 14 дней в артефакте `import-results`. Внешняя модель для проверки кеша заменена тестовым ответом.

Для локального запуска подготовьте пустую тестовую базу, брокер и кеш. Задайте `TEST_DATABASE_URL`, `TEST_BROKER_URL`, `TEST_CACHE_URL`. Эти тесты записывают данные и обходят ожидающие задания, поэтому рабочая база для них не подходит.

```powershell
if (-not $env:TEST_DATABASE_URL) { throw 'Укажите отдельную тестовую базу в TEST_DATABASE_URL' }
$previousDatabase = $env:TECHSCOUT_DATABASE_URL
try {
    $env:TECHSCOUT_DATABASE_URL = $env:TEST_DATABASE_URL
    uv run alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось применить миграции' }
    uv run pytest -v -rs tests/test_import_worker.py tests/test_import_resilience.py tests/test_import_recovery_integration.py
} finally {
    $env:TECHSCOUT_DATABASE_URL = $previousDatabase
}
```

При отсутствии адреса брокера или кеша соответствующий тест будет пропущен. Проверьте список пропусков перед тем, как оценивать результат.

[Как устроена обработка](../architecture/async-decisions.md) · [ЛР 6](../labs/06.md)
