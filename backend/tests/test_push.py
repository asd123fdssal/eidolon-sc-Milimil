"""Exercise both notification sources through encryption and delivery."""

import asyncio
import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock

import http_ece
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from eidolon.data_access import Database
from eidolon.push import Preferences, Push, _encoded, _get_jobs, _preferences, _register, _settle, _valid_endpoint


class WebPushTest(IsolatedAsyncioTestCase):
    async def test_sends_chat_and_feed_to_owner_and_revokes_on_logout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "push.sqlite")
            try:
                await self.exercise_delivery(db)
            finally:
                await db.close()

    async def exercise_delivery(self, db: Database) -> None:
        await db.write(lambda c: c.executescript("""
            CREATE TABLE users(id TEXT PRIMARY KEY);
            CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT, expires_at INTEGER);
            CREATE TABLE conversations(id TEXT PRIMARY KEY, user_id TEXT, character_id TEXT);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, conversation_id TEXT, role TEXT,
                                  created_at TEXT, ja TEXT, zh TEXT, text TEXT);
            CREATE TABLE moments(id INTEGER PRIMARY KEY, user_id TEXT, posted_at TEXT);
            CREATE TABLE moment_users(user_id TEXT PRIMARY KEY, opened_at TEXT);
            CREATE TABLE moments_off(user_id TEXT PRIMARY KEY);
            CREATE TABLE push_subscriptions (
                endpoint TEXT PRIMARY KEY, user_id TEXT, session_hash TEXT REFERENCES sessions(token_hash)
                    ON DELETE CASCADE, keys TEXT NOT NULL
            );
            INSERT INTO users VALUES ('alice'), ('bob');
            INSERT INTO sessions VALUES ('s1', 'alice', unixepoch()+3600),
                                        ('s2', 'bob', unixepoch()+3600);
            INSERT INTO conversations VALUES ('c', 'alice', 'mano');
        """))
        mano = Mock(name_ko="사쿠라기 마노", avatar=Path("mano.png"))
        push = await asyncio.to_thread(Push, db, characters={"mano": mano})
        receiver = ec.generate_private_key(ec.SECP256R1())
        auth = bytes(range(16))
        public = receiver.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        keys = json.dumps({"p256dh": _encoded(public), "auth": _encoded(auth)})
        endpoint = "https://web.push.apple.com/alice"
        self.assertTrue(_valid_endpoint(endpoint))
        self.assertFalse(_valid_endpoint("https://web.push.apple.com@localhost/x"))
        self.assertTrue(await db.write(_register, endpoint, "alice", "s1", keys))
        self.assertTrue(await db.write(
            _register, "https://web.push.apple.com/bob", "bob", "s2", keys,
        ))
        await db.write(lambda c: c.executescript("""
            INSERT INTO messages VALUES (1, 'c', 'user', datetime('now'), NULL, NULL, '안녕');
            INSERT INTO messages VALUES (2, 'c', 'character', datetime('now'),
                                        'こんにちは', '[shyly] 안녕하세요!', NULL);
            INSERT INTO messages VALUES (3, 'c', 'character', datetime('now'),
                                        'またね', NULL, NULL);
            INSERT INTO moments VALUES (14, 'alice', datetime('now'));
        """))

        received = []

        def send(request: httpx.Request) -> httpx.Response:
            self.assertEqual(str(request.url), endpoint)
            self.assertTrue(request.headers["Authorization"].startswith("vapid "))
            payload = http_ece.decrypt(
                request.content, private_key=receiver, auth_secret=auth, version="aes128gcm",
            )
            message = json.loads(payload)
            received.append(message)
            return httpx.Response(201)

        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
            for job in await db.write(_get_jobs):
                self.assertEqual(await push._send(client, job), 201)
                await db.write(_settle, job, 201)
        self.assertEqual(received, [
            {"url": "/conversation/mano", "badge": 3, "title": "사쿠라기 마노",
             "body": "안녕하세요!"},
            {"url": "/conversation/mano", "badge": 3, "title": "사쿠라기 마노",
             "body": "またね"},
            {"url": "/moments#moment-14", "badge": 3, "body": "피드에 새 글이 올라왔어요."},
        ])
        await push.read_replies("bob", "c", 3)
        self.assertEqual(await push.badge("alice"), 3)
        await push.read_replies("alice", "c", 3)
        self.assertEqual(await push.badge("alice"), 1)
        await db.write(lambda c: c.execute("INSERT INTO moment_users VALUES ('alice', datetime('now'))"))
        self.assertEqual(await push.badge("alice"), 0)

        self.assertTrue(await db.write(_preferences, "alice", "s1", Preferences(chat=False, feed="daily")))
        await db.write(lambda c: c.executescript("""
            INSERT INTO messages VALUES (4, 'c', 'character', datetime('now'), NULL, NULL, NULL);
            INSERT INTO moments VALUES (15, 'alice', datetime('now'));
            INSERT INTO moments VALUES (16, 'alice', datetime('now'));
        """))
        self.assertEqual(await db.write(_get_jobs), [])
        jobs = await db.read(lambda c: c.execute(
            "SELECT kind, send_after FROM push_delivery"
        ).fetchall())
        self.assertEqual(len(jobs), 1)
        kind, send_after = jobs[0]
        self.assertEqual(kind, "digest")
        self.assertEqual(send_after % 86400, 39600)
        await db.write(lambda c: c.execute("UPDATE push_delivery SET send_after = unixepoch()"))
        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
            job, = await db.write(_get_jobs)
            self.assertEqual(await push._send(client, job), 201)
            await db.write(_settle, job, 201)
        self.assertEqual(received[-1]["url"], "/moments")
        await db.write(_preferences, "alice", "s1", Preferences(chat=False, feed="off"))
        await db.write(lambda c: c.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,)))
        self.assertFalse(await push.enabled("alice"))
        endpoint = "https://web.push.apple.com/alice-renewed"
        self.assertTrue(await db.write(_register, endpoint, "alice", "s1", keys))
        self.assertEqual(await db.read(lambda c: c.execute(
            "SELECT chat, feed FROM push_subscriptions WHERE endpoint = ?", (endpoint,),
        ).fetchone()), (0, "off"))
        await db.write(lambda c: c.execute("INSERT INTO moments VALUES (17, 'alice', datetime('now'))"))
        self.assertEqual(await db.read(lambda c: c.execute("SELECT count(*) FROM push_delivery").fetchone()[0]), 0)

        await db.write(lambda c: c.execute("DELETE FROM sessions WHERE token_hash = 's1'"))
        self.assertFalse(await push.enabled("alice"))
        self.assertTrue(await push.enabled("bob"))
        self.assertEqual(await db.write(_get_jobs), [])
        await db.write(lambda c: c.executescript("""
            INSERT INTO moments VALUES (18, 'alice', datetime('now', '+1 day'));
            INSERT INTO moments VALUES (19, 'bob', datetime('now', '-1 day'));
        """))
        alice = await push.notifications("alice")
        self.assertCountEqual([item["id"] for item in alice],
                              ["chat-2", "chat-3", "chat-4", "moment-14",
                               "moment-15", "moment-16", "moment-17"])
        self.assertEqual([item["at"] for item in alice],
                         sorted((item["at"] for item in alice), reverse=True))
        self.assertEqual([item["href"] for item in await push.notifications("bob")],
                         ["/moments#moment-19"])
        push.feed_enabled = lambda: False
        self.assertEqual([item["href"] for item in await push.notifications("alice")],
                         ["/conversation/mano"] * 3)
