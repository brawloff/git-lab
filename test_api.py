"""Интеграционные проверки и генерация воспроизводимых материалов для отчёта."""
import asyncio
import json
import os
from pathlib import Path
import tempfile

from httpx import ASGITransport, AsyncClient

ADMIN = "admin@kinopotok.example"
USER = "viewer@kinopotok.example"
OPERATOR = "operator@kinopotok.example"
PASSWORD = "KinoAdmin2026!"
FREE = "20000000-0000-4000-8000-000000000001"
PAID = "20000000-0000-4000-8000-000000000002"
DRAFT = "20000000-0000-4000-8000-000000000003"
ANIMATION = "10000000-0000-4000-8000-000000000001"
MISSING = "99999999-0000-4000-8000-000000000001"


def scenario():
    def item(name, method, path, status, *, body=None, role=None, code=None, save=None, expected=None, absent=None):
        return dict(name=name, method=method, path=path, status=status, body=body, role=role,
                    code=code, save=save, expected=expected, absent=absent)

    def credentials(email, full_name=None, password=PASSWORD):
        result = {"email": email, "password": password}
        if full_name is not None:
            result["fullName"] = full_name
        return result

    matrix = "/tasks/matrix"
    movie = {"title": "Проверка каталога", "description": "Сценарий CRUD", "releaseYear": 2000,
             "durationMinutes": 90, "genreId": "{{genreId}}", "ageRating": 12,
             "mediaUrl": "https://example.com/demo.mp4", "status": "DRAFT", "paid": False}
    return [
        item("Работоспособность API и БД", "GET", "/health", 200, expected={"ok": True}),
        item("Транспонирование 2×3, минимум и первый из двух максимумов", "POST", matrix, 200,
             body={"matrix": [[3, 8, -2], [7, 0, 8]]}, expected={"transposed": [[3, 7], [8, 0], [-2, 8]],
                 "minimum": {"value": -2, "row": 0, "column": 2}, "maximum": {"value": 8, "row": 0, "column": 1}}),
        item("Матрица 1×1 с нулём", "POST", matrix, 200, body={"matrix": [[0]]}, expected={"transposed": [[0]]}),
        item("Пустая матрица отклоняется", "POST", matrix, 400, body={"matrix": []}, code="VALIDATION_ERROR"),
        item("Строки разной длины отклоняются", "POST", matrix, 400, body={"matrix": [[1], [1, 2]]}, code="VALIDATION_ERROR"),
        item("Строка вместо числа отклоняется", "POST", matrix, 400, body={"matrix": [["1"]]}, code="VALIDATION_ERROR"),
        item("Каталог скрывает черновики и адрес видео", "GET", "/movies", 200, expected=[FREE, PAID], absent="mediaUrl"),
        item("Поиск по названию и фильтр подписки", "GET", "/movies?q=sInTeL&paid=true", 200, expected=[PAID]),
        item("Фильтр по жанру и году", "GET", f"/movies?genreId={ANIMATION}&year=2008", 200, expected=[FREE]),
        item("Поиск без совпадений возвращает пустой массив", "GET", "/movies?q=nomatch", 200, expected=[]),
        item("Год до нижней границы отклоняется", "GET", "/movies?year=1887", 400, code="VALIDATION_ERROR"),
        item("Публичная карточка фильма", "GET", f"/movies/{FREE}", 200, expected={"id": FREE}, absent="mediaUrl"),
        item("Черновик недоступен гостю", "GET", f"/movies/{DRAFT}", 404, code="MOVIE_NOT_FOUND"),
        item("Гость не может получить видео", "GET", f"/movies/{FREE}/play", 401, code="UNAUTHORIZED"),
        item("Публичный список жанров", "GET", "/genres", 200),
        item("Некорректный email в регистрации", "POST", "/auth/register", 400, body=credentials("bad", "Пользователь"), code="VALIDATION_ERROR"),
        item("Пароль короче восьми символов", "POST", "/auth/register", 400, body=credentials(USER, "Пользователь", "Ab12345"), code="VALIDATION_ERROR"),
        item("Регистрация нормализует email", "POST", "/auth/register", 201, body=credentials(USER.upper(), "Демо Пользователь"), save={"userId": "accountId"}, expected={"email": USER}),
        item("Повторная регистрация email запрещена", "POST", "/auth/register", 409, body=credentials(USER, "Демо"), code="EMAIL_ALREADY_EXISTS"),
        item("Неподтверждённый пользователь не может войти", "POST", "/auth/login", 403, body=credentials(USER), code="EMAIL_NOT_CONFIRMED"),
        item("Неверный код подтверждения", "POST", "/auth/confirm-email", 400, body={"email": USER, "code": "invalid-code-000"}, code="INVALID_CODE"),
        item("Подтверждение email одноразовым кодом", "POST", "/auth/confirm-email", 200, body={"email": USER, "code": "{{confirmCode}}"}, expected={"emailConfirmed": True}),
        item("Повторное подтверждение email запрещено", "POST", "/auth/confirm-email", 409, body={"email": USER, "code": "{{confirmCode}}"}, code="EMAIL_ALREADY_CONFIRMED"),
        item("Неверный пароль возвращает 401", "POST", "/auth/login", 401, body=credentials(USER, password="WrongPassword0!"), code="INVALID_CREDENTIALS"),
        item("Вход подтверждённого пользователя", "POST", "/auth/login", 200, body=credentials(USER), save={"userToken": "token"}, expected={"role": "USER"}, absent="passwordHash"),
        item("Профиль требует действительную сессию", "GET", "/account", 401, code="UNAUTHORIZED"),
        item("Авторизованный пользователь видит только свой профиль", "GET", "/account", 200, role="user", expected={"email": USER}, absent="passwordHash"),
        item("Auth-операции гостя недоступны после входа", "POST", "/auth/register", 403, role="user", body=credentials(USER, "Демо"), code="ALREADY_AUTHENTICATED"),
        item("Пользователь смотрит бесплатный фильм", "GET", f"/movies/{FREE}/play", 200, role="user"),
        item("Платный фильм требует подписку", "GET", f"/movies/{PAID}/play", 403, role="user", code="SUBSCRIPTION_REQUIRED"),
        item("Пользователь не читает служебный список профилей", "GET", "/manage/users", 403, role="user", code="FORBIDDEN"),
        item("Администратор получает токен", "POST", "/auth/login", 200, body=credentials(ADMIN), save={"adminToken": "token"}, expected={"role": "ADMIN"}),
        item("Администратор получает список операторов", "GET", "/manage/operators", 200, role="admin"),
        item("Администратор создаёт оператора", "POST", "/manage/operators", 201, role="admin", body=credentials(OPERATOR, "Демо Оператор"), save={"operatorId": "accountId"}),
        item("Оператор входит с подтверждённой учётной записью", "POST", "/auth/login", 200, body=credentials(OPERATOR), save={"operatorToken": "token"}, expected={"role": "OPERATOR"}),
        item("Оператор видит черновики в служебном каталоге", "GET", "/manage/movies", 200, role="operator", expected=[FREE, PAID, DRAFT]),
        item("Оператор не управляет другими операторами", "GET", "/manage/operators", 403, role="operator", code="FORBIDDEN"),
        item("Оператор видит список пользователей", "GET", "/manage/users", 200, role="operator"),
        item("Оператор редактирует ФИО пользователя", "PATCH", "/manage/users/{{userId}}", 200, role="operator", body={"fullName": "Демо Обновлён"}, expected={"fullName": "Демо Обновлён", "role": "USER"}),
        item("Оператор не может менять роль через обновление ФИО", "PATCH", "/manage/users/{{userId}}", 400, role="operator", body={"fullName": "Демо", "role": "ADMIN"}, code="VALIDATION_ERROR"),
        item("Администратор создаёт жанр", "POST", "/manage/genres", 201, role="admin", body={"name": "Учебный жанр"}, save={"genreId": "id"}),
        item("Дублирование жанра запрещено", "POST", "/manage/genres", 409, role="admin", body={"name": "Учебный жанр"}, code="GENRE_EXISTS"),
        item("Администратор редактирует жанр", "PUT", "/manage/genres/{{genreId}}", 200, role="admin", body={"name": "Обновлённый жанр"}, expected={"name": "Обновлённый жанр"}),
        item("Оператор создаёт фильм в черновике", "POST", "/manage/movies", 201, role="operator", body=movie, save={"movieId": "id"}, expected={"status": "DRAFT"}),
        item("Оператор открывает карточку черновика", "GET", "/manage/movies/{{movieId}}", 200, role="operator", expected={"status": "DRAFT"}),
        item("Несуществующий жанр не принимается", "POST", "/manage/movies", 404, role="operator", body={**movie, "genreId": MISSING}, code="GENRE_NOT_FOUND"),
        item("Длительность 0 минут отклоняется", "POST", "/manage/movies", 400, role="operator", body={**movie, "durationMinutes": 0}, code="VALIDATION_ERROR"),
        item("Оператор публикует фильм", "PUT", "/manage/movies/{{movieId}}", 200, role="operator", body={**movie, "status": "PUBLISHED"}, expected={"status": "PUBLISHED"}),
        item("Опубликованный фильм становится виден публично", "GET", "/movies/{{movieId}}", 200, expected={"status": "PUBLISHED"}),
        item("Нельзя удалить жанр, пока с ним связан фильм", "DELETE", "/manage/genres/{{genreId}}", 409, role="admin", code="GENRE_IN_USE"),
        item("Оператор удаляет фильм", "DELETE", "/manage/movies/{{movieId}}", 204, role="operator"),
        item("Удалённый фильм возвращает 404", "GET", "/movies/{{movieId}}", 404, code="MOVIE_NOT_FOUND"),
        item("Администратор удаляет освободившийся жанр", "DELETE", "/manage/genres/{{genreId}}", 204, role="admin"),
        item("Администратор блокирует оператора", "PATCH", "/manage/operators/{{operatorId}}", 200, role="admin", body={"fullName": "Демо Оператор", "isBlocked": True}, expected={"isBlocked": True}),
        item("Сессия заблокированного оператора закрыта", "GET", "/account", 401, role="operator", code="UNAUTHORIZED"),
        item("Заблокированный оператор не может войти", "POST", "/auth/login", 403, body=credentials(OPERATOR), code="ACCOUNT_BLOCKED"),
        item("Выход закрывает сессию пользователя", "POST", "/auth/logout", 200, role="user", expected={"loggedOut": True}),
        item("Старый токен после выхода не действует", "GET", "/account", 401, role="user", code="UNAUTHORIZED"),
        item("Запрос кода восстановления", "POST", "/auth/request-reset", 200, body={"email": USER}, expected={"ok": True}),
        item("Сброс пароля с неверным кодом отклоняется", "POST", "/auth/password-reset", 400, body={"email": USER, "code": "invalid-code-000", "newPassword": "NewUser2026!"}, code="INVALID_CODE"),
        item("Смена пароля одноразовым кодом", "POST", "/auth/password-reset", 200, body={"email": USER, "code": "{{resetCode}}", "newPassword": "NewUser2026!"}, expected={"passwordChanged": True}),
        item("Код восстановления нельзя использовать повторно", "POST", "/auth/password-reset", 400, body={"email": USER, "code": "{{resetCode}}", "newPassword": "OtherUser2026!"}, code="INVALID_CODE"),
        item("Старый пароль не работает", "POST", "/auth/login", 401, body=credentials(USER), code="INVALID_CREDENTIALS"),
        item("Новый пароль позволяет войти", "POST", "/auth/login", 200, body=credentials(USER, password="NewUser2026!"), expected={"role": "USER"}),
    ]


def request_path(spec):
    return spec["path"] if spec["path"] == "/health" else "/api/v1" + spec["path"]


def build_collection(path):
    requests = []
    for spec in scenario():
        headers = []
        if spec["body"] is not None:
            headers.append({"key": "Content-Type", "value": "application/json"})
        if role := spec["role"]:
            email = {"user": USER, "operator": OPERATOR, "admin": ADMIN}[role]
            headers += [{"key": "X-User-Id", "value": email},
                        {"key": "Authorization", "value": "Bearer {{" + role + "Token}}"}]
        request = {"method": spec["method"], "header": headers, "url": "{{baseUrl}}" + request_path(spec)}
        if spec["body"] is not None:
            request["body"] = {"mode": "raw", "raw": json.dumps(spec["body"], ensure_ascii=False, indent=2),
                               "options": {"raw": {"language": "json"}}}
        script = [f"pm.test('HTTP {spec['status']}', () => pm.response.to.have.status({spec['status']}));"]
        if spec["status"] != 204:
            script += ["const result = pm.response.json();"]
            if spec["code"]:
                script.append(f"pm.test('Код ошибки', () => pm.expect(result.error.code).to.eql('{spec['code']}'));")
            elif isinstance(spec["expected"], dict):
                for key, value in spec["expected"].items():
                    script.append(f"pm.test('{key}', () => pm.expect(result.data.{key}).to.eql({json.dumps(value, ensure_ascii=False)}));")
            elif isinstance(spec["expected"], list):
                script.append(f"pm.test('Состав массива', () => pm.expect(result.data.map(x => x.id).sort()).to.eql({json.dumps(sorted(spec['expected']))}));")
            for variable, key in (spec["save"] or {}).items():
                script.append(f"if (result.data) pm.collectionVariables.set('{variable}', result.data.{key});")
            if spec["absent"]:
                field = spec["absent"]
                script.append(f"pm.test('Поле {field} скрыто', () => (Array.isArray(result.data) ? result.data : [result.data]).forEach(x => pm.expect(x).not.to.have.property('{field}')));")
        requests.append({"name": spec["name"], "request": request,
                         "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": script}}]})
    requests.append({
        "name": "Серия запросов превышает частотный лимит и даёт 429 с Retry-After",
        "request": {"method": "GET", "url": "{{baseUrl}}/api/v1/movies"},
        "event": [{"listen": "test", "script": {"type": "text/javascript", "exec": [
            "const url = pm.variables.replaceIn('{{baseUrl}}/api/v1/movies');",
            "let remaining = 125;",
            "function poll() {",
            "  pm.sendRequest(url, (err, res) => {",
            "    if (!err && res.code === 429) {",
            "      pm.test('429 со временем ожидания', () => {",
            "        pm.expect(res.json().error.code).to.eql('RATE_LIMITED');",
            "        pm.expect(Number(res.headers.get('Retry-After'))).to.be.above(0);",
            "      });",
            "    } else if (!err && --remaining > 0) { poll(); }",
            "    else { pm.test('Лимит должен сработать', () => pm.expect(false).to.eql(true)); }",
            "  });",
            "}",
            "poll();",
        ]}}],
    })
    collection = {
        "info": {"name": "КиноПоток — лабораторная № 6",
                 "description": "Используйте чистую учебную БД. Вставьте confirmCode после регистрации, resetCode после запроса восстановления. Коды лежат в локальном почтовом каталоге. Последний сценарий выполняется отдельно, после основных проверок.",
                 "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "variable": [{"key": "baseUrl", "value": "http://127.0.0.1:8000"},
                     {"key": "confirmCode", "value": ""}, {"key": "resetCode", "value": ""}],
        "item": requests,
    }
    Path(path).write_text(json.dumps(collection, ensure_ascii=False, indent=2), encoding="utf-8")


async def execute(output_path, postgres=False):
    with tempfile.TemporaryDirectory(dir=Path(output_path).resolve().parent) as root:
        os.environ.update(SQLITE_PATH=str(Path(root) / "test.sqlite3"), MAILBOX_PATH=str(Path(root) / "mail"),
                          DEMO_ADMIN_PASSWORD=PASSWORD)
        if postgres:
            if not os.getenv("DATABASE_URL"):
                raise ValueError("Укажите DATABASE_URL для чистой тестовой PostgreSQL")
        else:
            os.environ.pop("DATABASE_URL", None)
        os.environ.pop("SMTP_HOST", None)
        from main import app, requests_by_ip
        from security import digest

        values = {}
        report = []
        async with app.router.lifespan_context(app), AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test",
        ) as client:
            for spec in scenario():
                for kind in ("confirm", "reset"):
                    code_file = Path(root) / "mail" / f"{digest(USER)}-{kind}.json"
                    if code_file.exists():
                        values[kind + "Code"] = json.loads(code_file.read_text())["code"]
                path = request_path(spec)
                raw = json.dumps(spec["body"], ensure_ascii=False)
                for key, value in values.items():
                    path = path.replace("{{" + key + "}}", value)
                    raw = raw.replace("{{" + key + "}}", value)
                headers = {}
                if role := spec["role"]:
                    headers["X-User-Id"] = {"user": USER, "operator": OPERATOR, "admin": ADMIN}[role]
                    headers["Authorization"] = "Bearer " + values[role + "Token"]
                body = json.loads(raw)
                if body is not None:
                    headers["Content-Type"] = "application/json"
                response = await client.request(spec["method"], path, json=body, headers=headers)
                label = spec["name"]
                assert response.status_code == spec["status"], (label, response.status_code, response.text)
                result = response.json() if response.content else None
                if spec["code"]:
                    assert result["error"]["code"] == spec["code"], (label, result)
                    assert isinstance(result["error"]["details"], list)
                elif result is not None:
                    payload = result["data"]
                    if isinstance(spec["expected"], dict):
                        assert all(payload[k] == v for k, v in spec["expected"].items()), (label, result)
                    elif isinstance(spec["expected"], list):
                        assert sorted(row["id"] for row in payload) == sorted(spec["expected"]), (label, result)
                    for var, key in (spec["save"] or {}).items():
                        values[var] = payload[key]
                    if spec["absent"]:
                        assert all(spec["absent"] not in row for row in (payload if isinstance(payload, list) else [payload]))
                    if isinstance(payload, dict) and "token" in payload:
                        payload["token"] = "[скрыт]"
                if "Authorization" in headers:
                    headers["Authorization"] = "Bearer [скрыт]"
                report.append({"name": label, "method": spec["method"], "path": path, "headers": headers,
                               "body": spec["body"], "status": response.status_code, "response": result})
                print(f"PASS {response.status_code} {label}")
            requests_by_ip.clear()
            import main
            for _ in range(main.LIMIT):
                assert (await client.get("/api/v1/movies")).status_code == 200
            response = await client.get("/api/v1/movies")
            assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
            assert response.json()["error"]["code"] == "RATE_LIMITED"
            report.append({"name": "Частотный лимит", "method": "GET", "path": "/api/v1/movies",
                           "headers": {}, "body": None, "status": 429, "response": response.json(),
                           "response_headers": {"Retry-After": response.headers["Retry-After"]}})
            print("PASS 429 Частотный лимит")
        Path(output_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Проверок пройдено: {len(report)}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--collection", default="Kinopotok.postman_collection.json")
    parser.add_argument("--results", default="test-results.json")
    parser.add_argument("--postgres", action="store_true", help="Проверять отдельную PostgreSQL с начальной схемой и данными")
    args = parser.parse_args()
    build_collection(args.collection)
    asyncio.run(execute(args.results, args.postgres))
