import hashlib
import hmac
import json
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path

ROUNDS = 310_000


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ROUNDS)
    return f"{salt}:{value.hex()}"


def verify_password(password, stored):
    return hmac.compare_digest(hash_password(password, stored.split(":", 1)[0]), stored)


def create_code(db, email, kind):
    code = secrets.token_urlsafe(24)
    db.execute(
        "UPDATE accounts SET code_hash=?, code_kind=?, code_expires=?, updated_at=CURRENT_TIMESTAMP WHERE email=?",
        digest(code), kind, int(time.time()) + 900, email,
    )
    if host := os.getenv("SMTP_HOST"):
        message = EmailMessage()
        message["From"] = os.environ["SMTP_FROM"]
        message["To"] = email
        message["Subject"] = "КиноПоток — код подтверждения"
        message.set_content(f"Ваш одноразовый код: {code}. Срок действия — 15 минут.")
        with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465")),
                              context=ssl.create_default_context(), timeout=10) as smtp:
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(message)
    else:
        directory = Path(os.getenv("MAILBOX_PATH", ".mailbox"))
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{digest(email)}-{kind}.json"
        temporary = target.with_name(f"{secrets.token_hex(16)}.tmp")
        temporary.write_text(json.dumps({"email": email, "code": code}), encoding="utf-8")
        temporary.replace(target)
