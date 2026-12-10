from collections import defaultdict, deque
from contextlib import asynccontextmanager
import os
import secrets
from threading import Lock
import time
from typing import Annotated, Generic, TypeVar
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

import models as m
from db import Database, connection, database, init_db
from security import create_code, digest, hash_password, verify_password
from task import router

PREFIX = "/api/v1"
LIMIT = int(os.getenv("RATE_LIMIT", "120"))
WINDOW = 60
requests_by_ip = defaultdict(deque)
rate_lock = Lock()

T = TypeVar("T")


class Data(BaseModel, Generic[T]):
    data: T


class ApiError(Exception):
    def __init__(self, status, code, message, details=()):
        self.status = status
        self.code = code
        self.message = message
        self.details = list(details)

    def response(self, headers=None):
        return JSONResponse(status_code=self.status, headers=headers, content={"error": {
            "code": self.code, "message": self.message, "details": self.details,
        }})


def fail(status, code, message):
    raise ApiError(status, code, message)


@asynccontextmanager
async def lifespan(app):
    init_db()
    if password := os.getenv("DEMO_ADMIN_PASSWORD"):
        with database() as db:
            db.execute(
                "INSERT INTO accounts(id,email,password_hash,full_name,role,email_confirmed) "
                "VALUES(?,?,?,?,?,true) ON CONFLICT(email) DO NOTHING",
                str(uuid4()), "admin@kinopotok.example", hash_password(password), "Администратор Демо", "ADMIN",
            )
    yield


app = FastAPI(title="КиноПоток REST API", version="1.0.0", lifespan=lifespan)
app.include_router(router, responses={400: {"model": m.ErrorResponse}, 429: {"model": m.ErrorResponse}})


@app.exception_handler(ApiError)
async def api_error(request, exc):
    return exc.response()


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    details = [
        {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
        for item in exc.errors()
    ]
    return ApiError(400, "VALIDATION_ERROR", "Переданные данные не прошли проверку", details).response()


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return ApiError(exc.status_code, "HTTP_ERROR", str(exc.detail)).response(exc.headers)


@app.middleware("http")
async def rate_limit(request, call_next):
    if not request.url.path.startswith(PREFIX + "/"):
        return await call_next(request)
    now = time.monotonic()
    ip = request.client.host if request.client else "local"
    with rate_lock:
        for key in list(requests_by_ip):
            history = requests_by_ip[key]
            while history and now - history[0] >= WINDOW:
                history.popleft()
            if not history:
                del requests_by_ip[key]
        history = requests_by_ip[ip]
        if len(history) >= LIMIT:
            return ApiError(429, "RATE_LIMITED", "Превышен лимит запросов").response({
                "Retry-After": str(max(1, int(WINDOW - (now - history[0])) + 1)),
            })
        history.append(now)
    return await call_next(request)


def lookup_session(email, authorization):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 160 or len(email) > 320:
        return None
    with database() as db:
        return db.one(
            "SELECT * FROM accounts WHERE email=? AND session_hash=? AND is_logged_in=true AND is_blocked=false",
            email.strip().lower(), digest(token),
        )


@app.middleware("http")
async def role_access(request, call_next):
    path = request.url.path.rstrip("/")
    if not path.startswith(PREFIX + "/"):
        return await call_next(request)
    email = request.headers.get("X-User-Id", "")
    authorization = request.headers.get("Authorization", "")
    actor = await run_in_threadpool(lookup_session, email, authorization) if email and authorization else None
    request.state.actor = actor
    guest_paths = {"register", "confirm-email", "login", "request-reset", "password-reset"}
    if actor and path.removeprefix(PREFIX + "/auth/") in guest_paths:
        return ApiError(403, "ALREADY_AUTHENTICATED", "Эта операция доступна гостю").response()
    roles = None
    if path.startswith(PREFIX + "/manage/"):
        roles = {"ADMIN"} if path.startswith((PREFIX + "/manage/genres", PREFIX + "/manage/operators")) else {"ADMIN", "OPERATOR"}
    elif path.endswith("/play"):
        roles = {"USER", "OPERATOR", "ADMIN"}
    elif path in {PREFIX + "/account", PREFIX + "/auth/logout"}:
        roles = {"USER", "OPERATOR", "ADMIN"}
    if roles is not None:
        if not actor:
            return ApiError(401, "UNAUTHORIZED", "Требуется вход в систему").response()
        if actor["role"] not in roles:
            return ApiError(403, "FORBIDDEN", "Операция недоступна для этой роли").response()
    return await call_next(request)


DB = Annotated[Database, Depends(connection)]
bearer = HTTPBearer(auto_error=False, description="Токен из data.token ответа /api/v1/auth/login")


def actor(request: Request, x_user_id: Annotated[str, Header(description="Email текущей учётной записи")],
          authorization: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]):
    return request.state.actor


Actor = Annotated[dict, Depends(actor)]

ERRORS = {
    400: "Ошибка входных данных",
    401: "Требуется вход или неверные учётные данные",
    403: "Действие запрещено",
    404: "Ресурс отсутствует",
    409: "Конфликт состояния ресурса",
    429: "Превышен лимит запросов",
}


def errors(*statuses):
    result = {
        status: {"model": m.ErrorResponse, "description": ERRORS[status]}
        for status in (*statuses, 429)
    }
    result[429]["headers"] = {"Retry-After": {"schema": {"type": "integer"}, "description": "Секунды до следующей попытки"}}
    return result


def data(result):
    return {"data": result}


def account_view(row):
    return {
        "id": row["id"], "email": row["email"], "fullName": row["full_name"], "role": row["role"],
        "emailConfirmed": row["email_confirmed"], "isBlocked": row["is_blocked"],
        "subscriptionActive": row["subscription_active"],
    }


def account_by_email(db, email):
    return db.one("SELECT * FROM accounts WHERE email=?", email)


def insert_account(db, payload, role):
    identifier = str(uuid4())
    confirmed = role == "OPERATOR"
    result = db.execute(
        "INSERT INTO accounts(id,email,password_hash,full_name,role,email_confirmed) "
        "VALUES(?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
        identifier, payload.email, hash_password(payload.password), payload.fullName, role, confirmed,
    )
    if result.rowcount == 0:
        fail(409, "EMAIL_ALREADY_EXISTS", "Email уже зарегистрирован")
    return {"accountId": identifier, "email": payload.email}


def consume_code(db, payload, kind, sql, *params):
    result = db.execute(
        sql + ", code_hash=NULL, code_kind=NULL, code_expires=NULL, updated_at=CURRENT_TIMESTAMP "
        "WHERE email=? AND code_hash=? AND code_kind=? AND code_expires>=?",
        *params, payload.email, digest(payload.code), kind, int(time.time()),
    )
    if result.rowcount != 1:
        fail(400, "INVALID_CODE", "Код неверен, уже использован или истёк")


@app.post(PREFIX + "/auth/register", status_code=201, response_model=Data[m.CreatedAccount], responses=errors(400, 403, 409), tags=["Учётная запись"])
def register(payload: m.Registration, db: DB):
    """Создаёт USER и отправляет одноразовый код подтверждения."""
    created = insert_account(db, payload, "USER")
    create_code(db, payload.email, "confirm")
    return data(created)


@app.post(PREFIX + "/auth/confirm-email", response_model=Data[m.Confirmation], responses=errors(400, 403, 404, 409), tags=["Учётная запись"])
def confirm_email(payload: m.Code, db: DB):
    """Подтверждает зарегистрированный email одноразовым кодом."""
    row = account_by_email(db, payload.email)
    if not row:
        fail(404, "ACCOUNT_NOT_FOUND", "Учётная запись не найдена")
    if row["email_confirmed"]:
        fail(409, "EMAIL_ALREADY_CONFIRMED", "Email уже подтверждён")
    consume_code(db, payload, "confirm", "UPDATE accounts SET email_confirmed=true")
    return data({"emailConfirmed": True})


@app.post(PREFIX + "/auth/login", response_model=Data[m.SignedIn], responses=errors(400, 401, 403), tags=["Учётная запись"])
def login(payload: m.Login, db: DB):
    """Проверяет пароль и возвращает токен новой сессии, заменяя предыдущую."""
    row = account_by_email(db, payload.email)
    if not row or not verify_password(payload.password, row["password_hash"]):
        fail(401, "INVALID_CREDENTIALS", "Неверные учётные данные")
    if row["is_blocked"]:
        fail(403, "ACCOUNT_BLOCKED", "Учётная запись заблокирована")
    if not row["email_confirmed"]:
        fail(403, "EMAIL_NOT_CONFIRMED", "Сначала подтвердите email")
    token = secrets.token_urlsafe(32)
    result = db.execute(
        "UPDATE accounts SET is_logged_in=true, session_hash=?, updated_at=CURRENT_TIMESTAMP "
        "WHERE id=? AND password_hash=? AND is_blocked=false",
        digest(token), row["id"], row["password_hash"],
    )
    if not result.rowcount:
        fail(401, "INVALID_CREDENTIALS", "Учётные данные изменились")
    return data({**account_view(row), "token": token})


@app.post(PREFIX + "/auth/request-reset", response_model=Data[m.Acknowledgment], responses=errors(400, 403), tags=["Учётная запись"])
def request_reset(payload: m.EmailInput, db: DB):
    """Отправляет код подтверждённой активной учётной записи и возвращает одинаковый ответ для любого email."""
    row = account_by_email(db, payload.email)
    if row and row["email_confirmed"] and not row["is_blocked"]:
        create_code(db, payload.email, "reset")
    return data({"ok": True})


@app.post(PREFIX + "/auth/password-reset", response_model=Data[m.PasswordChanged], responses=errors(400, 403), tags=["Учётная запись"])
def reset_password(payload: m.Reset, db: DB):
    """Меняет пароль по одноразовому коду и завершает существующую сессию."""
    consume_code(db, payload, "reset",
                 "UPDATE accounts SET password_hash=?, is_logged_in=false, session_hash=NULL",
                 hash_password(payload.newPassword))
    return data({"passwordChanged": True})


@app.get(PREFIX + "/account", response_model=Data[m.Account], responses=errors(401), tags=["Учётная запись"])
def profile(current: Actor):
    """Возвращает только собственный профиль текущей сессии."""
    return data(account_view(current))


@app.post(PREFIX + "/auth/logout", response_model=Data[m.LoggedOut], responses=errors(401), tags=["Учётная запись"])
def logout(current: Actor, db: DB):
    """Завершает текущую сессию."""
    db.execute(
        "UPDATE accounts SET is_logged_in=false, session_hash=NULL, updated_at=CURRENT_TIMESTAMP WHERE id=? AND session_hash=?",
        current["id"], current["session_hash"],
    )
    return data({"loggedOut": True})


def movie_by_id(db, identifier, public=False):
    sql = "SELECT * FROM movies WHERE id=?"
    if public:
        sql += " AND status='PUBLISHED'"
    if row := db.one(sql, str(identifier)):
        return row
    fail(404, "MOVIE_NOT_FOUND", "Фильм не найден")


def movie_view(row):
    return {
        "id": row["id"], "title": row["title"], "description": row["description"],
        "releaseYear": row["release_year"], "durationMinutes": row["duration_minutes"],
        "genreId": row["genre_id"], "ageRating": row["age_rating"], "status": row["status"],
        "paid": row["paid"], "mediaUrl": row["media_url"],
    }


@app.get(PREFIX + "/movies", response_model=Data[list[m.MovieCard]], responses=errors(400), tags=["Каталог"])
def list_movies(db: DB, q: Annotated[str | None, Query(max_length=200)] = None, genreId: UUID | None = None,
                year: Annotated[int | None, Query(ge=1888, le=2100)] = None, paid: bool | None = None):
    """Поиск по названию и фильтрация опубликованных фильмов по жанру, году и доступу."""
    sql = ["SELECT * FROM movies WHERE status='PUBLISHED'"]
    params = []
    for column, value in (("genre_id", str(genreId) if genreId else None), ("release_year", year), ("paid", paid)):
        if value is not None:
            sql.append(f"AND {column}=?")
            params.append(value)
    rows = db.all(" ".join(sql) + " ORDER BY title,id", *params)
    return data([movie_view(row) for row in rows if q is None or q.casefold() in row["title"].casefold()])


@app.get(PREFIX + "/movies/{movie_id}", response_model=Data[m.MovieCard], responses=errors(400, 404), tags=["Каталог"])
def movie_card(movie_id: UUID, db: DB):
    """Возвращает публичные данные опубликованного фильма."""
    return data(movie_view(movie_by_id(db, movie_id, public=True)))


@app.get(PREFIX + "/movies/{movie_id}/play", response_model=Data[m.Playback], responses=errors(400, 401, 403, 404), tags=["Каталог"])
def playback(movie_id: UUID, current: Actor, db: DB):
    """Возвращает адрес видео с учётом статуса публикации и подписки."""
    row = movie_by_id(db, movie_id, public=True)
    if row["paid"] and current["role"] == "USER" and not current["subscription_active"]:
        fail(403, "SUBSCRIPTION_REQUIRED", "Для просмотра требуется активная подписка")
    return data({"mediaUrl": row["media_url"]})


@app.get(PREFIX + "/genres", response_model=Data[list[m.Genre]], responses=errors(), tags=["Каталог"])
def list_genres(db: DB):
    """Возвращает жанры для каталога и формы фильма."""
    return data(db.all("SELECT * FROM genres ORDER BY name,id"))


@app.get(PREFIX + "/manage/movies", response_model=Data[list[m.ManagedMovie]], responses=errors(401, 403), tags=["Управление фильмами"])
def managed_movies(current: Actor, db: DB):
    """Показывает сотрудникам фильмы всех статусов."""
    return data([movie_view(row) for row in db.all("SELECT * FROM movies ORDER BY title,id")])


@app.get(PREFIX + "/manage/movies/{movie_id}", response_model=Data[m.ManagedMovie], responses=errors(400, 401, 403, 404), tags=["Управление фильмами"])
def managed_movie(movie_id: UUID, current: Actor, db: DB):
    """Открывает для редактирования карточку фильма любого статуса."""
    return data(movie_view(movie_by_id(db, movie_id)))


def movie_values(payload, db):
    if not db.one("SELECT id FROM genres WHERE id=?", str(payload.genreId)):
        fail(404, "GENRE_NOT_FOUND", "Жанр не найден")
    return (payload.title, payload.description, payload.releaseYear, payload.durationMinutes,
            str(payload.genreId), payload.ageRating, str(payload.mediaUrl), payload.status, payload.paid)


@app.post(PREFIX + "/manage/movies", status_code=201, response_model=Data[m.ManagedMovie], responses=errors(400, 401, 403, 404), tags=["Управление фильмами"])
def create_movie(payload: m.MovieInput, current: Actor, db: DB):
    """Добавляет фильм с выбранными жанром, статусом публикации и типом доступа."""
    identifier = str(uuid4())
    db.execute(
        "INSERT INTO movies(title,description,release_year,duration_minutes,genre_id,age_rating,media_url,status,paid,id) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)", *movie_values(payload, db), identifier,
    )
    return data(movie_view(movie_by_id(db, identifier)))


@app.put(PREFIX + "/manage/movies/{movie_id}", response_model=Data[m.ManagedMovie], responses=errors(400, 401, 403, 404), tags=["Управление фильмами"])
def update_movie(movie_id: UUID, payload: m.MovieInput, current: Actor, db: DB):
    """Заменяет данные фильма, включая статус публикации."""
    result = db.execute(
        "UPDATE movies SET title=?,description=?,release_year=?,duration_minutes=?,genre_id=?,age_rating=?,"
        "media_url=?,status=?,paid=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
        *movie_values(payload, db), str(movie_id),
    )
    if not result.rowcount:
        fail(404, "MOVIE_NOT_FOUND", "Фильм не найден")
    return data(movie_view(movie_by_id(db, movie_id)))


@app.delete(PREFIX + "/manage/movies/{movie_id}", status_code=204, responses=errors(400, 401, 403, 404), tags=["Управление фильмами"])
def delete_movie(movie_id: UUID, current: Actor, db: DB):
    """Удаляет запись фильма из каталога."""
    if not db.execute("DELETE FROM movies WHERE id=?", str(movie_id)).rowcount:
        fail(404, "MOVIE_NOT_FOUND", "Фильм не найден")
    return Response(status_code=204)


@app.post(PREFIX + "/manage/genres", response_model=Data[m.Genre], status_code=201, responses=errors(400, 401, 403, 409), tags=["Управление жанрами"])
def create_genre(payload: m.GenreInput, current: Actor, db: DB):
    """Создаёт жанр с уникальным названием."""
    identifier = str(uuid4())
    result = db.execute("INSERT INTO genres(id,name,description) VALUES(?,?,?) ON CONFLICT(name) DO NOTHING",
                        identifier, payload.name, payload.description)
    if not result.rowcount:
        fail(409, "GENRE_EXISTS", "Жанр с таким названием существует")
    return data({"id": identifier, **payload.model_dump()})


@app.put(PREFIX + "/manage/genres/{genre_id}", response_model=Data[m.Genre], responses=errors(400, 401, 403, 404, 409), tags=["Управление жанрами"])
def update_genre(genre_id: UUID, payload: m.GenreInput, current: Actor, db: DB):
    """Обновляет имя и описание жанра."""
    if db.one("SELECT id FROM genres WHERE name=? AND id<>?", payload.name, str(genre_id)):
        fail(409, "GENRE_EXISTS", "Жанр с таким названием существует")
    if not db.execute("UPDATE genres SET name=?,description=? WHERE id=?",
                      payload.name, payload.description, str(genre_id)).rowcount:
        fail(404, "GENRE_NOT_FOUND", "Жанр не найден")
    return data({"id": genre_id, **payload.model_dump()})


@app.delete(PREFIX + "/manage/genres/{genre_id}", status_code=204, responses=errors(400, 401, 403, 404, 409), tags=["Управление жанрами"])
def delete_genre(genre_id: UUID, current: Actor, db: DB):
    """Удаляет жанр без привязанных фильмов."""
    if db.one("SELECT id FROM movies WHERE genre_id=? LIMIT 1", str(genre_id)):
        fail(409, "GENRE_IN_USE", "К жанру привязаны фильмы")
    if not db.execute("DELETE FROM genres WHERE id=?", str(genre_id)).rowcount:
        fail(404, "GENRE_NOT_FOUND", "Жанр не найден")
    return Response(status_code=204)


@app.get(PREFIX + "/manage/users", response_model=Data[list[m.Account]], responses=errors(401, 403), tags=["Управление профилями"])
def users(current: Actor, db: DB):
    """Показывает сотруднику список пользователей."""
    return data([account_view(row) for row in db.all("SELECT * FROM accounts WHERE role='USER' ORDER BY email")])


@app.patch(PREFIX + "/manage/users/{account_id}", response_model=Data[m.Account], responses=errors(400, 401, 403, 404), tags=["Управление профилями"])
def update_user(account_id: UUID, payload: m.ProfileUpdate, current: Actor, db: DB):
    """Меняет ФИО пользователя, сохраняя роль и остальные настройки."""
    row = db.one(
        "UPDATE accounts SET full_name=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND role='USER' RETURNING *",
        payload.fullName, str(account_id),
    )
    if not row:
        fail(404, "ACCOUNT_NOT_FOUND", "Пользователь не найден")
    return data(account_view(row))


@app.get(PREFIX + "/manage/operators", response_model=Data[list[m.Account]], responses=errors(401, 403), tags=["Управление операторами"])
def operators(current: Actor, db: DB):
    """Показывает администратору список операторов."""
    return data([account_view(row) for row in db.all("SELECT * FROM accounts WHERE role='OPERATOR' ORDER BY email")])


@app.post(PREFIX + "/manage/operators", response_model=Data[m.CreatedAccount], status_code=201, responses=errors(400, 401, 403, 409), tags=["Управление операторами"])
def create_operator(payload: m.Registration, current: Actor, db: DB):
    """Создаёт подтверждённую учётную запись оператора."""
    return data(insert_account(db, payload, "OPERATOR"))


@app.patch(PREFIX + "/manage/operators/{account_id}", response_model=Data[m.Account], responses=errors(400, 401, 403, 404), tags=["Управление операторами"])
def update_operator(account_id: UUID, payload: m.OperatorUpdate, current: Actor, db: DB):
    """Обновляет ФИО оператора и статус блокировки. Блокировка завершает сессию."""
    row = db.one(
        "UPDATE accounts SET full_name=?, is_blocked=?, "
        "is_logged_in=CASE WHEN ? THEN false ELSE is_logged_in END, "
        "session_hash=CASE WHEN ? THEN NULL ELSE session_hash END, updated_at=CURRENT_TIMESTAMP "
        "WHERE id=? AND role='OPERATOR' RETURNING *",
        payload.fullName, payload.isBlocked, payload.isBlocked, payload.isBlocked, str(account_id),
    )
    if not row:
        fail(404, "ACCOUNT_NOT_FOUND", "Оператор не найден")
    return data(account_view(row))


@app.get("/health", response_model=Data[m.Acknowledgment], tags=["Состояние"])
def health(db: DB):
    """Проверяет, что приложение подключено к базе данных."""
    db.one("SELECT 1")
    return data({"ok": True})


native_openapi = app.openapi


def describe_openapi():
    schema = native_openapi()
    for path in schema["paths"].values():
        for operation in path.values():
            operation["responses"].pop("422", None)
    return schema


app.openapi = describe_openapi
