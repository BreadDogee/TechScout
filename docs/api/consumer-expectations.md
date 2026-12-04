# Ожидания клиента (ЛР 8)
| Операция | Что необходимо | Зачем |
|---|---|---|
| POST profiles/interpretations | Profile с budget и confirmed=false, 503 | заполнение анкеты и fallback |
| POST selections | id, status, items[].candidate/explanation; 200 при повторе | сравнение и восстановление результата |
| GET selections/{id} | тот же исторический снимок | повторное чтение |
| POST auth/token | access_token, expires_in | управление |
| POST/GET imports | id, status, accepted_count, rejected_count, rows[].reason | загрузка и отчёт |
| PATCH catalog/{id} | id, is_active=false | исключение |
Клиент не использует технические внутренние идентификаторы миграций, исходный CSV и текст исходного запроса. Уточнить отображение отдельных источников и дат по каждому свойству, добавить полноценный обработчик refresh и ошибки у соответствующих полей. Код Vue, генератор схем, компонентные и e2e тесты созданы; npm-зависимости недоступны в контейнере, сборка не подтверждена.
