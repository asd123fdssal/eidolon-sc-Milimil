"""Apple Web Push subscriptions and a durable delivery queue."""

import asyncio
import base64
import json
import logging
import re
import sqlite3
from binascii import Error
from collections.abc import Callable, Mapping
from hashlib import sha256
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI, HTTPException, Request, Response
from py_vapid import Vapid
from pydantic import BaseModel, Field
from pywebpush import WebPusher

from eidolon.characters import Character
from eidolon.data_access import Database
from eidolon.delivery_cues import without_cues
from eidolon.sessions import SESSION_COOKIE, UserId

log = logging.getLogger(__name__)
TTL = 3600
NOTIFICATIONS = """
    SELECT 'chat' AS kind, m.id, c.character_id, unixepoch(m.created_at) AS at,
           m.zh, m.ja, m.text
    FROM conversations c JOIN messages m ON m.conversation_id = c.id
    WHERE c.user_id = :user AND m.role = 'character' AND unixepoch(m.created_at) <= unixepoch()
    UNION ALL
    SELECT 'moment', m.id, NULL, unixepoch(m.posted_at), NULL, NULL, NULL
    FROM moments m
    WHERE :feed AND m.user_id = :user
        AND unixepoch(m.posted_at) BETWEEN unixepoch() - 2592000 AND unixepoch()
        AND NOT EXISTS (SELECT 1 FROM moments_off WHERE user_id = :user)
    ORDER BY at DESC, kind DESC, id DESC
    LIMIT 50
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS push_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    private_key TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
    keys TEXT NOT NULL,
    chat INTEGER NOT NULL DEFAULT 1,
    feed TEXT NOT NULL DEFAULT 'instant'
);
CREATE INDEX IF NOT EXISTS push_by_user ON push_subscriptions(user_id);
CREATE TABLE IF NOT EXISTS push_preferences (
    session_hash TEXT PRIMARY KEY REFERENCES sessions(token_hash) ON DELETE CASCADE,
    chat INTEGER NOT NULL,
    feed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push_delivery (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    endpoint TEXT NOT NULL REFERENCES push_subscriptions(endpoint) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    send_after INTEGER NOT NULL DEFAULT (unixepoch()),
    attempts INTEGER NOT NULL DEFAULT 0,
    message_id INTEGER REFERENCES messages(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS push_delivery_endpoint ON push_delivery(endpoint);
CREATE UNIQUE INDEX IF NOT EXISTS push_digest ON push_delivery(endpoint, target)
    WHERE kind = 'digest';
CREATE TABLE IF NOT EXISTS push_unread_replies (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS push_unread_by_conversation ON push_unread_replies(conversation_id);
DROP TRIGGER IF EXISTS push_chat;
DROP TRIGGER IF EXISTS push_moment;
CREATE TRIGGER push_chat AFTER INSERT ON messages
WHEN NEW.role = 'character' AND unixepoch(NEW.created_at) >= unixepoch() - 300
BEGIN
    INSERT INTO push_unread_replies(message_id, conversation_id)
    VALUES (NEW.id, NEW.conversation_id);
    INSERT INTO push_delivery(endpoint, kind, target, message_id)
    SELECT s.endpoint, 'chat', c.character_id, NEW.id FROM conversations c
        JOIN push_subscriptions s USING(user_id)
        JOIN sessions t ON t.token_hash = s.session_hash
    WHERE c.id = NEW.conversation_id AND t.expires_at > unixepoch() AND s.chat;
END;
CREATE TRIGGER push_moment AFTER INSERT ON moments
WHEN unixepoch(NEW.posted_at) >= unixepoch() - 300
BEGIN
    INSERT INTO push_delivery(endpoint, kind, target, created_at, send_after)
    SELECT s.endpoint, 'moment', NEW.id,
        max(unixepoch(), unixepoch(NEW.posted_at)), max(unixepoch(), unixepoch(NEW.posted_at))
        FROM push_subscriptions s JOIN sessions t ON t.token_hash = s.session_hash
    WHERE s.user_id = NEW.user_id AND t.expires_at > unixepoch() AND s.feed = 'instant';
    -- 11:00 UTC is 20:00 in Seoul. Posts at or after the cutoff go to the next digest.
    INSERT OR IGNORE INTO push_delivery(endpoint, kind, target, created_at, send_after)
    SELECT s.endpoint, 'digest', slot.at, slot.at, slot.at
        FROM push_subscriptions s JOIN sessions t ON t.token_hash = s.session_hash
        CROSS JOIN (
            SELECT (max(unixepoch(), unixepoch(NEW.posted_at)) - 39600) / 86400
                * 86400 + 126000 AS at
        ) slot
    WHERE s.user_id = NEW.user_id AND t.expires_at > unixepoch() AND s.feed = 'daily';
END;
"""


def _encoded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _valid_endpoint(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return (
            parts.scheme == "https"
            and re.fullmatch(r"(?:[a-z0-9-]+\.)*push\.apple\.com", parts.netloc) is not None
            and parts.path.startswith("/")
            and not parts.fragment
            and not any(ord(c) <= 32 or ord(c) >= 127 for c in value)
        )
    except ValueError:
        return False


class PushKeys(BaseModel):
    p256dh: str = Field(pattern=r"^[A-Za-z0-9_-]{87}$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")


class Subscription(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: PushKeys


class Preferences(BaseModel):
    chat: bool = True
    feed: Literal["instant", "daily", "off"] = "instant"


def _prepare(db: sqlite3.Connection) -> str:
    columns = {column[1] for column in db.execute("PRAGMA table_info(push_subscriptions)")}
    if columns and "chat" not in columns:
        db.execute("ALTER TABLE push_subscriptions ADD COLUMN chat INTEGER NOT NULL DEFAULT 1")
    if columns and "feed" not in columns:
        db.execute("ALTER TABLE push_subscriptions ADD COLUMN feed TEXT NOT NULL DEFAULT 'instant'")
    delivery_columns = {column[1] for column in db.execute("PRAGMA table_info(push_delivery)")}
    if delivery_columns and "message_id" not in delivery_columns:
        db.execute("ALTER TABLE push_delivery ADD COLUMN message_id INTEGER"
                   " REFERENCES messages(id) ON DELETE CASCADE")
    db.executescript(SCHEMA)
    db.execute(
        "INSERT OR IGNORE INTO push_preferences(session_hash, chat, feed)"
        " SELECT session_hash, chat, feed FROM push_subscriptions ORDER BY rowid"
    )
    key = db.execute("SELECT private_key FROM push_key WHERE id = 1").fetchone()
    if key:
        return key[0]
    scalar = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    db.execute("INSERT OR IGNORE INTO push_key VALUES (1, ?)", (_encoded(scalar.to_bytes(32)),))
    return db.execute("SELECT private_key FROM push_key WHERE id = 1").fetchone()[0]


def _register(db: sqlite3.Connection, endpoint: str, user: str, session: str, keys: str) -> bool:
    if not db.execute(
        "SELECT 1 FROM sessions WHERE token_hash = ? AND user_id = ?", (session, user)
    ).fetchone():
        return False
    db.execute(
        "DELETE FROM push_subscriptions WHERE endpoint = ?"
        " AND (user_id != ? OR session_hash != ? OR keys != ?)",
        (endpoint, user, session, keys),
    )
    db.execute(
        "INSERT OR IGNORE INTO push_subscriptions(endpoint, user_id, session_hash, keys, chat, feed)"
        " SELECT ?, ?, ?, ?, coalesce(p.chat, 1), coalesce(p.feed, 'instant')"
        " FROM sessions t LEFT JOIN push_preferences p ON p.session_hash = t.token_hash"
        " WHERE t.token_hash = ?",
        (endpoint, user, session, keys, session),
    )
    return True


def _preferences(db: sqlite3.Connection, user: str, session: str, wanted: Preferences) -> bool:
    rows = db.execute(
        "SELECT endpoint, chat, feed FROM push_subscriptions WHERE user_id = ? AND session_hash = ?",
        (user, session),
    ).fetchall()
    if not rows:
        return False
    for endpoint, chat, feed in rows:
        if chat and not wanted.chat:
            db.execute("DELETE FROM push_delivery WHERE endpoint = ? AND kind = 'chat'", (endpoint,))
        if feed != wanted.feed:
            db.execute("DELETE FROM push_delivery WHERE endpoint = ? AND kind != 'chat'", (endpoint,))
        db.execute("UPDATE push_subscriptions SET chat = ?, feed = ? WHERE endpoint = ?",
                   (wanted.chat, wanted.feed, endpoint))
    db.execute(
        "INSERT INTO push_preferences(session_hash, chat, feed) VALUES (?, ?, ?)"
        " ON CONFLICT(session_hash) DO UPDATE SET chat = excluded.chat, feed = excluded.feed",
        (session, wanted.chat, wanted.feed),
    )
    return True


def _unread_replies(db: sqlite3.Connection, user: str) -> dict[str, int]:
    return dict(db.execute(
        "SELECT r.conversation_id, count(*) FROM push_unread_replies r"
        " JOIN conversations c ON c.id = r.conversation_id"
        " WHERE c.user_id = ? GROUP BY r.conversation_id", (user,),
    ).fetchall())


def _unread_feed(db: sqlite3.Connection, user: str) -> int:
    return db.execute(
        "SELECT count(*) FROM moments m LEFT JOIN moment_users u ON u.user_id = m.user_id"
        " WHERE m.user_id = ? AND unixepoch(m.posted_at) BETWEEN unixepoch() - 2592000 AND unixepoch()"
        " AND (u.opened_at IS NULL OR m.posted_at > u.opened_at)"
        " AND NOT EXISTS (SELECT 1 FROM moments_off WHERE user_id = ?)", (user, user),
    ).fetchone()[0]


def _read_replies(db: sqlite3.Connection, user: str, conversation: str, through: int) -> None:
    db.execute(
        "DELETE FROM push_unread_replies WHERE conversation_id = ? AND message_id <= ?"
        " AND EXISTS (SELECT 1 FROM conversations WHERE id = ? AND user_id = ?)",
        (conversation, through, conversation, user),
    )


def _get_jobs(db: sqlite3.Connection) -> list:
    db.execute("DELETE FROM push_delivery WHERE created_at <= unixepoch() - ?", (TTL,))
    return db.execute(
        "SELECT d.id, d.endpoint, s.keys, d.kind, d.target, d.attempts FROM push_delivery d"
        " JOIN push_subscriptions s USING(endpoint) JOIN sessions t ON t.token_hash = s.session_hash"
        " WHERE d.send_after <= unixepoch() AND t.expires_at > unixepoch() ORDER BY d.id LIMIT 20"
    ).fetchall()


def _settle(db: sqlite3.Connection, job: tuple, status: int) -> None:
    id_, endpoint, keys, _, _, attempts = job
    if status in (404, 410):
        db.execute("DELETE FROM push_subscriptions WHERE endpoint = ? AND keys = ?"
                   " AND EXISTS (SELECT 1 FROM push_delivery WHERE id = ?)",
                   (endpoint, keys, id_))
    elif status == 0 or status == 429 or status >= 500:
        db.execute(
            "UPDATE push_delivery SET attempts = attempts + 1, send_after = unixepoch() + ?"
            " WHERE id = ?", (min(300, 5 * 2 ** min(6, attempts)), id_)
        )
    else:
        db.execute("DELETE FROM push_delivery WHERE id = ?", (id_,))


class Push:
    def __init__(self, db: Database, contact: str | None = None,
                 feed_enabled: Callable[[], bool] = lambda: True, *,
                 characters: Mapping[str, Character]) -> None:
        self.db = db
        self.feed_enabled = feed_enabled
        self.characters = characters
        email = (contact or "").removeprefix("mailto:")
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            email = "asd123fdssal@users.noreply.github.com"
        self.subject = "mailto:" + email
        self.private_key = db.prepare(_prepare)
        scalar = int.from_bytes(base64.urlsafe_b64decode(self.private_key + "="))
        public = ec.derive_private_key(scalar, ec.SECP256R1()).public_key()
        self.public_key = _encoded(
            public.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        )

    async def enabled(self, user: str) -> bool:
        return await self.db.read(lambda db: db.execute(
            "SELECT 1 FROM push_subscriptions s JOIN sessions t ON t.token_hash = s.session_hash"
            " WHERE s.user_id = ? AND t.expires_at > unixepoch() LIMIT 1", (user,)
        ).fetchone() is not None)

    async def unread_replies(self, user: str) -> dict[str, int]:
        return await self.db.read(_unread_replies, user)

    async def read_replies(self, user: str, conversation: str, through: int) -> None:
        await self.db.write(_read_replies, user, conversation, through)

    async def badge(self, user: str) -> int:
        feed = self.feed_enabled()
        return await self.db.read(lambda db: sum(_unread_replies(db, user).values())
                                  + (_unread_feed(db, user) if feed else 0))

    async def notifications(self, user: str) -> list[dict]:
        rows = await self.db.read(lambda db: db.execute(
            NOTIFICATIONS, {"user": user, "feed": self.feed_enabled()},
        ).fetchall())
        items = []
        for kind, id_, character_id, at, zh, ja, text in rows:
            if kind == "chat":
                character = self.characters.get(character_id)
                title = (character.name_ko or character.name) if character else "새 채팅 답변"
                body = without_cues(zh or "") or without_cues(ja or "") or text or "새 채팅 답변이 왔어요."
                href = "/conversation/" + quote(character_id, safe="")
            else:
                title, body, href = "새 피드 글", None, f"/moments#moment-{id_}"
            items.append({
                "id": f"{kind}-{id_}", "title": title, "body": body[:240] if body else None,
                "href": href, "at": at,
            })
        return items

    def routes(self, app: FastAPI) -> None:
        @app.get("/api/notifications")
        async def notifications(user_id: UserId, response: Response) -> list[dict]:
            response.headers["Cache-Control"] = "private, no-store"
            return await self.notifications(user_id)

        @app.get("/api/push/badge")
        async def badge(user_id: UserId) -> dict:
            return {"count": await self.badge(user_id)}

        @app.get("/api/push/key")
        async def push_key(request: Request, user_id: UserId) -> dict:
            session = sha256(request.cookies[SESSION_COOKIE].encode()).hexdigest()
            registered, chat, feed = await self.db.read(lambda db: db.execute(
                "SELECT EXISTS (SELECT 1 FROM push_subscriptions WHERE user_id = ? AND session_hash = ?),"
                " coalesce(p.chat, 1), coalesce(p.feed, 'instant')"
                " FROM (SELECT ? AS session_hash) s LEFT JOIN push_preferences p USING(session_hash)",
                (user_id, session, session),
            ).fetchone())
            return {"key": self.public_key, "registered": bool(registered),
                    "preferences": Preferences(chat=chat, feed=feed)}

        @app.put("/api/push/preferences", status_code=204)
        async def save_preferences(body: Preferences, request: Request, user_id: UserId) -> None:
            session = sha256(request.cookies[SESSION_COOKIE].encode()).hexdigest()
            if not await self.db.write(_preferences, user_id, session, body):
                raise HTTPException(409, "이 기기에서 먼저 알림을 켜 주세요.")

        @app.put("/api/push/subscription", status_code=204)
        async def subscribe(body: Subscription, request: Request, user_id: UserId) -> None:
            if not _valid_endpoint(body.endpoint):
                raise HTTPException(422, "아이폰의 홈 화면 앱에서 알림을 켜 주세요.")
            try:
                ec.EllipticCurvePublicKey.from_encoded_point(
                    ec.SECP256R1(), base64.urlsafe_b64decode(body.keys.p256dh + "=")
                )
            except (ValueError, Error):
                raise HTTPException(422, "알림 구독 정보가 올바르지 않아요.") from None
            session = sha256(request.cookies[SESSION_COOKIE].encode()).hexdigest()
            saved = await self.db.write(
                _register, body.endpoint, user_id, session, body.keys.model_dump_json()
            )
            if not saved:
                raise HTTPException(401, "다시 로그인해 주세요.")

        @app.delete("/api/push/subscription", status_code=204)
        async def unsubscribe(request: Request, user_id: UserId) -> None:
            session = sha256(request.cookies[SESSION_COOKIE].encode()).hexdigest()
            def remove(db: sqlite3.Connection) -> None:
                db.execute("DELETE FROM push_subscriptions WHERE user_id = ? AND session_hash = ?",
                           (user_id, session))
            await self.db.write(remove)

    async def run(self) -> None:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            while True:
                try:
                    for job in await self.db.write(_get_jobs):
                        status = await self._send(client, job)
                        await self.db.write(_settle, job, status)
                except Exception:
                    log.exception("Web Push delivery failed")
                await asyncio.sleep(3)

    async def _send(self, client: httpx.AsyncClient, job: tuple) -> int:
        # Use the library to encrypt the payload and sign VAPID. Keep redirect handling
        # in our client so a stored subscription can only send to an Apple endpoint.
        job_id, endpoint, keys, kind, target, _ = job
        if not _valid_endpoint(endpoint):
            return 400
        vapid = Vapid.from_raw(self.private_key.encode())
        headers = vapid.sign({
            "aud": "https://" + urlsplit(endpoint).netloc,
            "sub": self.subject,
        })
        delivery = await self.db.read(lambda db: db.execute(
            "SELECT s.user_id, m.zh, m.ja, m.text"
            " FROM push_delivery d JOIN push_subscriptions s USING(endpoint)"
            " JOIN sessions t ON t.token_hash = s.session_hash"
            " LEFT JOIN (messages m JOIN conversations c ON c.id = m.conversation_id)"
            " ON m.id = d.message_id AND c.user_id = s.user_id"
            " AND c.character_id = d.target AND m.role = 'character'"
            " WHERE d.id = ? AND d.endpoint = ? AND t.expires_at > unixepoch()",
            (job_id, endpoint),
        ).fetchone())
        if not delivery:
            return 204
        user, zh, ja, text = delivery
        sender = {}
        if kind == "chat":
            character_id = quote(target, safe="")
            href = "/conversation/" + character_id
            body = without_cues(zh or "") or without_cues(ja or "") or text or "새 채팅 답변이 왔어요."
            if len(body) > 240:
                body = body[:240].rstrip() + "…"
            if character := self.characters.get(target):
                sender["title"] = character.name_ko or character.name
        elif not self.feed_enabled():
            return 204
        elif kind == "digest":
            end = int(target)
            count = await self.db.read(lambda db: db.execute(
                "SELECT count(*) FROM moments WHERE user_id = ?"
                " AND unixepoch(posted_at) >= ? AND unixepoch(posted_at) < ?"
                " AND NOT EXISTS (SELECT 1 FROM moments_off WHERE user_id = ?)",
                (user, end - 86400, end, user),
            ).fetchone()[0])
            if not count:
                return 204
            body, href = f"지난 24시간 동안 피드에 새 글이 {count}개 올라왔어요.", "/moments"
        else:
            body, href = "피드에 새 글이 올라왔어요.", f"/moments#moment-{target}"
        data = WebPusher({"endpoint": endpoint, "keys": json.loads(keys)}).encode(
            json.dumps({"body": body, "url": href, "badge": await self.badge(user), **sender},
                       ensure_ascii=False),
            "aes128gcm",
        )
        try:
            response = await client.post(
                endpoint, content=data["body"],
                headers={**headers, "Content-Encoding": "aes128gcm", "TTL": str(TTL)},
            )
        except httpx.RequestError:
            return 0
        if response.status_code >= 400:
            log.warning("Web Push endpoint returned HTTP %d", response.status_code)
        return response.status_code
