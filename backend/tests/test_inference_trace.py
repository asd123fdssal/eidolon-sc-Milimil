import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx

from eidolon import inference_trace as trace
from eidolon.inference_scheduler import BackgroundScheduler


class TraceTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_pair_reports_common_tokens_without_recording_content(self):
        secret = "private synthetic user input"
        url = "http://127.0.0.1:19741/v1/chat/completions"
        posted = []

        def response(request):
            posted.append(request.url.path)
            if request.url.path == "/apply-template":
                return httpx.Response(200, json={"prompt": secret})
            return httpx.Response(200, json={"tokens": [1, 2, 3 if len(posted) == 2 else 4]})

        async def events():
            yield {"id": secret, "choices": [{"delta": {"content": secret}}]}
            yield {
                "choices": [], "usage": {"prompt_tokens": 3, "prompt_tokens_details": {"cached_tokens": 1}},
                "timings": {"prompt_ms": 12, "prompt_n": 2},
            }

        with patch.dict(os.environ, {"EIDOLON_INFERENCE_TRACE": "1", "EIDOLON_INFERENCE_TRACE_PREFIX": "1"}):
            with (
                patch.multiple(trace, _sampled=0, _first_sample=None, _pair_finished=False, _last={}),
                patch.object(trace, "_host_sample", return_value=(4096, 123)),
            ):
                async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
                    with self.assertLogs(trace.log, "INFO") as captured:
                        for conversation in (secret, "other conversation"):
                            with trace.turn(conversation, secret, scheduler_enabled=False):
                                trace.current().history_trimmed = False
                                body = {"model": "synthetic", "id_slot": 0, "messages": [
                                    {"role": "user", "content": secret},
                                ]}
                                async for _ in trace.observe(events(), body, client, url, {}):
                                    trace.first_body()
                            await asyncio.gather(*tuple(trace._probes))
                self.assertNotIn(secret, "\n".join(captured.output))
                records = [json.loads(line.split("inference_trace ", 1)[1]) for line in captured.output]
                observed = [row for row in records if row["event"] == "chat_end"]
                second = observed[-1]
                self.assertTrue(second["conversation_switch"])
                self.assertFalse(second["character_switch"])
                self.assertEqual(second["prefill_ms"], 12)
                self.assertEqual(second["cached_tokens"], 1)
                prefix = [row for row in records if row["event"] == "prefix"][-1]
                self.assertEqual(prefix["common_prefix"], 2)
                self.assertEqual(prefix["chat_id"], second["chat_id"])
                self.assertEqual(prefix["previous_chat_id"], observed[0]["chat_id"])
                self.assertEqual(posted, ["/apply-template", "/tokenize"] * 2)

    async def test_aged_title_runs_during_continuous_foreground_without_preemption(self):
        scheduler = BackgroundScheduler(title_max_wait=0.02)
        active, release, title = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def long_memory():
            async with scheduler.background(memory_user="example"):
                active.set()
                await release.wait()

        async def queued_title():
            async with scheduler.background():
                title.set()

        async with asyncio.timeout(2):
            memory = asyncio.create_task(long_memory())
            await active.wait()
            with scheduler.foreground():
                naming = asyncio.create_task(queued_title())
                await asyncio.sleep(0)
                self.assertFalse(memory.done())  # foreground admission does not wait or preempt
                release.set()
                await memory
                await title.wait()  # age alone wakes it, even with no idle transition
            await naming
        self.assertTrue(title.is_set())

    async def test_aged_title_precedes_ordinary_memory_but_not_a_turn_dependency(self):
        scheduler = BackgroundScheduler(title_max_wait=0)
        order = []
        release = asyncio.Event()

        async def job(name, user=None):
            async with scheduler.background(memory_user=user):
                order.append(name)
                if name == "active":
                    await release.wait()

        async with asyncio.timeout(2):
            active = asyncio.create_task(job("active", "other"))
            await asyncio.sleep(0)
            with scheduler.foreground(), scheduler.needs_memory("user"):
                title = asyncio.create_task(job("title"))
                ordinary = asyncio.create_task(job("ordinary", "other"))
                needed = asyncio.create_task(job("needed", "user"))
                await asyncio.sleep(0)
                release.set()
                await asyncio.gather(active, needed, title)
                self.assertEqual(order, ["active", "needed", "title"])
            await ordinary
        self.assertEqual(order, ["active", "needed", "title", "ordinary"])
