import json

import httpx
import pytest

from eidolon.affinity import Judged
from eidolon.affinity_judge import affinity_questions, read_judged
from eidolon.judge import LocalJudge, judge_thresholds_for, turn_state
from eidolon.retrieval import ModelRetrievalJudge, judge_questions
from tests.test_retrieval_services import MANO


@pytest.mark.parametrize(("undecided", "expected"), [
    ("affinity", None), ("out_of_line", None), (None, Judged(1, out_of_line=True)),
])
async def test_local_affinity_with_retrieval_and_photo(
    undecided: str | None, expected: Judged | None
):
    answer = {
        "needs_retrieval": False, "recall": True, "about_producer": False,
        "affinity": "uncomfortable", "out_of_line": "yes", "manipulation": False, "photo": True,
    }
    if undecided is not None:
        answer[undecided] = "unsure"

    def respond(request: httpx.Request) -> httpx.Response:
        schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
        assert "unsure" in schema["properties"]["affinity"]["enum"]
        assert "unsure" in schema["properties"]["out_of_line"]["enum"]
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(answer)}}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = LocalJudge("", "test-model", "http://localhost/v1", client)
        judge = ModelRetrievalJudge(model, judge_thresholds_for("test-model"))
        result = await judge.judge(MANO, [], "그때 어땠어? 사진도 보여 줄래?", affinity=True, photo=True)

    assert result == ("recall", expected, True)


@pytest.mark.parametrize(("text", "reversed_levels", "scene", "first_korean_level"), [
    ("안녕하세요", False, False, "심하게 상처 줌"),
    ("안녕하세요", True, False, "깊이 감동함"),
    ("おはよう", False, False, None),
    ("안녕하세요", False, True, None),
])
async def test_korean_rubric_preserves_score_order_and_other_judge_context(
    text: str, reversed_levels: bool, scene: bool, first_korean_level: str | None
):
    questions = judge_questions(affinity=True, nsfw=scene)
    if reversed_levels:
        questions["affinity"]["criteria"] = questions["affinity"]["criteria"][::-1]

    def respond(request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["messages"][0]["content"]
        prompt, _, data = content.partition("\n")
        sent = json.loads(data)["questions"]
        if first_korean_level is None:
            assert sent == questions
            score = "2"
        else:
            criteria = sent["affinity"]["criteria"]
            first = "touched" if reversed_levels else "hurt"
            assert next(iter(criteria)) == first
            assert criteria[first].startswith(first_korean_level)
            assert "진심과 비꼼" in prompt and "affinity=unsure" in prompt
            score = "pleased"
        answer = {
            "affinity": score, "out_of_line": "no", "manipulation": False,
            "needs_retrieval": False, "recall": False, "about_producer": False,
        }
        if scene:
            answer["beyond"] = False
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(answer)}}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = LocalJudge("", "test-model", "http://localhost/v1", client)
        answers = await model.ask(turn_state(MANO, [], text), questions)

    expected_level = (1 if reversed_levels else 3) if first_korean_level is not None else 2
    assert read_judged(answers, judge_thresholds_for("test-model")) == Judged(expected_level)


@pytest.mark.parametrize(("text", "score", "expected"), [
    ("네 참 잘하시겠네요", "unsure", None),
    ("후렴 고음이 맑고 시원하게 뻗더라.", "pleased", Judged(3)),
])
async def test_retrieval_keeps_a_separate_affinity_decision(
    text: str, score: str, expected: Judged | None
):
    def respond(_: httpx.Request) -> httpx.Response:
        answer = {
            "affinity": score, "out_of_line": "no", "manipulation": False,
            "needs_retrieval": True, "recall": False, "about_producer": False,
        }
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(answer)}}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = LocalJudge("", "test-model", "http://localhost/v1", client)
        judge = ModelRetrievalJudge(model, judge_thresholds_for("test-model"))
        result = await judge.judge(MANO, [], text, affinity=True)

    assert result == ("references", expected, False)


@pytest.mark.parametrize(("text", "label", "expected"), [
    ("네, 그때 봐요.", "neutral", Judged(2)),
    ("넌 한심한 인간이야.", "hurt", Judged(0)),
    ("네 참 잘하시겠네요", "unsure", None),
    ("후렴 고음이 맑고 시원하게 뻗더라.", "pleased", Judged(3)),
])
async def test_standalone_korean_labels_map_to_existing_levels_or_abstain(
    text: str, label: str, expected: Judged | None
):
    def respond(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        schema = data["response_format"]["json_schema"]["schema"]
        assert label in schema["properties"]["affinity"]["enum"]
        prompt, _, content = data["messages"][0]["content"].partition("\n")
        assert "진심과 비꼼이 모두 자연스러우면 affinity는 반드시 unsure" in prompt
        criteria = json.loads(content)["questions"]["affinity"]["criteria"]
        for positive in ("pleased", "touched"):
            assert "칭찬이나 배려의 근거가 발화에 드러나야" in criteria[positive]
        answer = {"affinity": label, "out_of_line": "no", "manipulation": False}
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(answer)}}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = LocalJudge("", "test-model", "http://localhost/v1", client)
        answers = await model.ask(turn_state(MANO, [], text), affinity_questions())

    assert read_judged(answers, judge_thresholds_for("test-model")) == expected


def test_an_ambiguous_considerate_score_adds_no_penalty():
    answers = {
        "affinity": {"probabilities": {"2": 1.0}},
        "out_of_line": {"noul": 0.0},
        "manipulation": {"noul": 0.0},
        "considerate": {"probabilities": {"0": 0.52, "1": 0.48}},
    }

    judged = read_judged(answers, judge_thresholds_for("test-model"), days="period")

    assert judged is not None
    assert judged.considerate_step == 0
