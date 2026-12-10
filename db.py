import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DSN = os.getenv("DATABASE_URL")
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", "kinopotok.sqlite3"))
SQL_DIR = Path(__file__).with_name("db")


class Database:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, *params):
        return self.connection.execute(sql.replace("?", "%s") if DSN else sql, params)

    def one(self, sql, *params):
        row = self.execute(sql, *params).fetchone()
        return dict(row) if row is not None else None

    def all(self, sql, *params):
        return [dict(row) for row in self.execute(sql, *params).fetchall()]


@contextmanager
def database():
    if DSN:
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(DSN, row_factory=dict_row)
    else:
        conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield Database(conn)
    finally:
        conn.close()


def connection():
    with database() as db:
        yield db


def init_db():
    with database() as db:
        scripts = ["01-schema.sql"]
        if not DSN and db.one("PRAGMA user_version")["user_version"] == 0:
            scripts.append("02-seed.sql")
        for name in scripts:
            sql = (SQL_DIR / name).read_text(encoding="utf-8")
            for statement in sql.split(";"):
                if statement.strip():
                    db.execute(statement)
        if len(scripts) == 2:
            db.execute("PRAGMA user_version=1")
