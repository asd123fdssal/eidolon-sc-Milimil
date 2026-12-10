"""Jev judging a segment's emotion: what it is asked through TypeSafe's System One endpoint,
how its Choice answers are read, and how judging is configured."""

import httpx
import pytest

from eidolon.emotion import ModelEmotionJudge, SaidSegment, SegmentToJudge
from eidolon.judge import JevJudge, JudgeError
from tests.test_retrieval_services import MANO, client, recording

SEGMENT = SegmentToJudge(
    MANO, "你今天很可爱",
    [SaidSegment("[shyly]ほわっ……", "哇……")],
    SaidSegment("ありがとうございます！", "谢谢！"),
)


def answered(requests: list[dict], answers: dict) -> ModelEmotionJudge:
    body = {"model": "typesafe/jev-1.13-20260917", "answers": answers}
    return ModelEmotionJudge(JevJudge(
        "jev-key", "typesafe/jev-1.13", "http://jev.test/api/v1",
        client(recording(requests, httpx.Response(200, json=body))),
    ))


# Keys in no fixed order, as Jev sends them.
EMOTION = {"type": "choice", "choice": "수줍음", "confidence": 0.47, "probabilities": {
    "화남": 0, "슬픔": 0, "평온": 0, "기쁨": 0.45, "수줍음": 0.54, "놀람": 0.01, "생각 중": 0,
}}
NOD = {"type": "choice", "choice": "해당 없음", "confidence": 0.8, "probabilities": {
    "부정": 0.02, "해당 없음": 0.9, "동의": 0.08,
}}


async def test_jev_is_asked_both_questions_of_the_segment_at_once():
    requests: list[dict] = []

    await answered(requests, {"emotion": EMOTION, "nod": NOD}).judge_emotion(SEGMENT)

    [request] = requests
    assert request["url"] == "http://jev.test/api/v1/systemone"
    assert request["auth"] == "Bearer jev-key"
    assert request["state"] == {
        "캐릭터": "櫻木真乃",
        "프로듀서의 말": "你今天很可爱",
        "같은 답변의 앞선 대사": ["[shyly]ほわっ…… (哇……)"],
        "현재 대사": "ありがとうございます！",
        "현재 한국어 자막": "谢谢！",
    }
    emotion, nod = request["questions"]["emotion"], request["questions"]["nod"]
    assert emotion["type"] == nod["type"] == "choice"
    assert set(emotion["criteria"]) == {"평온", "기쁨", "수줍음", "놀람", "슬픔", "화남", "생각 중"}
    assert set(nod["criteria"]) == {"동의", "부정", "해당 없음"}


async def test_the_first_segment_has_none_before_it():
    requests: list[dict] = []
    first = SegmentToJudge(MANO, "早上好", [], SaidSegment("おはよう！", "早上好！"))

    await answered(requests, {"emotion": EMOTION, "nod": NOD}).judge_emotion(first)

    assert requests[0]["state"]["같은 답변의 앞선 대사"] == "(답변의 첫 문단입니다.)"


async def test_jevs_answers_are_read_by_option_name():
    answer = await answered([], {"emotion": EMOTION, "nod": NOD}).judge_emotion(SEGMENT)

    assert answer.emotions == {
        "angry": 0, "sad": 0, "calm": 0, "happy": 0.45, "shy": 0.54, "surprised": 0.01,
        "thinking": 0,
    }
    assert answer.nods == {"no": 0.02, None: 0.9, "yes": 0.08}


@pytest.mark.parametrize(
    "answers",
    [
        {"emotion": EMOTION},
        {"emotion": {"type": "choice", "probabilities": {"大哭": 1}}, "nod": NOD},
        {"emotion": EMOTION, "nod": {"type": "noul", "noul": 0.9}},
    ],
    ids=["missing", "no known option", "not a choice"],
)
async def test_answers_that_cannot_be_read_are_reported(answers: dict):
    with pytest.raises(JudgeError, match="nod|emotion"):
        await answered([], answers).judge_emotion(SEGMENT)


async def test_jev_errors_are_reported():
    judge = ModelEmotionJudge(JevJudge(
        "k", "typesafe/jev-1.13", "http://jev.test/api/v1",
        client(lambda _: httpx.Response(429, text="slow down")),
    ))

    with pytest.raises(JudgeError, match="429"):
        await judge.judge_emotion(SEGMENT)

