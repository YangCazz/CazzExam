"""Local credentials and revocable browser sessions."""

from contextlib import closing, contextmanager
import hashlib
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
from time import time
import unicodedata

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, SecretStr, StrictStr


SESSION_COOKIE = "cazzexam_session"
COOKIE_PATH = "/api/v1"
SESSION_AGE = 30 * 24 * 60 * 60
SCHEMA = """
CREATE TABLE IF NOT EXISTS account (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    username_key TEXT NOT NULL UNIQUE,
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS account_session (
    token_hash BLOB PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES account(id),
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS account_session_expiration ON account_session (expires_at);
"""

router = APIRouter(prefix=f"{COOKIE_PATH}/account")


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: StrictStr
    password: SecretStr


class AccountStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.lock = Lock()


@contextmanager
def open_accounts(directory: Path | None):
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
    db_path = directory / "accounts.sqlite3" if directory is not None else ":memory:"
    with closing(sqlite3.connect(db_path, check_same_thread=False)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        yield AccountStore(db)


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


def token_digest(token: str | None) -> bytes | None:
    if not token or len(token) != 43 or not token.isascii():
        return None
    return hashlib.sha256(token.encode("ascii")).digest()


def require_same_origin(request: Request):
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "请从 CazzExam 页面发起此操作。")


def active_account(request: Request):
    digest = token_digest(request.cookies.get(SESSION_COOKIE))
    if digest is None:
        return None
    store = request.app.state.accounts
    with store.lock:
        return store.db.execute("""
            SELECT account.id, account.username
            FROM account_session JOIN account ON account.id = account_session.account_id
            WHERE account_session.token_hash = ? AND account_session.expires_at > ?
        """, (digest, int(time()))).fetchone()


def add_session(db: sqlite3.Connection, request: Request, account_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time())
    db.execute("DELETE FROM account_session WHERE expires_at <= ?", (now,))
    db.execute("DELETE FROM account_session WHERE token_hash = ?", (token_digest(request.cookies.get(SESSION_COOKIE)),))
    db.execute("INSERT INTO account_session VALUES (?, ?, ?)", (token_digest(token), account_id, now + SESSION_AGE))
    return token


def send_session(request: Request, response: Response, token: str, account_id: str, username: str):
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_AGE, path=COOKIE_PATH,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"account": {"id": account_id, "username": username}}


@router.get("")
def current_account(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    account = active_account(request)
    return {"account": dict(account) if account is not None else None}


@router.post("/register", status_code=201)
def register(credentials: Credentials, request: Request, response: Response):
    require_same_origin(request)
    username = unicodedata.normalize("NFKC", credentials.username).strip()
    if not 2 <= len(username) <= 32 or not all(char.isalnum() or char in "_-" for char in username):
        raise HTTPException(422, "用户名须为 2 到 32 个字，可使用文字、数字、下划线或连字符。")
    password = credentials.password.get_secret_value()
    if not 8 <= len(password) <= 128 or not password.strip():
        raise HTTPException(422, "密码须为 8 到 128 个字符，且不能全为空白。")

    account_id = secrets.token_hex(16)
    salt = secrets.token_bytes(16)
    digest = password_digest(password, salt)
    store = request.app.state.accounts
    with store.lock, store.db:
        row = store.db.execute("""
            INSERT INTO account (id, username, username_key, salt, password_hash)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(username_key) DO NOTHING
            RETURNING id
        """, (account_id, username, username.casefold(), salt, digest)).fetchone()
        if row is None:
            raise HTTPException(409, "这个用户名已注册。")
        token = add_session(store.db, request, account_id)
    return send_session(request, response, token, account_id, username)


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    require_same_origin(request)
    username = unicodedata.normalize("NFKC", credentials.username).strip()
    password = credentials.password.get_secret_value()
    if not 2 <= len(username) <= 32 or not 8 <= len(password) <= 128:
        raise HTTPException(401, "用户名或密码有误。")

    store = request.app.state.accounts
    with store.lock:
        account = store.db.execute("""
            SELECT id, username, salt, password_hash FROM account WHERE username_key = ?
        """, (username.casefold(),)).fetchone()
    digest = password_digest(password, account["salt"] if account is not None else b"\0" * 16)
    if account is None or not secrets.compare_digest(digest, account["password_hash"]):
        raise HTTPException(401, "用户名或密码有误。")

    with store.lock, store.db:
        token = add_session(store.db, request, account["id"])
    return send_session(request, response, token, account["id"], account["username"])


@router.post("/logout")
def logout(request: Request, response: Response):
    require_same_origin(request)
    digest = token_digest(request.cookies.get(SESSION_COOKIE))
    if digest is not None:
        store = request.app.state.accounts
        with store.lock, store.db:
            store.db.execute("DELETE FROM account_session WHERE token_hash = ?", (digest,))
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return {"account": None}
