"""Opt-in, content-free tracing for local inference diagnostics."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter, time
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

log = logging.getLogger(__name__)
_key = os.urandom(32)
_current: ContextVar["TurnTrace | None"] = ContextVar("inference_trace", default=None)
_job: ContextVar[tuple[str, str] | None] = ContextVar("inference_trace_background", default=None)
_last: dict[int, tuple[str, str, str, int | None]] = {}
_active: dict["TurnTrace", str] = {}
_background: Counter[str] = Counter()
# The exact tokenizer check is a one-shot pair per worker, separate from normal tracing.
_sampled = 0
_first_sample: tuple[list[int], str, str] | None = None
_pair_finished = False
_probes: set[asyncio.Task[None]] = set()
_host_checked = 0.0
_host: dict[str, int] = {}


def _on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def _hash(value: str) -> str:
    return hmac.new(_key, value.encode(), hashlib.sha256).hexdigest()[:24]


def _emit(event: str, request_id: str, **fields: Any) -> None:
    log.info("inference_trace %s", json.dumps({"event": event, "request_id": request_id, **fields}))


def _ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


def _host_sample() -> tuple[int | None, int | None]:
    """Read the optional Windows sampler, throttled per worker."""
    global _host_checked, _host
    path = os.environ.get("EIDOLON_INFERENCE_HOST_SAMPLE")
    if not path:
        return None, None
    now = time()
    if now - _host_checked >= 3:
        _host_checked = now
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            _host = {key: data[key] for key in ("unix_ms", "free_mib", "model_pid")
                     if isinstance(data, dict) and type(data.get(key)) is int}
        except (OSError, ValueError):
            _host = {}
    if not 0 <= int(now * 1000) - _host.get("unix_ms", 0) <= 15000:
        return None, None
    return _host.get("free_mib"), _host.get("model_pid")


@dataclass(eq=False)
class TurnTrace:
    conversation: str
    character: str
    scheduler_enabled: bool
    request_id: str = field(default_factory=lambda: uuid4().hex)
    started: float = field(default_factory=perf_counter)
    first_body_ms: float | None = None
    history_trimmed: bool | None = None
    overlap: bool = False


@contextmanager
def turn(conversation: str, character: str, *, scheduler_enabled: bool):
    if not _on("EIDOLON_INFERENCE_TRACE"):
        yield
        return
    trace = TurnTrace(_hash(conversation), _hash(character), scheduler_enabled)
    token = _current.set(trace)
    _emit("turn_start", trace.request_id, unix_ms=int(time() * 1000),
          scheduler_enabled=scheduler_enabled, host_available_ram_mib=_host_sample()[0])
    try:
        yield
    finally:
        _emit("turn_end", trace.request_id, unix_ms=int(time() * 1000), elapsed_ms=_ms(trace.started),
              first_body_ms=trace.first_body_ms, history_trimmed=trace.history_trimmed,
              background_overlap=trace.overlap, host_available_ram_mib=_host_sample()[0])
        _current.reset(token)


def current() -> TurnTrace | None:
    return _current.get()


def observing() -> bool:
    return _current.get() is not None or _job.get() is not None


def first_body() -> None:
    if (trace := current()) is not None and trace.first_body_ms is None:
        trace.first_body_ms = _ms(trace.started)


def background_job(
    kind: str, work: Callable[[], Awaitable[None]]
) -> Callable[[], Awaitable[None]]:
    trace = current()
    if trace is None:
        return work
    queued = perf_counter()

    async def tracked() -> None:
        token = _current.set(None)
        job = _job.set((trace.request_id, kind))
        started = perf_counter()
        _emit("background_start", trace.request_id, kind=kind, queue_ms=_ms(queued))
        try:
            await work()
        finally:
            _job.reset(job)
            _current.reset(token)
            _emit("background_end", trace.request_id, kind=kind, elapsed_ms=_ms(started))

    return tracked


def _number(data: dict, key: str) -> int | float | None:
    value = data.get(key)
    return value if type(value) in (int, float) else None


async def observe(
    events: AsyncIterator[dict[str, Any]], body: dict[str, Any], client: httpx.AsyncClient,
    url: str, headers: dict[str, str],
) -> AsyncIterator[dict[str, Any]]:
    global _sampled
    trace = current()
    slot = body.get("id_slot")
    local = urlsplit(url).hostname in (
        "127.0.0.1", "localhost", "host.docker.internal",
    )
    if (job := _job.get()) is not None and slot == 1 and local:
        _background[url] += 1
        for active, endpoint in _active.items():
            if endpoint == url:
                active.overlap = True
        started = perf_counter()
        _emit("background_model_start", job[0], kind=job[1], slot=slot)
        try:
            async for event in events:
                yield event
        finally:
            _background[url] -= 1
            if not _background[url]:
                del _background[url]
            _emit("background_model_end", job[0], kind=job[1], elapsed_ms=_ms(started), slot=slot)
        return
    if trace is None or type(slot) is not int or slot != 0 or not local:
        async for event in events:
            yield event
        return
    prior = _last.get(slot)
    if prior is not None and prior[2] != url:
        prior = None
    free, pid = _host_sample()
    _last[slot] = (trace.conversation, trace.character, url, pid)
    sample = None
    if _sampled < 2 and free is not None and free >= 2048 and _on("EIDOLON_INFERENCE_TRACE_PREFIX"):
        _sampled += 1
        sample = _sampled
    started = perf_counter()
    first = None
    timing: dict[str, Any] = {}
    usage: dict[str, Any] = {}
    response_hash = None
    chat_id = uuid4().hex
    trace.overlap |= bool(_background[url])
    _active[trace] = url
    _emit("chat_start", trace.request_id, chat_id=chat_id, unix_ms=int(time() * 1000),
          slot=slot, host_available_ram_mib=free)
    try:
        async for event in events:
            if response_hash is None and isinstance(event.get("id"), str):
                response_hash = _hash(event["id"])
            if isinstance(event.get("timings"), dict):
                timing = event["timings"]
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
            if first is None and any(
                (choice.get("delta") or {}).get("content")
                or (choice.get("delta") or {}).get("tool_calls")
                or (choice.get("delta") or {}).get("reasoning_content")
                for choice in event.get("choices") or ()
            ):
                first = _ms(started)
            yield event
    finally:
        _active.pop(trace, None)
        detail = usage.get("prompt_tokens_details")
        input_tokens = _number(usage, "prompt_tokens")
        _emit(
            "chat_end", trace.request_id, chat_id=chat_id, unix_ms=int(time() * 1000),
            elapsed_ms=_ms(started), slot=slot,
            ttft_ms=first, prefill_ms=_number(timing, "prompt_ms"), input_tokens=input_tokens,
            processed_tokens=_number(timing, "prompt_n"),
            cached_tokens=_number(detail, "cached_tokens") if isinstance(detail, dict) else None,
            conversation_switch=prior[0] != trace.conversation if prior else None,
            character_switch=prior[1] != trace.character if prior else None,
            response_hash=response_hash, background_overlap=trace.overlap,
            swa_restore_failed=None,
            model_process_changed=prior[3] != pid if prior and prior[3] is not None and pid is not None else None,
            host_available_ram_mib=_host_sample()[0],
        )
        if sample is not None and input_tokens is not None:
            task = asyncio.create_task(_probe(
                client, url, headers, body, trace.request_id, chat_id, sample, input_tokens,
            ))
            _probes.add(task)
            task.add_done_callback(_probes.discard)


async def _probe(
    client: httpx.AsyncClient, url: str, headers: dict, body: dict,
    request_id: str, chat_id: str, sample: int, expected: int | float,
) -> None:
    global _first_sample, _pair_finished
    root = url.removesuffix("/v1/chat/completions")
    if root == url:
        return
    try:
        free, _ = _host_sample()
        if free is None or free < 2048:
            _emit("prefix_unavailable", request_id, chat_id=chat_id, reason="host_ram_guard")
            return
        payload = {key: body[key] for key in ("model", "messages", "tools", "tool_choice",
                   "chat_template_kwargs") if key in body}
        async with asyncio.timeout(4):
            rendered = await client.post(root + "/apply-template", json=payload, headers=headers)
            rendered.raise_for_status()
            encoded = await client.post(root + "/tokenize", headers=headers, json={
                "model": body["model"], "content": rendered.json()["prompt"],
                "add_special": True, "parse_special": True,
            })
            encoded.raise_for_status()
            tokens = encoded.json()["tokens"]
        if len(tokens) != expected:
            _emit("prefix_unavailable", request_id, chat_id=chat_id, reason="token_count_mismatch")
            return
        common = None
        prior_id = None
        if sample == 1 and not _pair_finished:
            _first_sample = (tokens, chat_id, url)
            asyncio.get_running_loop().call_later(60, _expire_sample)
        elif sample == 2 and _first_sample is not None and _first_sample[2] == url:
            previous, prior_id, _ = _first_sample
            common = 0
            for old, new in zip(previous, tokens):
                if old != new:
                    break
                common += 1
        _emit("prefix", request_id, chat_id=chat_id, token_count=len(tokens),
              token_hash=_hash(json.dumps(tokens)), common_prefix=common, previous_chat_id=prior_id)
    except (TimeoutError, httpx.HTTPError, KeyError, TypeError, ValueError, RuntimeError):
        _emit("prefix_unavailable", request_id, chat_id=chat_id, reason="probe_failed")
    finally:
        if sample == 2:
            _expire_sample()


def _expire_sample() -> None:
    global _first_sample, _pair_finished
    _first_sample = None
    _pair_finished = True
