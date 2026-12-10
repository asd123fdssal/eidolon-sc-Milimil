import sqlite3
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from eidolon.promises import (
    Promises, _cancel, _deliver, _due, _list, _open, next_office_arrival, parse_request,
    promised_time,
)


class PromiseRequests(unittest.TestCase):
    def test_explicit_requests(self):
        self.assertEqual(parse_request("사무실에 도착하면 연락해줘").kind, "office")
        self.assertEqual(parse_request("오늘 밤 10시에 먼저 말 걸어줘").kind, "time")
        self.assertEqual(parse_request("아까 연락해 달라는 거 취소해줘").kind, "cancel")
        self.assertEqual(parse_request("약속 확인해줘").kind, "list")
        self.assertIsNone(parse_request("사무실에 도착하면 내가 연락할게"))
        self.assertIsNone(parse_request("친구가 사무실에 도착하면 연락해줘"))

    def test_time_uses_local_date_and_rejects_past_or_invalid(self):
        now = datetime(2026, 12, 9, 8, tzinfo=UTC)
        zone = ZoneInfo("Asia/Seoul")
        request = parse_request("오늘 밤 10시 30분에 연락해줘")
        self.assertEqual(promised_time(request, now, zone),
                         datetime(2026, 12, 9, 13, 30, tzinfo=UTC))
        self.assertIsNone(promised_time(parse_request("오늘 오전 9시에 연락해줘"), now, zone))
        self.assertIsNone(promised_time(parse_request("오늘 밤 13시에 연락해줘"), now, zone))

    def test_default_office_arrival_skips_the_weekend(self):
        zone = ZoneInfo("Asia/Seoul")
        friday_evening = datetime(2026, 12, 11, 10, tzinfo=UTC)
        self.assertEqual(next_office_arrival(friday_evening, zone),
                         datetime(2026, 12, 14, 0, tzinfo=UTC))

    def test_flexible_time_uses_a_future_time_in_the_requested_window(self):
        zone = ZoneInfo("Asia/Seoul")
        now = datetime(2026, 12, 9, 8, 12, tzinfo=UTC)
        for text, expected in [
            ("오늘 저녁에 연락해줘", datetime(2026, 12, 9, 10, tzinfo=UTC)),
            ("이따 연락해줘", datetime(2026, 12, 9, 8, 42, tzinfo=UTC)),
            ("내일 아침에 먼저 말 걸어줘", datetime(2026, 12, 10, 0, tzinfo=UTC)),
        ]:
            with self.subTest(text=text):
                self.assertEqual(promised_time(parse_request(text), now, zone), expected)
        evening = parse_request("오늘 저녁쯤 연락해줘")
        self.assertEqual(promised_time(evening, datetime(2026, 12, 9, 11, tzinfo=UTC), zone),
                         datetime(2026, 12, 9, 11, 15, tzinfo=UTC))
        self.assertIsNone(promised_time(evening, datetime(2026, 12, 9, 13, tzinfo=UTC), zone))


class ArrivalPromises(unittest.IsolatedAsyncioTestCase):
    async def test_natural_arrival_request_reaches_promise_storage(self):
        db = Mock(write=AsyncMock())
        store = Mock(get_profile=AsyncMock(return_value=SimpleNamespace(timezone=None)))
        judge = Mock(client=Mock(ask=AsyncMock(return_value={
            "arrival": {"noul": 1.0}, "other": {"noul": 0.0},
        })))
        now = datetime(2026, 12, 9, 10, 49, 51, tzinfo=UTC)
        promises = Promises(db, store, Mock(), lambda: now, lease_judge=lambda: judge)
        conversation = SimpleNamespace(id="chat", user_id="owner")
        text = "저는 버스를 갈아타야 해서 도착하면 연락해 주세요! 같이 산책해서 좋았어요."
        await promises.answer(conversation, text, "Asia/Seoul")
        self.assertEqual(db.write.await_args.args[1:4], ("chat", text, "time"))
        self.assertEqual(db.write.await_args.args[4], datetime(2026, 12, 9, 11, 19, tzinfo=UTC))
        judge.release.assert_called_once()

        db.write.reset_mock()
        judge.client.ask.return_value = {"arrival": {"noul": 0.0}, "other": {"noul": 1.0}}
        self.assertIsNone(await promises.answer(
            conversation, "제가 도착하면 연락할게요.", "Asia/Seoul",
        ))
        judge.client.ask.return_value = {"arrival": {"noul": 1.0}, "other": {"noul": 1.0}}
        self.assertIsNone(await promises.answer(
            conversation, "친구가 도착하면 연락해 주세요.", "Asia/Seoul",
        ))
        judge.client.ask.reset_mock()
        self.assertIsNone(await promises.answer(
            conversation, "제가 집에 도착하면 연락해 주세요.", "Asia/Seoul",
        ))
        judge.client.ask.assert_not_awaited()
        db.write.assert_not_awaited()


class PromiseStorage(unittest.TestCase):
    def test_pending_is_unique_and_only_owner_can_cancel(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE conversations(id TEXT PRIMARY KEY, user_id TEXT, character_id TEXT)")
            db.execute("INSERT INTO conversations VALUES ('chat', 'owner', 'character')")
            _open(db)
            due_at = "2026-12-09T13:00:00+00:00"
            for _ in range(2):
                db.execute(
                    "INSERT INTO promises(conversation_id, kind, due_at) VALUES ('chat', 'time', ?)"
                    " ON CONFLICT DO NOTHING", (due_at,),
                )
            [entry] = _list(db, "owner")
            self.assertEqual(_list(db, "other"), [])
            self.assertFalse(_cancel(db, "other", entry["id"]))
            self.assertEqual(_due(db, "2026-12-09T12:59:00+00:00"), [])
            self.assertEqual(_due(db, due_at), [(entry["id"], "chat")])
            self.assertTrue(_cancel(db, "owner", entry["id"]))
            self.assertFalse(_cancel(db, "owner", entry["id"]))
            self.assertEqual(_due(db, due_at), [])

    def test_delivery_can_retry_and_only_inserts_once(self):
        store = SimpleNamespace(read_ended=lambda db, conversation_id: None)
        reply_format = SimpleNamespace(Segment=SimpleNamespace)
        with sqlite3.connect(":memory:") as db, patch.dict(
            "sys.modules", {"eidolon.store": store, "eidolon.reply_format": reply_format},
        ):
            db.executescript("""
                CREATE TABLE users(id TEXT PRIMARY KEY, banned_at TEXT);
                CREATE TABLE conversations(id TEXT PRIMARY KEY, user_id TEXT, character_id TEXT);
                CREATE TABLE sent(conversation_id TEXT, body TEXT);
                INSERT INTO users VALUES ('owner', NULL);
                INSERT INTO conversations VALUES ('chat', 'owner', 'character');
            """)
            _open(db)
            now = "2026-12-09T13:00:00+00:00"
            db.execute("INSERT INTO promises(conversation_id, kind, due_at) VALUES ('chat', 'office', ?)", (now,))
            db.commit()
            [entry] = _list(db, "owner")

            def insert(db, conversation, said, at):
                db.execute("INSERT INTO sent VALUES (?, ?)", (conversation, said[0].zh))

            def failed_insert(*args):
                insert(*args)
                raise RuntimeError("failed to save")

            store.insert_reach_out = failed_insert
            with self.assertRaises(RuntimeError), db:
                _deliver(db, entry["id"], now)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sent").fetchone()[0], 0)
            self.assertEqual(_list(db, "owner")[0]["status"], "pending")

            store.insert_reach_out = insert
            with db:
                _deliver(db, entry["id"], now)
                _deliver(db, entry["id"], now)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sent WHERE conversation_id = 'chat'").fetchone()[0], 1)
            self.assertEqual(_list(db, "owner")[0]["status"], "fulfilled")
