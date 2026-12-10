"""Her emotion in each segment of a reply during a call (GLOSSARY.md「情绪」), for her stand.

Each segment is judged once it is complete, in a request of its own, while it is being
voiced: which of seven emotions she shows saying it, and whether she agrees or disagrees,
so that she nods or shakes her head. The judge model (`judge`) answers both as Choice
questions, with each option's probability. Only the stand shows the answer: it never
reaches the conversation record, and the delivery cues, which only change her voice, stay
as they are.

The judge is always the deployer's judge model; without one no segment is judged. An
answer it is unsure of, its likeliest option below `min_probability`, says she is calm,
which the browser takes as keeping her mood; one that takes longer than `timeout`, or
fails, says nothing at all, and is not asked again.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from eidolon.characters import Character
from eidolon.judge import JudgeError, JudgeModel

log = logging.getLogger(__name__)

Emotion = Literal["calm", "happy", "shy", "surprised", "sad", "angry", "thinking"]
Nod = Literal["yes", "no"]

T = TypeVar("T")


@dataclass(frozen=True)
class SaidSegment:
    """A segment of her reply: its Japanese, delivery cues and all, and its subtitle."""

    ja: str
    zh: str


@dataclass(frozen=True)
class SegmentToJudge:
    """What a segment is judged by: who she is, what the user said, the reply's segments
    before it, and the segment itself."""

    character: Character
    user_said: str
    before: Sequence[SaidSegment]
    segment: SaidSegment


@dataclass(frozen=True)
class EmotionAnswer:
    """How likely each emotion is, and each of nodding, shaking her head and neither (None)."""

    emotions: Mapping[Emotion, float]
    nods: Mapping[Nod | None, float]


class EmotionJudge(Protocol):
    async def judge_emotion(self, segment: SegmentToJudge) -> EmotionAnswer:
        """How she feels saying `segment`. Raises JudgeError if it cannot be told."""
        ...


@dataclass(frozen=True)
class EmotionJudging:
    """Judging each segment's emotion during calls, with the deployer's `judge`."""

    judge: EmotionJudge
    min_probability: float
    """The likeliest emotion's probability below which the answer is calm, and the
    likeliest nod's below which there is none."""
    timeout: float
    """How long, in seconds, the judge may take before the segment goes unjudged."""

    async def message(self, reply: int, segment: int, said: SegmentToJudge) -> dict | None:
        """The `emotion` server message for segment `segment` of reply `reply`, or None if
        it could not be judged in time."""
        try:
            answer = await asyncio.wait_for(self.judge.judge_emotion(said), self.timeout)
        except TimeoutError:
            log.info("emotion judge took over %ss; the segment goes unjudged", self.timeout)
            return None
        except JudgeError:
            log.warning("emotion judge failed; the segment goes unjudged", exc_info=True)
            return None
        emotion, nod = decide(answer, self.min_probability)
        return {"type": "emotion", "reply": reply, "segment": segment, "emotion": emotion, "nod": nod}


def decide(answer: EmotionAnswer, min_probability: float) -> tuple[Emotion, Nod | None]:
    """The emotion and the nod `answer` says, each its likeliest option unless that is
    below `min_probability`: then she is calm, and neither nods nor shakes her head."""
    return (
        _likeliest(answer.emotions, min_probability, "calm"),
        _likeliest(answer.nods, min_probability, None),
    )


def _likeliest(probabilities: Mapping[T, float], min_probability: float, otherwise: T) -> T:
    if not probabilities:
        return otherwise
    best, probability = max(probabilities.items(), key=lambda item: item[1])
    return best if probability >= min_probability else otherwise


_EMOTION_OPTIONS: dict[str, tuple[Emotion, str]] = {
    "평온": ("calm", "별다른 감정 없이 대답하거나 인사하거나 전달하거나 확인함"),
    "기쁨": ("happy", "즐거움, 신남, 고마움, 기대"),
    "수줍음": ("shy", "쑥스러움, 홍조, 칭찬이나 속마음 이야기에 부끄러워함"),
    "놀람": ("surprised", "놀라거나 예상 밖의 일에 당황함"),
    "슬픔": ("sad", "속상함, 실망, 외로움, 걱정, 분함"),
    "화남": ("angry", "불만, 나무람, 토라짐, 용납할 수 없음"),
    "생각 중": ("thinking", "생각하거나 망설이거나 말을 고름"),
}
_NOD_OPTIONS: dict[str, tuple[Nod | None, str]] = {
    "동의": ("yes", "프로듀서의 말에 긍정하거나 승낙하거나 맞장구침. 고개를 끄덕임"),
    "부정": ("no", "프로듀서의 말을 부정하거나 거절하거나 반대함. 고개를 저음"),
    "해당 없음": (None, "진술, 질문, 인사, 자신의 이야기를 하는 등 동의나 부정에 해당하지 않음"),
}
_SCENE = (
    "《아이돌 마스터 샤이니 컬러즈》 283 프로덕션 소속 아이돌 또는 사무원이 프로듀서와 통화하는 장면입니다. "
    "`현재 대사`는 인물이 실제로 말한 일본어입니다. 대괄호 속 영어와 <whisper> 같은 태그는 음성 연기 지시입니다. "
    "`현재 한국어 자막`은 그 대사의 뜻입니다. "
)
_EMOTION_QUESTION = {
    "type": "choice",
    "instructions": _SCENE + "현재 대사를 말할 때 얼굴에 가장 뚜렷하게 드러나는 감정을 고르세요.",
    "criteria": {name: description for name, (_, description) in _EMOTION_OPTIONS.items()},
}
_NOD_QUESTION = {
    "type": "choice",
    "instructions": _SCENE + "현재 대사가 프로듀서의 말에 대한 동의인지, 부정인지, 어느 쪽도 아닌지 고르세요.",
    "criteria": {name: description for name, (_, description) in _NOD_OPTIONS.items()},
}


class ModelEmotionJudge:
    """The judge model, asked about each segment in one request of two Choice questions:
    her emotion, and whether she agrees or disagrees. Answers are read by option name, the
    order of the model's probabilities being any."""

    def __init__(self, judge_model: JudgeModel) -> None:
        self._judge_model = judge_model

    async def judge_emotion(self, segment: SegmentToJudge) -> EmotionAnswer:
        before = [f"{s.ja} ({s.zh})" for s in segment.before]
        answers = await self._judge_model.ask(
            {
                "캐릭터": segment.character.name,
                "프로듀서의 말": segment.user_said,
                "같은 답변의 앞선 대사": before or "(답변의 첫 문단입니다.)",
                "현재 대사": segment.segment.ja,
                "현재 한국어 자막": segment.segment.zh,
            },
            {"emotion": _EMOTION_QUESTION, "nod": _NOD_QUESTION},
        )
        return EmotionAnswer(
            _read(answers, "emotion", _EMOTION_OPTIONS), _read(answers, "nod", _NOD_OPTIONS)
        )


def _read(answers: dict, question: str, options: dict[str, tuple[T, str]]) -> dict[T, float]:
    """The probability of each of `options` the judge model gave in answer to `question`."""
    try:
        probabilities = answers[question]["probabilities"]
        read = {options[name][0]: float(p) for name, p in probabilities.items() if name in options}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise JudgeError(f"判断模型对 {question} 的回答无法解析") from e
    if not read:
        raise JudgeError(f"判断模型对 {question} 的回答里没有任何选项")
    return read
