"""Initialize a new managed PostgreSQL database before the backend starts."""
import os
import sys

from db import DSN, SQL_DIR, database, init_db


if __name__ == "__main__":
    if not DSN:
        raise SystemExit("DATABASE_URL is required for the Render deployment")

    with database() as db:
        db.execute("SELECT pg_advisory_xact_lock(11629)")
        init_db()
        db.execute("CREATE TABLE IF NOT EXISTS deployment_bootstrap (name text PRIMARY KEY)")
        marker = db.one(
            "INSERT INTO deployment_bootstrap (name) VALUES (?) ON CONFLICT DO NOTHING RETURNING name",
            "demo-catalog-v1",
        )
        if marker:
            seed = (SQL_DIR / "02-seed.sql").read_text(encoding="utf-8")
            for statement in seed.split(";"):
                if statement.strip():
                    db.execute(statement)

    if sys.argv[1:] == ["--serve"]:
        os.execv(sys.executable, [
            sys.executable, "-m", "uvicorn", "main:app",
            "--host", "0.0.0.0", "--port", os.environ.get("PORT", "10000"),
        ])
