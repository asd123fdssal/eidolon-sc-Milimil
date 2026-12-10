import asyncio
import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import httpx

from eidolon.app import create_app
from eidolon.assembly import build
from eidolon.config import LLMSettings, Settings
from eidolon.data_access import Database
from eidolon.inference_scheduler import BackgroundScheduler
from eidolon.llm import ChatModels
from eidolon.memory import Memories
from eidolon.sessions import SESSION_COOKIE
from eidolon.store import Message, Store
from eidolon.titles import TITLED_AT, Titles


class SchedulerTest(unittest.IsolatedAsyncioTestCase):
    async def test_handed_in_work_survives_request_cancellation(self):
        scheduler = BackgroundScheduler()
        release = asyncio.Event()
        saved = []

        async def handoff():
            await release.wait()
            saved.append("committed")

        async def request():
            await asyncio.shield(scheduler.start_handoff(handoff()))

        async with asyncio.timeout(2):
            handler = asyncio.create_task(request())
            await asyncio.sleep(0)
            handler.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await handler
            shutdown = asyncio.create_task(scheduler.drain_handoffs())
            await asyncio.sleep(0)
            self.assertFalse(shutdown.done())
            release.set()
            await shutdown
        self.assertEqual(saved, ["committed"])

    async def test_foreground_and_required_memory_go_before_queued_titles(self):
        scheduler = BackgroundScheduler()
        order = []
        release = asyncio.Event()

        async def job(name, *, memory_user=None):
            async with scheduler.background(memory_user=memory_user):
                order.append(name)
                if name == "running":
                    await release.wait()

        async with asyncio.timeout(2):
            running = asyncio.create_task(job("running"))
            await asyncio.sleep(0)
            self.assertEqual(order, ["running"])
            with scheduler.foreground():
                title = asyncio.create_task(job("title"))
                other = asyncio.create_task(job("other", memory_user="other"))
                first = asyncio.create_task(job("old", memory_user="user"))
                second = asyncio.create_task(job("new", memory_user="user"))
                await asyncio.sleep(0)
                release.set()
                with scheduler.needs_memory("user"):
                    await asyncio.gather(first, second)
                self.assertEqual(order, ["running", "old", "new"])
            await asyncio.gather(running, title, other)
        self.assertEqual(order, ["running", "old", "new", "other", "title"])

    async def test_cancellation_and_failure_do_not_block_next_job(self):
        scheduler = BackgroundScheduler()
        started = asyncio.Event()

        async def waiting(user):
            async with scheduler.background(memory_user=user):
                started.set()

        async with asyncio.timeout(2):
            with scheduler.foreground():
                abandoned = asyncio.create_task(waiting("a"))
                await asyncio.sleep(0)
                abandoned.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await abandoned
                self.assertFalse(started.is_set())
            with self.assertRaisesRegex(RuntimeError, "provider failed"):
                async with scheduler.background(memory_user="b"):
                    raise RuntimeError("provider failed")
            await waiting("c")
        self.assertTrue(started.is_set())

    async def test_memory_order_and_shutdown_drain_through_storage(self):
        scheduler = BackgroundScheduler()
        order = []
        clock = lambda: datetime.now(UTC)
        chars = {"test": SimpleNamespace(id="test", name="테스트", name_ko="테스트")}
        assert_in = self.assertIn

        class Model:
            async def stream(self, messages):
                prompt = messages[-1].content
                if "두 번째로 바꿨어" in prompt:
                    order.append("second")
                    assert_in("프로듀서는 보리차를 마신다", prompt)
                    yield json.dumps({"memories": [{"text": "프로듀서는 녹차를 마신다", "supersedes": [1]}]})
                elif "보리차를 마셔" in prompt:
                    order.append("first")
                    yield json.dumps({"memories": [{"text": "프로듀서는 보리차를 마신다", "supersedes": []}]})
                else:
                    order.append("title")
                    yield "차 이야기"

        with TemporaryDirectory() as path:
            db = Database(Path(path) / "test.sqlite3")
            store = Store(db)
            memories = Memories(db, chars, clock, local=True, scheduler=scheduler)
            titles = Titles(store, chars, {}, scheduler=scheduler)
            llm = Model()
            releases = []
            hold = lambda: lambda: releases.append(1)
            try:
                user = await store.create_user("test user")
                conversation = await store.create_conversation(user.id, "test")
                reply = Message(1, "character", None, "はい", "네", clock().isoformat())
                turn = await memories.begin(conversation, "UTC", llm, hold)
                async with asyncio.timeout(2):
                    with scheduler.foreground():
                        titles.after_turn(conversation, TITLED_AT, llm, hold)
                        turn.write_down([], "보리차를 마셔", reply)
                        turn.write_down([], "두 번째로 바꿨어", reply)
                        await memories.begin(conversation, "UTC", llm)
                        self.assertEqual(order, ["first", "second"])
                    await asyncio.gather(memories.aclose(), titles.aclose())
                self.assertEqual(order, ["first", "second", "title"])
                facts = await memories.visible(user.id, "test")
                self.assertEqual([fact.text for fact in facts], ["프로듀서는 녹차를 마신다"])
                named = await store.get_conversation(conversation.id)
                self.assertIsNotNone(named)
                self.assertEqual(named.title, "차 이야기")
                self.assertEqual(len(releases), 3)
            finally:
                await db.close()

    async def test_text_turns_with_and_without_scheduler_keep_subtitle_repair(self):
        characters = Path(__file__).resolve().parents[2] / "characters/characters.toml"
        llm = LLMSettings("http://test.invalid/v1", "fake", "fake")

        class Chat:
            async def stream(self, *_args, **_kwargs):
                yield "<ja>おはようございます。</ja><ko>早上好。</ko>"

            async def aclose(self):
                pass

        class Memory:
            def __init__(self):
                self.repairs = 0

            async def stream(self, messages, *_args, **_kwargs):
                if messages[0].content.startswith("일본어 대사 한 줄"):
                    self.repairs += 1
                    yield "좋은 아침이에요."
                else:
                    yield '{"memories": []}'

            async def aclose(self):
                pass

        for enabled in (False, True):
            with self.subTest(scheduler=enabled), TemporaryDirectory() as path:
                chat = Chat()
                memory = Memory()
                clients = SimpleNamespace(
                    chat_models=lambda _settings: ChatModels(chat, chat),
                    memory_llm=lambda _settings: memory,
                )
                settings = Settings(
                    Path(path) / "app.sqlite3", characters, llm,
                    local_memory=True, background_scheduler=enabled, cycles=False,
                )
                backend = build(
                    settings, clients=clients,
                    weather_transport=httpx.MockTransport(lambda _request: httpx.Response(503)),
                )
                try:
                    user = await backend.store.create_user("test user")
                    await backend.store.consent(user.id, backend.clock())
                    session = await backend.store.create_session(user.id, backend.clock())
                    transport = httpx.ASGITransport(app=create_app(backend))
                    async with httpx.AsyncClient(
                        transport=transport, base_url="http://test",
                        headers={"Origin": "http://localhost:3000"},
                        cookies={SESSION_COOKIE: session},
                    ) as client:
                        conversation = await client.post("/api/conversations", json={"character_id": "kiriko"})
                        self.assertEqual(conversation.status_code, 201)
                        cid = conversation.json()["id"]
                        async with asyncio.timeout(3):
                            for text in ("좋은 아침", "오늘 하루도 잘 부탁해"):
                                response = await client.post(f"/api/conversations/{cid}/turns", json={"text": text})
                                self.assertEqual(response.status_code, 200)
                                data = [json.loads(line[6:]) for line in response.text.splitlines()
                                        if line.startswith("data: ")]
                                self.assertEqual(data[-1]["type"], "done")
                                self.assertEqual(data[-1]["message"]["zh"], "좋은 아침이에요.")
                    self.assertEqual(memory.repairs, 2)
                finally:
                    await backend.aclose()
