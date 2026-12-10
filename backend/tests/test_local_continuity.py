from dataclasses import replace

import pytest

from eidolon.config import Settings
from eidolon.reply_format import ReplyParser, SegmentDelta
from tests.conftest import ClientFactory
from tests.fakes import FakeBackgroundLLM, FakeLLM
from tests.test_shared_memory import REPLY, memorized, turn
from tests.test_text_turn import start_conversation


@pytest.mark.parametrize("character", ["mano", "kogane"])
async def test_short_answer_continues_the_last_question(make_client: ClientFactory, character: str):
    llm = FakeLLM(["<ja>おにぎりを食べた？</ja><zh>주먹밥 먹었어?</zh>"], REPLY)
    client = make_client(llm)
    conversation = await start_conversation(client, character)
    await turn(client, conversation, "점심시간이네")
    await turn(client, conversation, "응")
    context = llm.prompts[-1][-2].content
    assert "직전 질문" in context
    assert "プロデューサー → 프로듀서" in context
    assert "プロデューサーさん → 프로듀서님" in context
    assert llm.prompts[-1][-1].content == "응"


def test_spacing_in_streamed_korean():
    parser = ReplyParser()
    events = []
    for chunk in ["<ja>うん</ja><zh>응!", "그래.좋아. 3.14", "야.</zh>"]:
        events.extend(parser.feed(chunk))
    assert parser.complete[0].zh == "응! 그래. 좋아. 3.14야."
    assert "".join(e.text for e in events if isinstance(e, SegmentDelta) and e.lang == "zh") == (
        parser.complete[0].zh
    )


async def test_local_recall_corrections_and_clear(make_client: ClientFactory, settings: Settings):
    old, new = "프로듀서의 고양이는 나비다", "프로듀서의 고양이는 두부다"
    background = FakeBackgroundLLM(
        memorized(old), '{"memories":[{"text":"' + new + '","supersedes":[1]}]}'
    )
    reply = ["<ja>はいっ</ja><ko>네.</ko>"]
    llm = FakeLLM(reply, reply, reply, reply)
    client = make_client(llm, settings=replace(settings, local_memory=True), background_llm=background)
    first = await start_conversation(client, "mano")
    await turn(client, first, "우리 고양이는 나비야")
    await turn(client, first, "우리 고양이 이름은 두부로 바꿨어")
    new_entry = next(m for m in (await client.get("/api/memories")).json() if m["text"] == new)
    response = await client.patch(f"/api/memories/{new_entry['id']}", json={"visible_to": None})
    assert response.status_code == 204
    await turn(client, await start_conversation(client, "kogane"), "내 고양이 이름 기억해?")
    evidence = llm.prompts[-1][-1].content
    assert new in evidence and old not in evidence
    assert (await client.delete("/api/memories")).status_code == 204
    await turn(client, await start_conversation(client, "mano"), "내 고양이 이름 기억해?")
    assert new not in llm.prompts[-1][-1].content


async def test_local_memory_is_private_and_relevant(make_client: ClientFactory, settings: Settings):
    settings = replace(settings, local_memory=True)
    cat = "사용자의 고양이 이름은 나비다."
    reply = ["<ja>はいっ</ja><ko>네.</ko>"]
    llm = FakeLLM(reply, reply, reply)
    owner = make_client(llm, settings=settings, background_llm=FakeBackgroundLLM(memorized(cat)))
    other = make_client(FakeLLM(reply), settings=settings, user="friend")
    await turn(owner, await start_conversation(owner), "우리 고양이는 나비야")
    await turn(owner, await start_conversation(owner), "오늘 날씨 어때?")
    assert cat not in llm.prompts[-1][-1].content
    await turn(owner, await start_conversation(owner), "고양이 이름 기억해?")
    assert cat in llm.prompts[-1][-1].content
    assert (await other.get("/api/memories")).json() == []
