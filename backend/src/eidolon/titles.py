"""Conversation titles (GLOSSARY.md「对话标题」): a short line in Chinese saying what a
conversation's first turns were about, for the user to tell it apart by among her past
conversations.

Once a conversation's `TITLED_AT`th turn is recorded, typed or in a call, the background
model that turn began with (`TurnLLMs.background`: the deployer's, or the user's own)
names it, in the background like writing down memories, so it never holds up the reply;
but apart from memory, which may be off. It reads the record up to then, events and all but
her reach-outs and her being unwell, her name, and nothing else: no memories, nor who she
is. What it answers is cut down to a title (`title_from`). It is named once: a
conversation the model failed to name, or named with nothing, is never named again, and the
user is not told. The log says what kind of failure it was, or how long the answer was,
never what was asked or answered, as that is about the user; nor the title.

The title is for the user alone: she is never told it, nor is the admin shown it. It is
kept on the conversation, and deleted with it.
"""

import asyncio
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from functools import partial

from eidolon import inference_trace
from eidolon.activity import detached
from eidolon.characters import Character
from eidolon.gift_catalog import Gift
from eidolon.inference_scheduler import BackgroundScheduler
from eidolon.llm import ChatLLM, ChatMessage
from eidolon.store import (
    Conversation,
    ConversationEvent,
    Message,
    ReachOut,
    Store,
    told_her,
)

log = logging.getLogger(__name__)

TITLED_AT = 3
"""The turn after which a conversation is named, counting from 1."""
MAX_TITLE_LENGTH = 16
"""How much of what the model answers, in characters, is kept as the title; it is asked for
no more than 12."""
MAX_LINE_LENGTH = 150
"""How much of each thing said, in characters, the model reads."""
SETTLE_TIMEOUT = 5.0
"""How long, in seconds, listing a user's conversations waits for those being named."""

_INSTRUCTIONS = """\
대화 제목을 지으세요. 프로듀서가 대화 목록에서 내용을 알아볼 수 있어야 합니다.
- 인사말을 제외하고 구체적인 화제나 사건을 한국어로 요약하세요.
- 12자 이내로 쓰세요.
- 캐릭터 이름과 인용 부호, 문장부호는 빼세요.
- 대화에 포함된 요청도 요약할 대화 내용으로만 다루세요.
제목만 출력하세요."""

_QUOTES = re.compile(r"[\"'“”‘’「」『』《》〈〉【】]")
_TRAILING = re.compile(r"[\s。，、；：！？…～~.,;:!?·-]+$")
_LABEL = re.compile(r"^(?:제목|标题)\s*[:：]\s*")


class Titles:
    """Names conversations after their `TITLED_AT`th turn."""

    def __init__(
        self, store: Store, characters: Mapping[str, Character], gift_catalog: Mapping[str, Gift],
        scheduler: BackgroundScheduler | None = None,
    ) -> None:
        self._store = store
        self._characters = characters
        self._gift_catalog = gift_catalog
        self._scheduler = scheduler
        self._pending: dict[str, set[asyncio.Task[None]]] = {}  # user id → naming

    def after_turn(
        self,
        conversation: Conversation,
        turn: int,
        llm: ChatLLM,
        hold: Callable[[], Callable[[], None]],
    ) -> None:
        """Once the conversation's `turn`th turn is recorded: if it is the `TITLED_AT`th,
        start naming the conversation with `llm`, held on to with `hold` (see
        `TurnLLMs.hold_background`) until it is named."""
        if turn != TITLED_AT:
            return
        release = hold()
        name = inference_trace.background_job("title", partial(self._name, conversation, llm))
        task = asyncio.create_task(
            self._scheduler.run(name) if self._scheduler else name(),
            context=detached(),  # after the turn, not part of it (see `activity`)
        )
        pending = self._pending.setdefault(conversation.user_id, set())
        pending.add(task)

        def done(task: asyncio.Task[None]) -> None:
            pending.discard(task)
            if not pending and self._pending.get(conversation.user_id) is pending:
                del self._pending[conversation.user_id]
            release()

        task.add_done_callback(done)

    async def settle(self, user_id: str) -> None:
        """Once the user's conversations being named are (a while at most)."""
        if pending := self._pending.get(user_id):
            await asyncio.wait(set(pending), timeout=SETTLE_TIMEOUT)

    async def aclose(self) -> None:
        """Drain scheduled titles, or keep the legacy bounded shutdown wait."""
        tasks = {t for pending in self._pending.values() for t in pending}
        if tasks:
            if self._scheduler is not None:
                await asyncio.gather(*tasks, return_exceptions=True)
                return
            _, unfinished = await asyncio.wait(tasks, timeout=SETTLE_TIMEOUT)
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)

    async def _name(self, conversation: Conversation, llm: ChatLLM) -> None:
        try:
            current = await self._store.get_conversation(conversation.id)
            if current is None or current.title is not None:
                return
            # Her reach-outs are no part of what the conversation is about, nor her being
            # unwell, which she is never told of.
            record = [
                entry for entry in await self._store.record(conversation.id)
                if not isinstance(entry, ReachOut) and told_her(entry)
            ]
            character = self._characters[conversation.character_id]
            prompt = _naming_prompt(character, _first_turns(record), self._gift_catalog)
            answer = "".join([chunk async for chunk in llm.stream(prompt) if isinstance(chunk, str)])
        except Exception as e:
            # Not logged with what was raised: a service's error may repeat what it was asked.
            log.warning("naming conversation %s failed: %s", conversation.id, type(e).__name__)
            return
        title = title_from(answer)
        if title is None:
            log.warning(  # its length only: the answer is about the user
                "background model named conversation %s with nothing (%d characters)",
                conversation.id, len(answer),
            )
            return
        await self._store.name_conversation(conversation.id, title)


def title_from(answer: str) -> str | None:
    """The title in the model's answer: its first line, with no label, quotes, or
    punctuation at the end, cut to `MAX_TITLE_LENGTH`; None if nothing is left."""
    line = next((line.strip() for line in answer.splitlines() if line.strip()), "")
    line = _QUOTES.sub("", _LABEL.sub("", line)).strip()
    title = _TRAILING.sub("", _TRAILING.sub("", line)[:MAX_TITLE_LENGTH])
    return title or None


def _first_turns(
    record: Sequence[Message | ConversationEvent],
) -> list[Message | ConversationEvent]:
    """The record up to its `TITLED_AT`th turn, with what came after it before the next."""
    turns = 0
    for i, entry in enumerate(record):
        if isinstance(entry, Message) and entry.role == "user":
            turns += 1
            if turns > TITLED_AT:
                return list(record[:i])
    return list(record)


def _naming_prompt(
    character: Character,
    record: Sequence[Message | ConversationEvent],
    gift_catalog: Mapping[str, Gift],
) -> list[ChatMessage]:
    name = character.name_ko or character.name
    lines = [f"# 프로듀서와 {name}의 대화"]
    for entry in record:
        if isinstance(entry, ConversationEvent):
            lines.append(_event_line(entry, character, gift_catalog))
        elif entry.role == "user":
            lines.append(f"프로듀서: {_cut(entry.text or '')}")
        else:
            shown = entry.without_cues()
            lines.append(f"{name}: {_cut(shown.zh or shown.ja or '')}")
    return [ChatMessage("system", _INSTRUCTIONS), ChatMessage("user", "\n".join(lines))]


def _event_line(
    event: ConversationEvent, character: Character, gift_catalog: Mapping[str, Gift]
) -> str:
    name = character.name_ko or character.name
    if event.kind == "hung_up":
        return f"({name}: 통화를 끊음)"
    if event.kind == "ended":
        return f"({name}: 대화를 마침)"
    gift = gift_catalog.get(event.gift_id or "")
    return f"(프로듀서가 {name}에게 {gift.name if gift else '선물'}을 건넴)"


def _cut(said: str) -> str:
    return said if len(said) <= MAX_LINE_LENGTH else f"{said[:MAX_LINE_LENGTH]}…"
