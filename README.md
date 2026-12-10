# КиноПоток REST API

Учебный проект ТРПО, тема 116. Прикладная задача лабораторной № 3 — номер 29, анализ прямоугольной матрицы.

## Быстрый локальный запуск

Python 3.13, PowerShell. Команды выполняются из папки проекта.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DEMO_ADMIN_PASSWORD = 'KinoAdmin2026!'
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Документация — http://127.0.0.1:8000/docs. API — http://127.0.0.1:8000/api/v1/movies.
Проверка БД — http://127.0.0.1:8000/health. Без DATABASE_URL работает SQLite.
Администратор демонстрационного стенда — `admin@kinopotok.example`, пароль задаётся через DEMO_ADMIN_PASSWORD при создании первой записи.

После входа передавайте извлечённый `data.token` как `Authorization: Bearer <token>` и email как `X-User-Id`. В Swagger вставляйте только токен в Authorize, email заполните в параметрах запроса. Код регистрации или восстановления можно прочитать в локальной папке `.mailbox`. При настройке SMTP_HOST, SMTP_PORT, SMTP_FROM, SMTP_USER и SMTP_PASSWORD приложение отправляет коды через SMTP SSL. Используйте учебные данные в демонстрации. Для внешнего сервера нужны приватное медиахранилище с временными ссылками, HTTPS, доставка писем и отдельные секреты. Ссылки на стартовые ролики ведут на общедоступные демонстрационные материалы.

## Контейнеры и PostgreSQL

```powershell
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl.exe -fsS http://127.0.0.1:8000/health
curl.exe -fsS http://127.0.0.1:8000/api/v1/movies
docker compose exec db psql -U kino -d kinopotok
```

Последняя команда открывает интерактивный сеанс SQL. Скрипты в `db` содержат создание БД, таблиц и демонстрационные записи. Compose создаёт БД, выполняет схему и загружает стартовые данные при первом запуске с пустым томом. Для контейнерных кодов выполните `docker compose exec api ls /mailbox` и `docker compose exec api cat /mailbox/<имя_файла>`. Остановка — `docker compose down`. Данные PostgreSQL сохраняются в томе.

Продемонстрировать SELECT, INSERT, UPDATE, DELETE можно без изменения стенда:

```sql
BEGIN;
INSERT INTO genres(id, name) VALUES ('40000000-0000-4000-8000-000000000001', 'Учебный SQL');
UPDATE genres SET description = 'Запись изменена' WHERE id = '40000000-0000-4000-8000-000000000001';
SELECT id, name, description FROM genres WHERE id = '40000000-0000-4000-8000-000000000001';
DELETE FROM genres WHERE id = '40000000-0000-4000-8000-000000000001' RETURNING name;
ROLLBACK;
```

## Проверки и OpenAPI

```powershell
python -m pip install httpx
python test_api.py
python export_openapi.py
```

Тесты поднимают приложение с временной БД SQLite, проверяют HTTP-ответы и сохраняют JSON с фактическим результатом. Postman-коллекция создаётся той же командой. Для ручного сценария откройте коллекцию на чистом стенде, выполняйте запросы по порядку и заполняйте confirmCode и resetCode сразу после появления соответствующего файла. Запрос проверки 429 выполните после остальных.

`openapi.yaml` экспортируется из схемы FastAPI в формате JSON, который совместим с YAML 1.2. Swagger UI подключает ту же схему.
