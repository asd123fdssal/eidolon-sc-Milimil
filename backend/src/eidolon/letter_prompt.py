"""What she writes a letter with (GLOSSARY.md「信」), and what comes of it: the prompt put
together from what is read beforehand (`LetterMaterial`), as the content prototype's second
version had it (`prototype/letters-content`), and the letter read back out of what the model
wrote (`parse_letter`).

The prompt opens with her character sheet, her birthday and her character facts in full; then
the producer, as turns tell of them; then how she speaks to the producer in the tier the
letter is written in (nothing in trust, nor where affinity is off), what there is between
them (the day they first talked, how many turns they have had, told as background alone,
and her own memories of the producer), their latest messages across every conversation, the
letters she wrote them before, not to be repeated, and how to write this one, on its
occasions, that day. Last, as the user's words, that she is to write it.

The model writes one JSON object: a salutation, three to five paragraphs, each in Japanese
with its Chinese, and where each thing between them came from. The sources only hold the
model to what happened; they are not kept. Delivery cues in the Chinese are taken out here;
those in the Japanese are kept, for reading it aloud, and taken out wherever it is shown
(`shown`).

The letters she wrote last (`read_earlier`) she writes with, and is told of besides, typing,
in a call and reaching out (`letters_section`): the table read is the one `letters` keeps,
read here, below it, for the turns to read, which `letters` itself is above."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from eidolon.affinity import Tier, affinity_prompt
from eidolon.characters import Character
from eidolon.delivery_cues import without_written_cues
from eidolon.llm import ChatMessage
from eidolon.producer import ProducerProfile, producer_prompt
from eidolon.today import always_known

Occasion = Literal[
    "close", "intimate", "complete", "her_birthday", "producer_birthday", "anniversary"
]
"""What she writes a letter on: her affinity first reaching close, first reaching intimate,
and her being complete (GLOSSARY.md「成就」); her birthday, the producer's, and the day they
first talked come round, 100 days on and every year after."""

OCCASIONS: tuple[Occasion, ...] = (
    "intimate", "close", "complete", "her_birthday", "producer_birthday", "anniversary"
)
"""Every occasion, in the order a letter of several names them."""

_OCCASIONS: dict[Occasion, str] = {
    "close": "프로듀서를 향한 마음이 처음으로 한 걸음 더 가까워졌습니다. 그를 더 믿게 되어 속마음을 털어놓고 싶습니다. "
    "스스로도 느낀 이 변화를 편지로 전하고 싶습니다.",
    "intimate": "프로듀서가 처음으로 아주 특별하고 의지할 수 있는 사람이 되었습니다. "
    "평소 말로 전하기 어려웠던 마음을 편지에 담고 싶습니다.",
    "complete": "프로듀서와 많은 이야기를 나누고, 여러 번 통화하고, 선물을 받고, 함께 일을 마쳤습니다. "
    "지금까지 함께한 시간을 돌아보며 편지로 고마움을 전하고 싶습니다.",
    "her_birthday": "오늘은 당신의 생일입니다. 늘 곁에 있어 준 프로듀서에게 감사 편지를 쓰고 싶습니다.",
    "producer_birthday": "오늘은 프로듀서의 생일입니다. 편지를 써서 생일을 축하하고 싶습니다.",
    "anniversary": "오늘은 프로듀서와 처음 대화한 날부터 {since} 되는 날입니다. "
    "처음 만났을 때를 돌아보며 편지로 기념하고 싶습니다.",
}

_RECALLED: dict[Occasion, str] = {
    "close": "처음 한 걸음 더 가까워진 날",
    "intimate": "처음 특별한 사람이 된 날",
    "complete": "함께한 시간을 돌아본 날",
    "her_birthday": "당신의 생일",
    "producer_birthday": "프로듀서의 생일",
    "anniversary": "만난 기념일",
}
"""Each occasion as she recalls a letter written on it."""

EARLIER = 3
"""How many of the letters she wrote the producer last she writes with, and is told of."""

LETTERS_HEADING = "# 프로듀서에게 쓴 편지"
"""What the section telling her of her letters, as she talks with the producer, opens with."""

_LETTERS_TOLD = (
    "당신이 직접 프로듀서에게 쓴 편지입니다. 그가 먼저 꺼내면 언제, 왜, 무엇을 썼는지 기억하세요. "
    "먼저 편지 이야기를 꺼내거나 문단을 통째로 읽지는 마세요."
)

ANNIVERSARY_DAYS = 100
"""How many days after they first talked their first anniversary is; then every year."""

WRITE = "(편지를 써 주세요.)"

SHORTER = "(본문이 너무 깁니다. 일본어 본문을 모두 합쳐 280자 이내로 줄이고, 같은 규칙에 따라 JSON 객체 전체를 다시 출력하세요.)"

_RULES = """# 편지 쓰기
프로듀서에게 직접 편지를 쓰세요. {occasion}
오늘은 {date}입니다.

- 본문은 일본어로 쓰고 각 문단에 자연스러운 한국어 번역을 붙이세요. 평소의 일인칭, 말버릇과 호칭을 사용해 캐릭터다운 편지를 쓰세요.
- 수신인은 평소 부르는 호칭으로 한 줄에 쓰세요. 예: 「プロデューサーさんへ」.
- 본문은 3~5문단으로 쓰고 일본어로 200~280자를 목표로 하세요. 300자를 넘기지 마세요. 서명은 앱에서 붙입니다.
- 프로듀서와 겪은 구체적 일은 제공된 기억, 대화 기록 또는 원작에 있는 내용만 쓰세요.
- 대화나 통화 횟수를 세거나 호감도, 단계, 업적을 언급하지 마세요.
- 음성 연기에 필요한 영어 지시는 [softly]처럼 일본어 문장 앞에만 가끔 붙이세요.
아래 형식의 JSON 객체만 출력하세요.
{{"salutation": "일본어 수신인", "paragraphs": [{{"ja": "일본어 본문", "zh": "한국어 번역"}}], "sources": ["각 사실의 출처를 한국어로 한 줄씩 작성"]}}"""


@dataclass(frozen=True)
class Said:
    """A message between them, as she reads it back: the day it was said where the producer
    is, whether she said it, and its words, without delivery cues."""

    day: date
    by_her: bool
    text: str


@dataclass(frozen=True)
class Paragraph:
    """A paragraph of a letter: in Japanese, delivery cues and all, and in Chinese."""

    ja: str
    zh: str


@dataclass(frozen=True)
class Written:
    """A letter as she wrote it: the salutation and the paragraphs, delivery cues and all
    in the Japanese."""

    salutation: str
    paragraphs: tuple[Paragraph, ...]

    @property
    def length(self) -> int:
        """How long the body is: the characters of its Japanese without delivery cues, but
        for spaces."""
        return sum(len("".join(shown(p.ja).split())) for p in self.paragraphs)


@dataclass(frozen=True)
class Earlier:
    """A letter she wrote the producer before: the day, on what, and what it says."""

    day: date
    occasions: tuple[Occasion, ...]
    written: Written


@dataclass(frozen=True)
class LetterMaterial:
    """What she writes a letter with, read beforehand."""

    character: Character
    profile: ProducerProfile
    tier: Tier | None
    """The tier she writes in; None where affinity is off."""
    first_day: date | None
    """The day they first talked, where the producer is; None if never."""
    turns: int
    memories: Sequence[str]
    """Her own memories of the producer, the earliest first."""
    said: Sequence[Said]
    """Their latest messages, across every conversation, the earliest first."""
    earlier: Sequence[Earlier]
    """The letters she wrote the producer before, the earliest first."""
    occasions: Sequence[Occasion]
    day: date
    """The day she writes it, where the producer is."""


def shown(text: str) -> str:
    """`text` of a letter as it is shown: without its delivery cues."""
    return without_written_cues(text)


def stored_occasions(stored: str) -> tuple[Occasion, ...]:
    """A letter's occasions as the letters table keeps them, a JSON array."""
    return tuple(json.loads(stored))


def stored_written(salutation: str, paragraphs: str) -> Written:
    """What a letter says as the letters table keeps it: the salutation, and the paragraphs
    a JSON array of {"ja", "zh"}."""
    return Written(salutation, tuple(Paragraph(p["ja"], p["zh"]) for p in json.loads(paragraphs)))


def read_earlier(db: sqlite3.Connection, user_id: str, character_id: str) -> list[Earlier]:
    """The latest `EARLIER` letters the character wrote the user, the earliest first."""
    rows = db.execute(
        "SELECT day, occasions, salutation, paragraphs FROM letters"
        " WHERE user_id = ? AND character_id = ? ORDER BY written_at DESC, id DESC LIMIT ?",
        (user_id, character_id, EARLIER),
    ).fetchall()
    return [
        Earlier(
            date.fromisoformat(day), stored_occasions(occasions), stored_written(salutation, body)
        )
        for day, occasions, salutation, body in reversed(rows)
    ]


def letters_section(earlier: Sequence[Earlier]) -> str | None:
    """The section telling her of the letters she wrote the producer, `earlier`, as she talks
    with them: each with its day, its occasions and what it says, without delivery cues;
    None without any."""
    if not earlier:
        return None
    return "\n\n".join([f"{LETTERS_HEADING}\n{_LETTERS_TOLD}", *map(_recalled, earlier)])


def letter_prompt(material: LetterMaterial) -> list[ChatMessage]:
    """The prompt she writes the letter on."""
    character = material.character
    facts = "\n\n".join(f.text for f in character.facts)
    opening = [*always_known(character, None), *([f"# 당신의 경험\n{facts}"] if facts else [])]
    context = [
        *(affinity_prompt(material.tier, None) if material.tier is not None else []),
        _between(material),
        _said(material.said),
        *([_earlier(material.earlier)] if material.earlier else []),
        _RULES.format(occasion=_occasion(material), date=_date(material.day)),
    ]
    return [
        ChatMessage("system", "\n\n".join(opening)),
        ChatMessage("system", producer_prompt(material.profile)),
        ChatMessage("system", "\n\n".join(context)),
        ChatMessage("user", WRITE),
    ]


def shorter_prompt(prompt: Sequence[ChatMessage], written: str) -> list[ChatMessage]:
    """The prompt she rewrites a letter too long on: `prompt`, what she `written`, and that
    it is too long."""
    return [*prompt, ChatMessage("assistant", written), ChatMessage("user", SHORTER)]


def parse_letter(text: str) -> Written | None:
    """The letter the model wrote in `text`, without the delivery cues of its Chinese; None if
    there is none: no JSON object, or one without a salutation or a paragraph."""
    try:
        found = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    salutation, paragraphs = found.get("salutation"), found.get("paragraphs")
    if not isinstance(salutation, str) or not shown(salutation) or not isinstance(paragraphs, list):
        return None
    kept = []
    for p in paragraphs:
        if not isinstance(p, dict):
            return None
        ja, zh = p.get("ja"), p.get("zh")
        if not isinstance(ja, str) or not isinstance(zh, str) or not shown(ja) or not shown(zh):
            return None
        kept.append(Paragraph(ja.strip(), shown(zh)))
    if not kept:
        return None
    return Written(salutation.strip(), tuple(kept))


def _occasion(material: LetterMaterial) -> str:
    since = _since(material.first_day, material.day)
    told = [_OCCASIONS[o].format(since=since) for o in material.occasions]
    if len(told) == 1:
        return told[0]
    each = "\n".join(f"- {t}" for t in told)
    return f"오늘은 여러 일이 겹쳤습니다.\n{each}\n모두 이 편지에 담으세요."


def _since(first_day: date | None, day: date) -> str:
    """How long they have known each other on `day`, as she counts it: 100 days within the
    first year, else the years, a letter put off to the next day counted as on its own."""
    years = 0 if first_day is None else (day - first_day).days // 365
    if years == 0:
        return f"{ANNIVERSARY_DAYS}일째"
    return f"만 {years}년"


def _between(material: LetterMaterial) -> str:
    lines = []
    if material.first_day is not None:
        lines.append(
            f"- 처음 대화한 날은 {_date(material.first_day)}이며, 지금까지 {material.turns}턴 대화했습니다. "
            "(배경으로만 참고하고 편지에는 쓰지 마세요.)"
        )
    lines += [f"- 기억: {m}" for m in material.memories]
    return "# 두 사람 사이에 있었던 일\n" + ("\n".join(lines) or "(없음)")


def _said(said: Sequence[Said]) -> str:
    lines = [f"[{_date(s.day)}] {'당신' if s.by_her else '프로듀서'}: {s.text}" for s in said]
    return "# 최근 대화 기록 (시간순)\n" + ("\n".join(lines) or "(없음)")


def _earlier(earlier: Sequence[Earlier]) -> str:
    return (
        "# 프로듀서에게 이전에 쓴 편지\n"
        "이전에 썼던 이야기를 반복하지 말고, 시작과 맺음도 다르게 쓰세요.\n\n"
        + "\n\n".join(map(_recalled, earlier))
    )


def _recalled(letter: Earlier) -> str:
    """`letter` as she reads it back: its day and occasions, then what it says, without
    delivery cues."""
    on = ", ".join(_RECALLED[o] for o in letter.occasions)
    body = "\n".join(shown(p.ja) for p in letter.written.paragraphs)
    return f"## {_date(letter.day)} ({on})\n{shown(letter.written.salutation)}\n{body}"


def _date(day: date) -> str:
    return f"{day.year}년 {day.month}월 {day.day}일"
