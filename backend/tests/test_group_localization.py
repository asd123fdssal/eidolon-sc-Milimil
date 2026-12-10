from tests.conftest import ClientFactory
from tests.fakes import FakeLLM


async def test_group_topic_keeps_japanese_dialogue_and_serves_its_korean_caption(
    make_client: ClientFactory,
):
    llm = FakeLLM(["<ja>公園に鳩がいました。</ja><zh>공원에 비둘기가 있었어요.</zh>"])
    client = make_client(llm)

    result = await client.post("/api/groups", json={"name": "오늘 이야기", "character_ids": ["mano"]})

    assert result.status_code == 201, result.text
    group = result.json()
    assert group["name"] == "오늘 이야기"
    [line] = group["lines"]
    assert (line["speaker"], line["text"], line["zh"]) == (
        "mano", "公園に鳩がいました。", "공원에 비둘기가 있었어요.",
    )
    system, prompt = llm.prompts[0]
    assert "지금은 단체 대화 중입니다." in system.content
    assert "새 화제를 먼저 꺼내세요." in prompt.content
    assert "<ja>일본어 원문</ja><zh>한국어 자막</zh>" in prompt.content

    saved = await client.get(f"/api/group/{group['id']}")
    assert saved.status_code == 200
    assert saved.json()["lines"] == [line]
