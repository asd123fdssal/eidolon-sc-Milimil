"""Text conversation turns, driven through the backend's external API."""

import asyncio
import json

import httpx

from eidolon.llm import ChatMessage
from eidolon.reply_format import FORMAT_INSTRUCTIONS
from tests.conftest import MANO_SHEET, ClientFactory
from tests.fakes import FakeLLM, system_of


async def start_conversation(client: httpx.AsyncClient, character: str = "mano") -> str:
    res = await client.post("/api/conversations", json={"character_id": character})
    assert res.status_code == 201
    return res.json()["id"]


async def send_turn(
    client: httpx.AsyncClient,
    conversation_id: str,
    text: str,
    own_llm: dict | None = None,
    *,
    own_keys: dict | None = None,
    read_aloud_model: str | None = None,
) -> list[dict]:
    """Send a text turn, bringing the user's `own_keys` if given, or else their `own_llm`
    alone (as `own_keys`, which turns and calls bring alike), and the model of their own key
    for speech synthesis if given (`read_aloud_model`), and collect the server-sent events it
    streams back."""
    events: list[dict] = []
    own_keys = own_keys or ({"llm": own_llm} if own_llm else None)
    body = {"text": text} | ({"own_keys": own_keys} if own_keys else {}) | (
        {"read_aloud_model": read_aloud_model} if read_aloud_model else {}
    )
    async with client.stream(
        "POST", f"/api/conversations/{conversation_id}/turns", json=body
    ) as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        async for line in res.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line.removeprefix("data: ")))
    return events


async def leave_turn(
    client: httpx.AsyncClient, conversation_id: str, text: str, *, after: str
) -> list[dict]:
    """Send a text turn and leave, closing the page, as soon as an event of type `after`
    arrives; the events that came by then.

    Closing `client.stream(...)` early never reaches the app: httpx's ASGITransport runs
    the app to the end first. So this drives the app as uvicorn does, on ASGI spec 2.3,
    where the streaming response listens for `http.disconnect` and cancels the stream."""
    request = client.build_request(
        "POST", f"/api/conversations/{conversation_id}/turns", json={"text": text}
    )
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": request.method,
        "scheme": "http",
        "path": request.url.path,
        "raw_path": request.url.raw_path,
        "query_string": b"",
        "headers": [(name.lower(), value) for name, value in request.headers.raw],
        "server": ("test", 80),
        "client": ("127.0.0.1", 50000),
        "root_path": "",
    }
    events: list[dict] = []
    left = asyncio.Event()
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": request.content, "more_body": False}
        await left.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            assert message["status"] == 200
        for line in message.get("body", b"").decode().splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line.removeprefix("data: ")))
                if events[-1]["type"] == after:
                    left.set()

    app = client._transport.app  # pyright: ignore[reportAttributeAccessIssue]
    await asyncio.wait_for(app(scope, receive, send), timeout=5)
    return events


async def test_reply_streams_japanese_and_korean_subtitle(make_client: ClientFactory):
    llm = FakeLLM(["<ja>こんにちは、プロデューサーさん！</ja><ko>안녕하세요, 프로듀서님!</ko>"])
    client = make_client(llm)
    conversation_id = await start_conversation(client)

    events = await send_turn(client, conversation_id, "你好呀")

    assert events[0] == {"type": "user", "text": "你好呀"}
    done = events[-1]
    assert done["type"] == "done"
    assert done["message"]["ja"] == "こんにちは、プロデューサーさん！"
    assert done["message"]["zh"] == "안녕하세요, 프로듀서님!"


def deltas(events: list[dict], lang: str) -> list[tuple[int, str]]:
    return [(e["segment"], e["text"]) for e in events if e["type"] == "delta" and e["lang"] == lang]


async def test_reply_is_streamed_segment_by_segment_even_when_tags_are_split(
    make_client: ClientFactory,
):
    llm = FakeLLM(
        ["<j", "a>ほわっ、", "プロデューサーさん", "！</", "ja><ko>와, 프로듀서님!", "</ko>\n",
         "<ja>今日は</ja><", "ko>오늘은</ko>"]
    )
    client = make_client(llm)
    conversation_id = await start_conversation(client)

    events = await send_turn(client, conversation_id, "こんにちは")

    assert deltas(events, "ja") == [(0, "ほわっ、"), (0, "プロデューサーさん"), (0, "！"), (1, "今日は")]
    assert deltas(events, "zh") == [(0, "와, 프로듀서님!"), (1, "오늘은")]
    assert events[-1]["message"]["ja"] == "ほわっ、プロデューサーさん！今日は"
    assert events[-1]["message"]["zh"] == "와, 프로듀서님!오늘은"


async def test_reply_that_ignores_the_format_is_kept_as_japanese(make_client: ClientFactory):
    client = make_client(FakeLLM(["えっと、", "ありがとうございますっ"]))
    conversation_id = await start_conversation(client)

    events = await send_turn(client, conversation_id, "谢谢")

    assert events[-1]["message"]["ja"] == "えっと、ありがとうございますっ"
    assert events[-1]["message"]["zh"] == "한국어 자막을 표시할 수 없어요."


async def test_both_sides_of_a_turn_are_kept_in_the_conversation_record(
    make_client: ClientFactory,
):
    client = make_client(
        FakeLLM(["<ja>おはようございます！</ja><ko>좋은 아침이에요!</ko><ja>ほわっ</ja><ko>와</ko>"])
    )
    conversation_id = await start_conversation(client)
    await send_turn(client, conversation_id, "早上好")

    reopened = make_client(FakeLLM())
    listed = (await reopened.get("/api/conversations", params={"character_id": "mano"})).json()
    messages = (await reopened.get(f"/api/conversations/{conversation_id}/messages")).json()

    assert [c["id"] for c in listed] == [conversation_id]
    assert [(m["role"], m["text"], m["ja"], m["zh"]) for m in messages] == [
        ("user", "早上好", None, None),
        ("character", None, "おはようございます！ほわっ", "좋은 아침이에요!와"),
    ]
    assert messages[1]["segments"] == [
        {"ja": "おはようございます！", "zh": "좋은 아침이에요!"},
        {"ja": "ほわっ", "zh": "와"},
    ]


async def test_prompt_carries_the_character_sheet_and_the_conversation_so_far(
    make_client: ClientFactory,
):
    llm = FakeLLM(
        ["<ja>ピーちゃんです！</ja><ko>삐짱이에요!</ko>"],
        ["<ja>はいっ</ja><ko>네!</ko>"],
    )
    client = make_client(llm)
    conversation_id = await start_conversation(client)

    await send_turn(client, conversation_id, "这只鸽子叫什么？")
    await send_turn(client, conversation_id, "好可爱")

    # Without a world setting, the part every user's turns with her share is her sheet, her
    # birthday and how she is to format her reply.
    korean_format = FORMAT_INSTRUCTIONS.replace("<zh>", "<ko>").replace("</zh>", "</ko>")
    assert llm.prompts[1][0] == ChatMessage(
        "system", f"{MANO_SHEET}\n\n당신의 생일은 4월 25일입니다.\n\n{korean_format}",
        cache_breakpoint=True,
    )
    system = system_of(llm.prompts[1])
    assert "櫻木真乃" in system
    assert "<ja>" in system and "<ko>" in system
    assert [(m.role, m.content) for m in llm.prompts[1] if m.role != "system"] == [
        ("user", "这只鸽子叫什么？"),
        ("assistant", "<ja>ピーちゃんです！</ja><zh>삐짱이에요!</zh>"),
        ("user", "好可爱"),
    ]


async def test_conversations_are_kept_apart(make_client: ClientFactory):
    llm = FakeLLM(["<ja>一</ja><ko>하나</ko>"], ["<ja>二</ja><ko>둘</ko>"])
    client = make_client(llm)
    first = await start_conversation(client)
    second = await start_conversation(client)

    await send_turn(client, first, "第一次")
    await send_turn(client, second, "第二次")

    assert [(m.role, m.content) for m in llm.prompts[1] if m.role != "system"] == [
        ("user", "第二次")
    ]
    listed = (await client.get("/api/conversations", params={"character_id": "mano"})).json()
    assert [c["id"] for c in listed] == [second, first]


async def test_unknown_character_or_conversation_is_rejected(make_client: ClientFactory):
    client = make_client(FakeLLM())

    res = await client.post("/api/conversations", json={"character_id": "nobody"})
    assert res.status_code == 404
    res = await client.post("/api/conversations/missing/turns", json={"text": "hi"})
    assert res.status_code == 404


async def test_reply_cut_off_inside_a_closing_tag_keeps_only_the_text(
    make_client: ClientFactory,
):
    client = make_client(FakeLLM(["<ja>はいっ</ja><ko>네</k"]))
    conversation_id = await start_conversation(client)

    events = await send_turn(client, conversation_id, "好吗")

    assert events[-1]["message"]["segments"] == [{"ja": "はいっ", "zh": "네"}]
