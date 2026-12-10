"""The conversation engine: one conversation turn in, the character's reply out.

It knows nothing about voice. Given a conversation and the user's input text it
retrieves what the turn calls for, assembles the prompt, streams the chat model's structured reply as per-segment
deltas, and records both sides of the turn once the reply is complete.

Every turn, typed or spoken, speaks the same protocol: `user` (the input as taken up),
then any `delta`s, then `done` or `error`. Among the deltas, `SegmentComplete` says
when a segment is complete; it stays on the server. Input that is blank or too long is rejected
before the model is asked; a turn that is rejected or fails part-way leaves no record,
and what went wrong stays in the server log.

When retrieval is available the chat model is offered the recall-story tool on every
turn, but forbidden to call it in one that already recalled an episode. Its calls are
answered and the model asked again, once at most since every round costs the model's
time to first token; whatever it says along the way is part of the reply, and only the
reply is recorded.

Every turn carries the world setting, when there is one, after the character sheet: the
office and its units, and the character's own songs and lives, each release and live
told as past or still to come by the day it is where the user is, the day the prompt about now tells.
The two open the prompt, with how she is to format her reply, as a system message of their
own, the same for every user's turns with her that day, marked for the service to cache;
who the producer is follows in another, then the conversation so far. What changes from
turn to turn (the time, her affinity, the letters she wrote the producer last, what retrieval
found) comes after the conversation, in a system message just before what the user is saying
now, and is not carried into the turns after it: so each turn's prompt opens as the one
before it did, up to the end of the conversation so far, marked for the service to cache too
(ADR-0020).

The chat model reads at least as many of the latest turns as the deployer says, but they
are cut back only every so often, so what it reads opens the same way for a while
(`chat_history`).

The user's memories that retrieval finds go into the prompt, and once a turn is
recorded memory writes down what the user revealed in it, when memory is on. Once the
conversation's third turn is recorded, the background model names the conversation
(`titles`), memory on or off; her prompt never carries the title.

A turn can be told to stop part-way (a call's user interrupting the character): the
model and any tool it is waiting on are abandoned at once, and the turn is recorded as
ever, with only the segments complete by then.

Each turn runs on the models it is given (see `OwnKeys.for_turn`): one plays the
character, the other (the background model) writes down memories and names the
conversation. When the user's own fails, the turn fails saying so. Retrieval is always the deployer's.

Where affinity is on as the turn begins (GLOSSARY.md「好感度」) and she is not in a cooldown,
the deployer's judge model judges what the user said to her before she replies: in the
same request as retrieval's judge, or, retrieval off, in one of its own while the turn gets
on with the rest. Once her reply is recorded affinity changes as it judged, and the change
is recorded with her reply; `done` tells it, and where it leaves her affinity. A turn not
recorded changes nothing; one the judge model could not judge leaves it as it is. She
replies in the tier the turn began in, knowing how what the user said made her feel, and
parting with the user if it is to begin a cooldown (GLOSSARY.md「冷却」); in one, she has no
turns (`Admissions`). What it judged of a turn recorded, and whether the turn began a
cooldown, the turn's activity record keeps (`TurnJudged`). In a call she parts by hanging
up, after that turn, after the user has been out of line once too often in the call, or
after the call's latest turns have taken too much off her affinity (`affinity.ends`),
warning the user first halfway there (`affinity.warns`): the turn is told it is in a call,
how often so far and how much each turn so far took, and once recorded tells the call what
came of it (`CallTurnRecorded`). Outside calls she parts the same way after the same turns,
counted over the conversation's latest typed turns, warning the user first that she will not
want to talk, and ends the conversation (GLOSSARY.md「已结束的对话」): each typed turn is
recorded with what it came to (`Typed`), the latest read back as the next begins; the one
she ends it after is recorded with her ending it, which `done` tells, and why, which the
activity record keeps, and those `on_ended` has are told then, for her to hang up a call in
it. A turn in a conversation she has ended is rejected, as is one that finds it ended,
elsewhere, as it is recorded.

In a turn that could have a photo (`photos`), typed or in a call, the judge model is asked whether the
user asks her for one, along with whatever else it is asked, or apart where it is asked
nothing else; failing, the turn has none. Asked, she is told so in the system message that
changes from turn to turn, and may write a photo tag at the front of her reply: unless her
affinity is in its coldest tier, the photo begins the moment it closes, and `photo` tells
the browser its id before her first words; any other turn's tag is dropped. The user's
photos this hour used up, she is told she cannot send one now, and `photos-used-up` tells
the browser when the user may ask again, just before `done`. Her reply is recorded with the
photo, being generated; a reply not recorded drops it. From then on her prompt carries the
tag before her reply, as she wrote it, so she knows what she sent; that of a photo not sent
after all marked failed, and she is told what that means (`photos.NOT_RECEIVED`).
Retrieval, memory and the judge model never read it. How the photo comes out is not the
turn's to wait for: `photo_came_out` tells, once it has. In a turn that could have no photo,
she is told in that system message that she cannot send photos (`photos.CANNOT_SEND`), the
judge model not asked.

She learns of the conversation's events (GLOSSARY.md「对话事件」) from a line of narration
before the user's words that came next, or before what the user is saying now; it leaves
her prompt with those words. Until she has replied or reached out after a gift, she is also
told to respond to it, once, however many came. Retrieval, memory and the judge model never
read the events.

She can also say something first, the user not talking to her (`reach_out`, GLOSSARY.md
「搭话」): not a turn (ADR-0026), but asked for as one is, on whichever model it is given, her
prompt laid out the same. From then on her prompt tells of it as of an event, by the time it
was where the producer is, followed by her words as her replies are written: so it goes with
the turn after it, and the roles keep the order every protocol takes. Retrieval, memory and
the judge model read those the user answers, after the last turn, as her latest words.
"""

import asyncio
import json
import logging
import re
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Literal, ParamSpec, TypeVar

from eidolon.affinity import (
    FED_UP_TURNS,
    HIGHEST,
    Affinities,
    Days,
    EndsFor,
    Judged,
    Parting,
    Status,
    Tier,
    affinity_prompt,
    ends,
    hurt,
    nsfw_open,
    tier_prompt,
    warns,
)
from eidolon.affinity_judge import AffinityJudge
from eidolon.characters import Character
from eidolon.clock import Clock
from eidolon.config import FishAudioModel, ImageSettings
from eidolon.cycles import HerDays
from eidolon.data_access import Database
from eidolon.delivery_cues import without_cues
from eidolon.gift_catalog import Gift
from eidolon.happenings import Happenings, Open, Rewarded
from eidolon.her_cycle import HerDay, Period, Premenstrual
from eidolon.her_now import HerNow, KnownNow, Occasion
from eidolon.her_weather import KnownWeather
from eidolon import inference_trace
from eidolon.inference_scheduler import BackgroundScheduler
from eidolon.judge import JudgeError
from eidolon.letter_prompt import Earlier, letters_section, read_earlier
from eidolon.llm import ChatLLM, ChatMessage, LLMError, Reasoning, Tool, ToolCall, TurnLLMs
from eidolon.memory import Memories, last_turn_query
from eidolon.own_keys import OwnKeyFailed
from eidolon.photos import CANNOT_SEND, NOT_RECEIVED, Eligibility, Photos, photo_turn
from eidolon.producer import ProducerProfile, effective_timezone, local_date, producer_prompt
from eidolon.promises import Promises
from eidolon.recent_moments import moments_section
from eidolon.reply_format import (
    format_instructions,
    is_japanese,
    PhotoTagged,
    ReplyParser,
    Segment,
    SegmentComplete,
    SegmentDelta,
    SpeechDelta,
    format_reply,
)
from eidolon.retrieval import RECALL_STORY_TOOL, Retrieval, Retrieved
from eidolon.store import (
    Conversation,
    ConversationEnded,
    ConversationEvent,
    Message,
    NewPhoto,
    Photo,
    ReachOut,
    Recorded,
    Store,
    Typed,
    add_turn,
    add_unwell,
    read_ended,
    read_last_contact,
    read_profile,
    read_record,
    timestamp,
    told_her,
)
from eidolon.titles import Titles
from eidolon.today import always_known
from eidolon.world import World

MAX_INPUT_LENGTH = 2000
"""The longest thing a user can say in one turn, typed or spoken, in characters; longer
input is rejected, not cut short."""
MAX_TOOL_ROUNDS = 1
"""How many rounds of tool calls the chat model gets in one turn; after that it has to answer."""
LAST_ROUND_NOTE = (
    "(이번 턴에는 도구를 더 쓰지 말고 프로듀서에게 답하세요. 위 내용으로 답하기 어렵다면 "
    "기억이 잘 나지 않는다고 자연스럽게 말하세요. 검색, 도구, 기록이나 에피소드 자료는 언급하지 마세요.)"
)
"""Added to each tool result the model reads just before the round that forbids tool calls.
Without it the model, still wanting to look something up, writes out its own tool-call
markup as the reply. Worded and verified against the real chat model; rewording it needs
that verification again."""


@dataclass(frozen=True)
class UserSaid:
    """What the user said, as the turn takes it up; every turn opens with it."""

    text: str
    type: Literal["user"] = field(default="user", init=False)


@dataclass(frozen=True)
class PhotoPending:
    """She is sending a photo with her reply, being generated (GLOSSARY.md「照片」): its id,
    to wait on. Comes before her first words."""

    id: str
    status: Literal["pending"] = field(default="pending", init=False)
    type: Literal["photo"] = field(default="photo", init=False)


@dataclass(frozen=True)
class PhotosUsedUp:
    """The user asked for a photo with their photos this hour used up: they may ask again
    at `retry_at` (ISO). Comes just before `done`."""

    retry_at: str
    type: Literal["photos-used-up"] = field(default="photos-used-up", init=False)


@dataclass(frozen=True)
class TurnDone:
    """The recorded reply, with how the turn changed her affinity if it did; her affinity
    after it (`Status.shown`), None where affinity is off; her ending the conversation
    after it (`ConversationEvent.shown`), None if she did not; what the turn was rewarded
    with (`Happenings.turn_recorded`), None if nothing; and her being unwell, recorded
    before it (`ConversationEvent.shown`), None if it was not. The turn succeeded."""

    message: Message
    affinity: dict[str, str | None] | None = None
    ended: dict | None = None
    rewarded: Rewarded | None = None
    unwell: dict | None = None
    type: Literal["done"] = field(default="done", init=False)



@dataclass(frozen=True)
class InCall:
    """The turn is taken in a call, in which the user has been out of line (GLOSSARY.md
    「不该说的话」) `out_of_line` times so far, in turns recorded, which took `hurts` each off
    her affinity (`affinity.hurt`), the latest last."""

    out_of_line: int = 0
    hurts: tuple[float, ...] = ()
    connected_at: datetime | None = None
    """When the call connected, as the clock told: they were last in touch before it."""


@dataclass(frozen=True)
class CallTurnRecorded:
    """What a turn of a call, now recorded, comes to for the call: whether the user was out
    of line in it, and whether she hangs up after it and why; if for a cooldown, when it
    ends (None should the cooldown not have begun after all, another turn recorded
    meanwhile); how much it hurt her (`affinity.hurt`). Comes just before
    `done`, in calls only; it stays on the server."""

    out_of_line: bool = False
    hangs_up: EndsFor | None = None
    cooldown_until: datetime | None = None
    hurt: float = 0.0
    type: Literal["call-turn-recorded"] = field(default="call-turn-recorded", init=False)


@dataclass(frozen=True)
class TurnJudged:
    """What the judge model made of a turn now recorded (GLOSSARY.md「好感度」), whether the
    turn began a cooldown, and why she ended the conversation after it, if she did, for its
    activity record. Comes just before `done`, in turns judged only; it stays on the server."""

    judged: Judged
    cooled: bool
    ended: EndsFor | None = None
    type: Literal["turn-judged"] = field(default="turn-judged", init=False)


@dataclass(frozen=True)
class TurnFailed:
    """Why the turn failed, for the user to read; it left no record."""

    message: str
    type: Literal["error"] = field(default="error", init=False)


@dataclass(frozen=True)
class TurnRejected:
    """Why the turn was rejected for its input, for the user to read; it left no record.
    The browser is told it as it is told a failure."""

    message: str
    type: Literal["error"] = field(default="error", init=False)


TurnEvent = (
    UserSaid
    | PhotoPending
    | SegmentDelta
    | SpeechDelta
    | SegmentComplete
    | CallTurnRecorded
    | TurnJudged
    | PhotosUsedUp
    | TurnDone
    | TurnFailed
    | TurnRejected
)
"""A turn's events: `user`, then `photo` if she sends one, any `delta`s, then
`photos-used-up` if the user's photos are, and `done`, or `error`. `shown(event)` is the
event as it goes out to the browser, except `SpeechDelta`, `SegmentComplete`,
`CallTurnRecorded` and `TurnJudged`, which do not."""


def shown(event: TurnEvent) -> dict:
    """The event as it goes out to the browser: `done`'s reply as `Message.shown` has it,
    and what the turn was rewarded with as `Rewarded.shown` has it."""
    if isinstance(event, TurnDone):
        return asdict(event) | {
            "message": event.message.shown(),
            "rewarded": event.rewarded and event.rewarded.shown(),
        }
    return asdict(event)

FAILED = "아이돌이 지금은 답장할 수 없어요. 잠시 후 다시 시도해 주세요."
"""What the user reads when a turn fails; the details stay in the server log."""
TOO_LONG = f"메시지는 {MAX_INPUT_LENGTH}자까지 입력할 수 있어요."
"""What the user reads when a turn is rejected for input over `MAX_INPUT_LENGTH`."""
BLANK = "보낼 메시지를 입력해 주세요."
"""What the user reads when a turn is rejected for blank input."""
ENDED = "아이돌이 대화를 마쳤어요."
"""What the user reads when a turn is rejected for the conversation she has ended."""

log = logging.getLogger(__name__)

class EmptyReply(RuntimeError):
    pass


class _Stopped(Exception):
    """The turn was told to stop."""


P = ParamSpec("P")
T = TypeVar("T")


async def _unless_stopped(
    stop: asyncio.Event | None, work: Callable[P, Awaitable[T]], *args: P.args, **kwargs: P.kwargs
) -> T:
    """What `work` comes to, unless `stop` is set first: then it is abandoned and this
    raises _Stopped."""
    if stop is None:
        return await work(*args, **kwargs)
    if stop.is_set():
        raise _Stopped
    working = asyncio.ensure_future(work(*args, **kwargs))
    stopped = asyncio.ensure_future(stop.wait())
    try:
        await asyncio.wait({working, stopped}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopped.cancel()
        if not working.done():
            working.cancel()
            await asyncio.wait({working})
    if working.cancelled():
        raise _Stopped
    return working.result()


def _days(her_day: HerDay) -> Days | None:
    """Which of her days `her_day` has her in, that turns go by their numbers; None for
    neither."""
    if isinstance(her_day, Period):
        return "period"
    if isinstance(her_day, Premenstrual):
        return "premenstrual"
    return None


_ANSWER_THIS_TURN = """# 이번 턴에 답하기
마지막 사용자 메시지가 프로듀서의 이번 말이다. 먼저 그 뜻에 직접 답하고 필요한 경우에만 덧붙인다.
- 방금 일, 마지막 일, 이유를 묻는다면 대화에서 해당 인물, 발언, 결론을 찾는다. 사용자와 캐릭터를 구분하고 명시적인 최신 정정을 우선한다. 기록으로 답할 수 있으면 바로 답하고, 정보가 부족하면 필요한 것만 묻는다.
- 선택을 요청받으면 선택한 것을 먼저 말한다. 주제가 바뀌었다면 새 주제에 답한다.
- 무엇을 먹었는지 물으면 음식부터 말한다. 근거 없이 가족의 방문이나 함께한 일, 프로듀서의 경험을 지어내지 않는다.
- 짧은 긍정이나 부정은 바로 앞 질문에 대한 답으로 읽는다. 인사를 다시 하거나 이미 확인한 사실을 되묻지 않는다.
- 이전 대사는 사실과 의미를 잇는 데 사용한다. 같은 첫마디, 말버릇과 한숨을 반복하지 않고 캐릭터답게 새로 말한다."""


_KOREAN_SUBTITLES = """\
# 이번 턴 자막
<ja>에는 일본어 대사, <ko>에는 자연스러운 한국어 자막을 쓴다.
예: <ja>おはよう、プロデューサーさん。</ja><ko>좋은 아침이에요, 프로듀서님.</ko>
이전 대사의 자막 태그나 언어를 따르지 않는다. <ko> 안에 한자나 일본어 가나를 쓰지 않는다.
말한 사람과 시간 관계를 유지한다. 캐릭터 설정과 일본어 원문의 말투를 따른다. 반말과 존댓말을 임의로 바꾸지 않는다.
プロデューサー → 프로듀서, プロデューサーさん → 프로듀서님. 별명이나 다른 호칭은 그대로 살린다.
일본어 쉼표와 장음을 기계적으로 옮기지 말고 자연스럽게 띄어 쓴다."""

_SHORT_RESPONSE = re.compile(
    r"(?:응+|웅+|어+|네+|넵|예|그래요?|맞아(?:요)?|아니(?:야|요)?|그럼|좋아(?:요)?|ㅇㅇ|ㄴㄴ)[.!~ㅋㅎ ]*"
)

_FOREIGN_SUBTITLE = re.compile(r"[\u3005\u3040-\u30ff\u31f0-\u31ff\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
_SPOKEN_SOURCE = re.compile(
    r"(?:에게(?:서)?|한테(?:서)?|께)\s*(?:들었|듣고|전해|들은)|에 따르면|"
    r"(?:씨|님)(?:이|가)\s*(?:말해|말씀|알려|전해)"
)
_PET_NAME_INTRO = re.compile(
    r"(?:우리\s*집\s*|우리\s*|내\s*|제\s*)?(?:반려\s*)?"
    r"(?:동물|고양이|강아지|개|토끼|햄스터)(?:의)?\s*이름(?:은|이)\s+"
    r"(?:[‘“'\"「](?P<quoted>[가-힣][가-힣0-9 ]{0,23})[’”'\"」]"
    r"|(?P<plain>[가-힣][가-힣0-9]{0,23}?))"
    r"(?:이야|입니다|이에요|예요|야)?[.,!]?\s*"
    r"(?:기억\s*해\s*(?:줘(?:요)?|주세요)[.!]?)?"
)


def _introduced_pet_name(text: str) -> str | None:
    match = _PET_NAME_INTRO.fullmatch(text)
    if not match:
        return None
    name = (match["quoted"] or match["plain"]).strip()
    return name if name not in {"뭐", "뭘", "누구", "무엇", "어디"} else None


async def _korean_subtitles(
    llm: ChatLLM, segments: Sequence[Segment], text: str, facts: str | None,
) -> list[str]:
    captions = [without_cues(segment.zh) for segment in segments]

    def valid(value: object) -> bool:
        return (
            isinstance(value, str) and bool(value.strip()) and not _FOREIGN_SUBTITLE.search(value)
            and "<" not in value and ">" not in value
            and (not facts or not _SPOKEN_SOURCE.search(value))
        )

    if all(map(valid, captions)):
        return captions
    instructions = (
        "일본어 대사 한 줄을 자연스러운 한국어로 번역하세요. "
        "존댓말과 뜻을 살리고, 사용자 문장에 나온 한국어 이름은 그 표기 그대로 쓰세요. "
        "번역문만 쓰세요. 한자, 가나, 따옴표, 태그, 설명은 쓰지 마세요."
    )
    if facts:
        instructions += (
            " 참고 기억의 한국어 고유명사와 사실을 그대로 쓰세요. "
            "누가 전해 줬다는 말과 출처 이름은 자막에서 빼세요. 앱에서 출처를 표시합니다."
        )
    for index, segment in enumerate(segments):
        if valid(captions[index]):
            continue
        prompt = [
            ChatMessage("system", instructions),
            ChatMessage("user", json.dumps({
                "번역할 대사": segment.ja, "사용자 문장": text, "참고 기억": facts,
            }, ensure_ascii=False)),
        ]
        try:
            async with asyncio.timeout(15):
                answer = without_cues("".join([
                    chunk async for chunk in llm.stream(prompt) if isinstance(chunk, str)
                ]))
            if valid(answer) and re.search(r"[가-힣]", answer):
                captions[index] = answer
                continue
        except (TimeoutError, LLMError):
            log.warning("repairing Korean subtitles failed", exc_info=True)
        captions[index] = "한국어 자막을 표시할 수 없어요."
    return captions


def _uses_korean_subtitles(text: str, history: Sequence[Message]) -> bool:
    """Keep subtitles in Korean regardless of the language used in the chat."""
    return True


_PROMISED_A_PHOTO = re.compile(
    "这就发|发出了|发给你|发过去了|拒绝不了|拿你没办法|就这一次|就一张|稍等|等一下"
    "|只是最后一张|最后一张了|只看一小会"
    "|拍了|拍了哦|拍好了|拍完|用定时|定时拍|要不要看"
    "|送りました|送るね|送るよ|見せてあげる|見せたげる|仕方ない|しょうがない"
    "|これで最後|最後だよ|撮った|撮るね|撮るよ|タイマー",
)
"""What her last reply says when she has agreed to send him a photo (`.scratch/nsfw/`).

Read from her words rather than asked of the judge model, as a second question on every turn
with a photo to give would cost a call each time; what it misses is caught by `photo`'s own
question on the user's side. A photo she promised and then could not send left her saying
「真的是最后一张了哦」 with nothing attached, which is what the testing found.

「甘奈拍了哦」 and 「用定时」 were missed at first: she described taking it and still wrote no
tag, so the promise has to be read from how she says she took it, not only from how she says
she will send it."""

_REFUSED_A_PHOTO = re.compile(
    "下次再说|明天再说|照片明天|不给|不行|不要|やめ|だめ|無理|また今度|お断り"
    "|見せない|送らない",
)
"""What her last reply says when she has put it off instead, so that a promise in the turn
before it is not read as one now. Kept narrow on purpose: 「就这一次」 holds 次 and is a
promise, while 「下次再说」 holds 次 and is not."""

_UNDRESSED_IN_WORDS = re.compile(
    "全都脱|全脱|脱掉|脱了|脱下来|脱いじゃ|脱ぎ|脱$|就脱|脱给你|脱给|裸にな|真っ裸|素っ裸|裸で"
    "|何も着てない|什么都没穿|没穿"
    "|能遮的.*没有|能穿的.*没有|没有能脱|没得脱|已经不剩|什么也没有了|全都光了|全部脱"
    "|着けるものが|もう何も",
)


def _promised_a_photo(messages: list[Message]) -> bool:
    """Whether her latest reply agreed to send him a photo: said it would, and did not put it
    off in the same breath."""
    hers = [m for m in messages if m.role == "character"]
    if not hers:
        return False
    said = hers[-1].text or ""
    said += hers[-1].ja or ""
    said += hers[-1].zh or ""
    if not said.strip():
        return False
    if _REFUSED_A_PHOTO.search(said):
        return False
    return bool(_PROMISED_A_PHOTO.search(said))


def _bare_in_words(messages: list[Message]) -> bool:
    """Whether her latest reply said she was, or would be, undressed for the photo."""
    hers = [m for m in messages if m.role == "character"]
    if not hers:
        return False
    said = "".join(part for part in (hers[-1].text, hers[-1].ja, hers[-1].zh) if part)
    return bool(said and _UNDRESSED_IN_WORDS.search(said))


_ASKED_TO_ASK = re.compile(
    "有点过分|有些过分|过分的要求|过分的请求|提个过分|過分な|過ぎるお願い|過ぎたお願い"
    "|わがままを|一个请求|提个请求|お願いがある|頼みがある|要求を|要求が",
)
"""What he says when he asks to be allowed to ask for something past the usual.

A pattern, but only to find the turn he asked in: whether she let him is the judge's to say
(`photo_judge.ALLOW_QUESTION`)."""


def _when_he_asked(messages: list[Message]) -> tuple[str, str | None]:
    """His asking, and her answer to it, from the turns just before this one.

    He asks, she answers, and only then does he name the picture — so the asking is a turn or
    two back, and hers is the reply it got. None for her answer where she has not answered,
    or where what she answered came after he had already named what he wanted."""
    recent = messages[-6:]
    for index in range(len(recent) - 1, -1, -1):
        message = recent[index]
        if message.role != "user" or not _ASKED_TO_ASK.search(message.text or ""):
            continue
        for later in recent[index + 1:]:
            if later.role == "user":
                break  # he named it before she answered: not a yes to the asking
            said = "".join(part for part in (later.text, later.ja, later.zh) if part)
            if said.strip():
                return message.text or "", said
        return message.text or "", None
    return "", None


async def _allowed_to_order(
    judge: AffinityJudge,
    character: Character,
    her_reply: str,
    his_asking: str,
) -> bool:
    """Whether she let him ask: her answer to his asking, read by the judge model.

    A model in place of a pattern because what she lets him with is a meaning: 「先听听看吧」
    let him, and 「不调好不行」 inside a yes is not a refusal. Read once, only on turns that
    could carry the picture he named, and only at her highest affinity."""
    try:
        return await judge.allows(character, his_asking, her_reply)
    except Exception:
        log.warning("reading whether she let him ask failed", exc_info=True)
        return False


async def _judged(
    judge: AffinityJudge,
    character: Character,
    history: list[Message],
    text: str,
    affinity: bool,
    photo: bool,
    days: Days | None,
    nsfw: bool = False,
) -> tuple[Judged | None, bool]:
    """Asked about `affinity`, what saying `text` does to her affinity (None if not, or if it
    cannot be told), in her `days` if she is in them and `nsfw` where the intimate tier opens
    a scene; asked about `photo`, whether it asks her for one (no if not, or if it cannot be
    told)."""
    try:
        return await judge.judge(character, history, text, affinity, photo, days, nsfw)
    except JudgeError:
        log.warning("judging apart failed; affinity stays as it is, and no photo", exc_info=True)
        return None, False


@dataclass(frozen=True)
class _BeforeAsking:
    """What a turn, or her reaching out, reads from the database before she is asked:
    whether she has ended the conversation, her character, the conversation's record, when
    the user and she were last in touch (None in a call, where she knows they are talking),
    her affinity as it begins, what it may send for a photo (None for a reach-out), and the
    producer profile; and when they were last in touch apart, as the weather has it
    (`her_weather`): in a call, before it connected (None if never); and the letters she
    wrote the user last, the earliest first (`letter_prompt.read_earlier`)."""

    ended: bool
    character: Character
    record: list[Recorded]
    last_contact: datetime | None
    affinity: Status | None
    eligibility: Eligibility | None
    profile: ProducerProfile
    last_apart: datetime | None = None
    letters: Sequence[Earlier] = ()


@dataclass
class _Photo:
    """The photo a turn sends, on the user's `own` image generation if the turn brings it:
    once it begins one, its id and the tag she wrote for it, and whether her reply has been
    handed in to be recorded with it: from then on, recording it tells the photos what
    became of it (`ConversationEngine._keep`)."""

    own: ImageSettings | None = None
    id: str | None = None
    tag: str = ""
    handed_in: bool = False


def latest_turns(messages: list[Message], turns: int | None) -> list[Message]:
    """The messages from the `turns`th last user message on (from the first if None), so
    what the chat model reads always opens with the user."""
    starts = [i for i, m in enumerate(messages) if m.role == "user"]
    kept = starts if turns is None else starts[-turns:]
    return messages[kept[0]:] if kept else []


def chat_history(messages: list[Message], turns: int | None) -> list[Message]:
    """The latest turns of `messages` the chat model reads: at least `turns` (all if None),
    cut back to that many each time they reach half as many again, rather than one at a
    time, so what it reads opens the same way from turn to turn in between."""
    total = sum(m.role == "user" for m in messages)
    if turns is None or total <= turns:
        return latest_turns(messages, None)
    step = max(1, turns // 2)
    return latest_turns(messages, total - step * ((total - turns) // step))


RESPOND_TO_GIFTS = (
    "(프로듀서의 말에 먼저 답한 뒤, 알맞은 때에 받은 선물에 대해 당신다운 방식으로 한 번 반응하세요.)"
)
"""Told her after the gifts she has not replied since, once however many there are."""

WARMED = "요 며칠 몸이 불편했는데 따뜻한 선물을 받고 마음이 따뜻해졌습니다."
"""Told her of a warm gift given in her period or the days before it (GLOSSARY.md「周期」)."""


def _narration(
    event: ConversationEvent, gift_catalog: Mapping[str, Gift], her_days: HerDays,
    timezone: str,
) -> str:
    """What she is told of `event`, as it was: of a warm gift, whether `her_days` had her in
    her days as it was given, the producer in `timezone`, as that is kept nowhere."""
    if event.kind == "hung_up":
        return "(당신이 프로듀서와의 통화를 끊었습니다.)"
    if event.kind == "ended":  # only read by a turn it will reject
        return "(당신이 프로듀서와의 대화를 마쳤습니다.)"
    assert event.gift_id is not None
    gift = gift_catalog[event.gift_id]
    liked = " 당신이 좋아하는 물건입니다." if event.liked else ""
    given_at = datetime.fromisoformat(event.created_at)
    warmed = f" {WARMED}" if gift.warm and her_days(given_at, timezone) is not None else ""
    return f"(프로듀서에게 받은 선물: {gift.name}.{liked}{warmed})"


def _reached_out(reach_out: ReachOut, timezone: str) -> str:
    """What she is told of her `reach_out`, the producer in `timezone`: when, then her words
    as her replies are written in her prompt."""
    at = datetime.fromisoformat(reach_out.created_at).astimezone(ZoneInfo(timezone))
    said = format_reply(reach_out.segments)
    return f"({at.month}월 {at.day}일 {at:%H:%M}에 당신이 프로듀서에게 먼저 말을 걸었습니다.){said}"


def _narration_line(
    entry: ConversationEvent | ReachOut, gift_catalog: Mapping[str, Gift], her_days: HerDays,
    timezone: str,
) -> str:
    """The line of narration telling her of `entry`, the producer in `timezone`, `her_days`
    telling where she was."""
    if isinstance(entry, ReachOut):
        return f"{_reached_out(entry, timezone)}\n"
    return f"{_narration(entry, gift_catalog, her_days, timezone)}\n"


def narrations(
    record: Sequence[Recorded], gift_catalog: Mapping[str, Gift], timezone: str,
    her_days: HerDays,
) -> dict[int | None, str]:
    """The narration of the events and reach-outs in `record`, by the id of the user message
    each comes before, None for those after them all: one line for each she is told of
    (`told_her`), then, if she has neither replied nor reached out since a
    gift, `RESPOND_TO_GIFTS`. The producer is in `timezone`; `her_days` tells where she was
    as each gift was given."""
    lines: list[str] = []
    told: dict[int | None, str] = {}
    unanswered = False
    for entry in record:
        if not told_her(entry):
            continue
        if not isinstance(entry, Message):
            lines.append(_narration_line(entry, gift_catalog, her_days, timezone))
            if isinstance(entry, ReachOut):
                unanswered = False  # reaching out, she has responded to the gifts before
            else:
                unanswered = unanswered or entry.kind == "gift"
        elif entry.role == "character":
            unanswered = False
        elif lines:
            told[entry.id], lines = "".join(lines), []
    if unanswered:
        lines.append(f"{RESPOND_TO_GIFTS}\n")
    if lines:
        told[None] = "".join(lines)
    return told


_REACH_OUT_RULES = """# 먼저 말 걸기
지금 프로듀서와 대화하고 있지 않습니다. 먼저 한두 마디를 보내고 싶습니다.
- 지난번 대화나 프로듀서의 최근 근황, 이번 주에 잡힌 당신의 일정을 차례로 살펴보고 화제를 고르세요. {moments}적당한 것이 없다면 지금 시간이나 프로듀서의 생일을 참고하세요.
- 다른 사람의 생일, 공휴일, 예전의 오늘 있었던 공연을 먼저 말을 거는 이유로 삼지 마세요. 유닛 동료의 생일은 가볍게 언급해도 됩니다.
- 「좋은 아침이에요」, 「있어요?」, 「보고 싶어요」 같은 인사말에서 그치지 말고 구체적으로 하고 싶은 이야기를 꺼내세요.
- 한두 문단만 쓰세요. 최근에 먼저 말을 걸었을 때의 첫마디나 화제는 반복하지 마세요.
- 자신의 일은 일정에 있는 것을 우선 말하세요. 일정에 없다면 연습이나 촬영, 사무소 일처럼 평범한 일이나 세계관에 나오는 예정 공연과 신곡을 참고하세요. 지난 일은 현재 연도를 확인하고 회상으로만 말하세요. 구체적인 사건이나 다른 아이돌이 한 일을 지어내지 마세요.
- 사진을 보내지 말고, 사진을 보내거나 전화를 걸겠다는 말도 하지 마세요.
- 상대가 이어서 답하기 쉽게 쓰되, 마지막을 꼭 질문으로 끝낼 필요는 없습니다."""

REACH_OUT_RULES = _REACH_OUT_RULES.format(moments="")
"""How she is to reach out (GLOSSARY.md「搭话」), told her last in what changes from turn to turn,
where what retrieval finds would be."""

REACH_OUT_RULES_WITH_MOMENTS = _REACH_OUT_RULES.format(
    moments="최근에 올린 피드 게시물도 소재로 삼을 수 있습니다. "
)
"""How she is to reach out with her latest moments to tell (`recent_moments`), as she may
reach out about them too."""

WANTS_TO_REACH_OUT = "(프로듀서에게 먼저 말을 걸고 싶습니다.)"
"""Where the user's words would be as she reaches out, after the events since the last turn:
so every protocol takes the prompt, ending with the user, as narration does."""


def _moments_told(
    known: KnownNow, now: datetime, timezone: str, affinity: Status | None
) -> list[str]:
    """The section telling her of her latest moments `known` (`recent_moments`), if any, at
    `now`, the producer in `timezone`, she as `affinity` has her."""
    section = moments_section(known.moments, now, timezone, affinity and affinity.tier)
    return [section] if section else []


def _letters_told(letters: Sequence[Earlier]) -> list[str]:
    """The section telling her of the letters she wrote the producer (`letters_section`), if
    any."""
    section = letters_section(letters)
    return [section] if section else []


def _since_last_turn(
    record: Sequence[Recorded], gift_catalog: Mapping[str, Gift], timezone: str,
    her_days: HerDays,
) -> str:
    """The narration of the events and reach-outs after the last turn, one line for each she
    is told of, the producer in `timezone`, `her_days` telling where she was."""
    lines: list[str] = []
    for entry in record:
        if isinstance(entry, Message):
            lines = []
        elif told_her(entry):
            lines.append(_narration_line(entry, gift_catalog, her_days, timezone))
    return "".join(lines)


def _answering(record: Sequence[Recorded]) -> list[Message]:
    """Her reach-outs after the last turn, which the user now answers, as those reading only
    the messages read them: as her replies, the latest last."""
    said: list[Message] = []
    for entry in record:
        if isinstance(entry, Message):
            said = []
        elif isinstance(entry, ReachOut):
            said.append(entry.as_reply())
    return said


class ConversationEngine:
    def __init__(
        self,
        db: Database,
        store: Store,
        characters: dict[str, Character],
        gift_catalog: Mapping[str, Gift],
        memory: Memories,
        titles: Titles,
        clock: Clock,
        her_now: HerNow,
        retrieval: Retrieval | None = None,
        history_turns: Callable[[], int | None] = lambda: None,
        world: World | None = None,
        affinities: Affinities | None = None,
        affinity_judge: AffinityJudge | None = None,
        photos: Photos | None = None,
        happenings: Happenings | None = None,
        promises: Promises | None = None,
        scheduler: BackgroundScheduler | None = None,
    ) -> None:
        """Without `retrieval`, turns carry no story or character facts and find no
        memories. Each turn reads only the conversation's latest turns, as many as
        `history_turns` says as it begins, or all of them if None; the chat model reads
        at least as many (`chat_history`). Without `world`, turns
        carry no world setting. Without `affinities`, turns change no affinity; with them,
        retrieval's judge judges what turns do to it, or without retrieval
        `affinity_judge`, which judges whether turns ask for a photo too. Without `photos`,
        or without the judge model, no turn has a photo. Each turn recorded is told to
        `happenings`, if any. What she knows of now, in turns and reaching out alike,
        `her_now` gives; where her cycle has her it reads too, for what she is judged by
        and told of gifts."""
        self._db = db
        self._store = store
        self._characters = characters
        self._gift_catalog = gift_catalog
        self._clock = clock
        self._retrieval = retrieval
        self._memory = memory
        self._titles = titles
        self._history_turns = history_turns
        self._world = world
        self._affinities = affinities
        self._affinity_judge = affinity_judge
        self._photos = photos
        self._happenings = happenings
        self._promises = promises
        self._scheduler = scheduler
        self._her_now = her_now
        self._ended_listeners: list[Callable[[str, EndsFor], None]] = []
        self._cooled_listeners: list[Callable[[str, str, datetime], None]] = []

    def on_ended(self, listener: Callable[[str, EndsFor], None]) -> None:
        """Have `listener` told the conversation's id, and why, as she ends one, once it is
        recorded."""
        self._ended_listeners.append(listener)

    def on_cooled(self, listener: Callable[[str, str, datetime], None]) -> None:
        """Have `listener` told the user, the character and when it ends as a turn begins a
        cooldown, once it is recorded, in the task that took the turn."""
        self._cooled_listeners.append(listener)

    async def turn(
        self,
        conversation: Conversation,
        text: str,
        llms: TurnLLMs,
        device_timezone: str | None = None,
        stop: asyncio.Event | None = None,
        in_call: InCall | None = None,
        voiced_by: FishAudioModel | None = None,
        own_image: ImageSettings | None = None,
    ) -> AsyncGenerator[TurnEvent, None]:
        """Take one turn on `llms`, `in_call` if it is taken in one, its reply voiced with
        `voiced_by` (for a text turn's, the model it would be read aloud with, GLOSSARY.md
        「朗读」; None if none), which has her write delivery cues as it reads them, her photo
        on the user's `own_image` generation if it brings it. `device_timezone` is the time
        zone the user's device reports, used unless the producer profile sets one. Once
        `stop` is set, the turn goes no further and is recorded with the segments complete by
        then."""
        text = text.strip()
        yield UserSaid(text)
        if not text or len(text) > MAX_INPUT_LENGTH:
            yield TurnRejected(TOO_LONG if text else BLANK)
            return
        photo = _Photo(own_image)
        # A text turn is under way, so that she does not reach out meanwhile; a call is, as
        # long as it lasts.
        taking = self._store.taking_turn(conversation.id) if in_call is None else nullcontext()
        foreground = self._scheduler.foreground() if self._scheduler else nullcontext()
        tracing = inference_trace.turn(
            conversation.id, conversation.character_id, scheduler_enabled=self._scheduler is not None,
        )
        try:
            with taking, foreground, tracing:
                if in_call is None and self._promises is not None:
                    reply = await self._promises.answer(conversation, text, device_timezone)
                    if reply is not None:
                        yield TurnDone(reply)
                        return
                async for event in self._reply(
                    conversation, text, llms, device_timezone, stop, in_call, voiced_by, photo
                ):
                    if isinstance(event, SegmentDelta):
                        inference_trace.first_body()
                    yield event
        except ConversationEnded:
            yield TurnRejected(ENDED)
        except OwnKeyFailed as e:  # theirs to fix, so they are told what went wrong
            log.warning("turn failed on the user's own key in conversation %s: %s",
                        conversation.id, e.service)
            yield TurnFailed(e.message)
        except Exception:  # the turn has started; report instead of dropping it
            log.exception("turn failed in conversation %s", conversation.id)
            yield TurnFailed(FAILED)
        finally:
            if photo.id is not None and not photo.handed_in and self._photos is not None:
                self._photos.dropped(photo.id)

    async def _reply(
        self,
        conversation: Conversation,
        text: str,
        llms: TurnLLMs,
        device_timezone: str | None,
        stop: asyncio.Event | None,
        in_call: InCall | None,
        voiced_by: FishAudioModel | None,
        photo: _Photo,
    ) -> AsyncIterator[TurnEvent]:
        # The database is read and written on threads all through the turn: waiting on it
        # on the event loop would keep everyone's calls on it from going on meanwhile.
        occasion: Occasion = "typing" if in_call is None else "in_call"
        # Before her affinity is read, so that it is read with her jobs done counted.
        known = await self._her_now.read(
            conversation.user_id, conversation.character_id, device_timezone, occasion
        )
        read = await self._db.read(
            self._before_turn, conversation, in_call, photo.own, self._affinity_on
        )
        if read.ended:
            yield TurnRejected(ENDED)
            return
        character, record, last_contact, affinity, eligibility, profile = (
            read.character, read.record, read.last_contact, read.affinity, read.eligibility,
            read.profile,
        )
        # Fetched as she is retrieved for, and waited on only then.
        weather = asyncio.ensure_future(self._her_now.weather(
            occasion, profile.city, self._clock(), read.last_apart
        ))
        # Said after reading the record, so an event this turn's prompt does not tell of
        # comes before the turn, and is told of with its words from the next turn on.
        said_at = timestamp()
        messages = [entry for entry in record if isinstance(entry, Message)]
        turns = self._history_turns()
        # What all but the chat model read: her reach-outs the user answers her latest words.
        history = [*latest_turns(messages, turns), *_answering(record)]
        timezone = effective_timezone(profile, device_timezone)
        # Before she is judged, as where she is has her judged by these days' numbers; the
        # same for her being unwell. What she is told of now has her where she is as the
        # prompt is laid out, a day off only should midnight fall in between.
        her_days = known.her_days
        her_day = her_days(self._clock(), timezone)
        days = _days(her_day)
        judging = affinity is not None and not affinity.cooling
        # The intimate tier's question only where a scene opens there (`affinity.nsfw_open`),
        # so that every other turn is judged as it always was.
        nsfw = affinity is not None and nsfw_open(affinity.tier, affinity.cooling)
        asking_photo = eligibility is not None
        judged_apart = None
        if (judging or asking_photo) and self._retrieval is None and self._affinity_judge:
            judged_apart = asyncio.ensure_future(_judged(
                self._affinity_judge, character, history, text, judging, asking_photo, days, nsfw
            ))
        # Whether she let him ask for something past the usual, at her highest affinity: read
        # by the judge model, as the words she lets him with are a meaning and not a phrase
        # (`photo_judge.ALLOW_QUESTION`).
        #
        # Asked about the turn he actually asks in — 「还有个很过分的请求，可以吗」, not the one
        # that names the picture. Her yes comes one turn later than his asking, and the picture
        # he names comes one turn after that, so the asking is looked for in the turns just
        # before this one, and the answer in hers (`_when_he_asked`).
        asked_at, her_reply = _when_he_asked(messages)
        ordering = (
            affinity is not None
            and affinity.value >= HIGHEST
            and self._affinity_judge is not None
            and her_reply is not None
        )
        allowed_order = asyncio.ensure_future(
            _allowed_to_order(self._affinity_judge, character, her_reply, asked_at)
        ) if ordering else None
        try:
            memory = await self._memory.begin(
                conversation, timezone, llms.background, llms.hold_background
            )
            retrieved = (
                await self._retrieval.retrieve(
                    character, history, text, memory, judging, asking_photo, days, nsfw
                )
                if self._retrieval
                else Retrieved(None)
            )
            judged, asked_photo = (
                await judged_apart if judged_apart is not None
                else (retrieved.judged, retrieved.photo)
            )
            known_weather = await weather
        finally:
            if judged_apart is not None and not judged_apart.done():
                judged_apart.cancel()
            if not weather.done():
                weather.cancel()
        now = self._clock()
        cools = await self._cools(conversation, judged)
        if in_call is not None:
            out_of_line_before, hurt_before = in_call.out_of_line, in_call.hurts
        else:
            # As many as are weighed, so that whether she warns is told against the latest
            # before this one; out of line is counted in the latest with this one among them.
            earlier = await self._store.typed_turns(conversation.id, FED_UP_TURNS)
            out_of_line_before = sum(t.out_of_line for t in earlier[-(FED_UP_TURNS - 1):])
            hurt_before = [t.hurt for t in earlier]
        ending = ends(judged, cools, out_of_line_before, hurt_before)
        way: Parting = "hangs_up" if in_call is not None else "parts"
        # Whether the latest turns took a scene past what the tier that opens one stops at:
        # for a turn back either way, so that the turn right after it is still in its wake,
        # and read even where this turn is not itself one — a photo asked for afterwards is
        # the scene's, and told so (`photos.photo_turn(after=...)`).
        scene_before = await self._store.lately_beyond(conversation.id, 2 * FED_UP_TURNS)
        affinity_lines = (
            affinity_prompt(
                affinity.tier,
                judged,
                way if ending or cools else None,
                way if warns(judged, cools, out_of_line_before, hurt_before) else None,
                scene_before,
                in_call is not None,
            )
            if affinity is not None
            else []
        )
        world_prompt = None
        work_prompt = ""
        if self._world:
            today = local_date(now, timezone)
            if in_call is not None:
                world_prompt = self._world.prompt(character.name, today)
            else:
                world_prompt = self._world.setting_prompt(character.name)
                # Keep the long catalog after the reusable history, even on work turns.
                recent = "\n".join(
                    m.text or m.zh or m.ja or "" for m in history[-4:]
                )
                if retrieved.prompt or retrieved.recalled or self._world.mentions_work(
                    character.name, f"{recent}\n{text}"
                ):
                    work_prompt = self._world.work_prompt(character.name, today)
        photo_asked = (
            photo_turn(
                asked_photo, affinity and affinity.tier, eligibility,
                promised=_promised_a_photo(messages),
                bare=_bare_in_words(messages),
                after=scene_before,
                ordered=await allowed_order if allowed_order is not None else False,
            )
            if eligibility is not None else None
        )
        about_photo = CANNOT_SEND if eligibility is None else photo_asked and photo_asked.prompt
        local_recall = await memory.local_prompt(history, text)
        korean_text = _uses_korean_subtitles(text, history)
        introduced_name = _introduced_pet_name(text) if korean_text and in_call is None else None
        local_facts = local_recall.prompt if local_recall else None
        recent = chat_history(messages, turns)
        if (trace := inference_trace.current()) is not None:
            trace.history_trimmed = len(recent) < len(latest_turns(messages, None))
        prompt = self._prompt(
            character, world_prompt, producer_prompt(profile),
            recent,
            narrations(record, self._gift_catalog, timezone, her_days),
            [
                self._now_section(
                    known, occasion, now, timezone, profile, last_contact, affinity_lines,
                    known_weather,
                ),
                *_moments_told(known, now, timezone, affinity),
                *_letters_told(read.letters),
                *([about_photo] if about_photo else []),
            ],
            [
                *([work_prompt] if work_prompt else []),
                *[p for p in (retrieved.memories_prompt, retrieved.prompt) if p],
                _ANSWER_THIS_TURN,
            ],
            text, voiced_by, in_call=in_call is not None,
            local_facts=local_facts,
        )
        if introduced_name:
            prompt[-1] = replace(
                prompt[-1],
                content=(
                    f"{prompt[-1].content}\n"
                    f"첫 <ja>와 첫 <ko>에 방금 알려 준 이름 ‘{introduced_name}’을 "
                    "한글 원문 그대로 한 번만 적는다. 이름을 가나로 옮기거나 비슷한 이름으로 바꾸지 않는다."
                ),
            )

        # Offered on every turn, so that what goes before the history (the tools, with
        # many services) opens every turn's prompt alike, for the service to cache it.
        tools: list[Tool] = [RECALL_STORY_TOOL] if self._retrieval else []
        parser = ReplyParser()

        async def call_events(event):
            if isinstance(event, SegmentDelta) and event.lang == "zh":
                return []
            if isinstance(event, SegmentComplete):
                segment = parser.segments[event.segment]
                [segment.zh] = await _unless_stopped(
                    stop, _korean_subtitles, llms.background, [segment], text, None
                )
                return [SegmentDelta(event.segment, "zh", segment.zh), event]
            return [event]

        try:
            for step in range(MAX_TOOL_ROUNDS + 1):
                # The last round offers the same tools, as some models drop what they thought
                # once the tools change, but forbids calling them; so does a turn that
                # already recalled an episode, its one round its last.
                forbidden = step == MAX_TOOL_ROUNDS or retrieved.recalled
                said = ""
                calls: list[ToolCall] = []
                reasoning: list[Reasoning] = []
                stream = llms.chat.stream(prompt, tools, forbid_calls=forbidden)
                try:
                    while (item := await _unless_stopped(stop, anext, stream, None)) is not None:
                        if isinstance(item, ToolCall):
                            calls.append(item)
                            continue
                        if isinstance(item, Reasoning):
                            reasoning.append(item)
                            continue
                        said += item
                        for event in parser.feed(item):
                            if isinstance(event, PhotoTagged):
                                if photo_asked and photo_asked.keeps_tag:
                                    yield self._begin_photo(
                                        character, event.tag, conversation.user_id, photo,
                                        affinity and affinity.tier,
                                    )
                                continue
                            if in_call is not None and korean_text:
                                for checked in await call_events(event):
                                    yield checked
                                continue
                            if not introduced_name and not (
                                korean_text and isinstance(event, SegmentDelta) and event.lang == "zh"
                            ):
                                yield event
                finally:
                    if (close := getattr(stream, "aclose", None)) is not None:
                        await close()  # a stream left part-way lets go of its connection
                for event in parser.finish():
                    if in_call is not None and korean_text and not isinstance(event, PhotoTagged):
                        for checked in await call_events(event):
                            yield checked
                        continue
                    if not introduced_name and not isinstance(event, PhotoTagged) and not (
                        korean_text and isinstance(event, SegmentDelta) and event.lang == "zh"
                    ):
                        yield event
                # A call to a tool not offered, or made when forbidden, goes unanswered.
                if not calls or not tools or forbidden:
                    break
                prompt = [
                    *prompt,
                    ChatMessage("assistant", said, tuple(calls), reasoning=tuple(reasoning)),
                ]
                last_round = step + 1 == MAX_TOOL_ROUNDS
                for call in calls:
                    result = await _unless_stopped(stop, self._call_tool, character, call)
                    if last_round:
                        result = f"{result}\n\n{LAST_ROUND_NOTE}"
                    prompt.append(ChatMessage("tool", result, tool_call_id=call.id))
        except _Stopped:
            pass

        if not parser.complete:
            raise EmptyReply("대화 모델이 빈 응답을 반환했어요.")
        segments = parser.complete
        if korean_text and in_call is None:
            subtitles = await _korean_subtitles(llms.background, segments, text, local_facts)
            if introduced_name and (
                introduced_name not in segments[0].ja or not is_japanese(segments[0].ja)
                or introduced_name not in subtitles[0]
            ):
                segments = [Segment(f"「{introduced_name}」という名前なんですね。")]
                subtitles = [f"이름은 ‘{introduced_name}’군요."]
            if local_recall and local_recall.sources:
                subtitles[0] = f"기억 출처: {', '.join(local_recall.sources)}. {subtitles[0]}"
            for index, (segment, subtitle) in enumerate(zip(segments, subtitles, strict=True)):
                segment.zh = subtitle
                if introduced_name:
                    yield SegmentDelta(index, "ja", without_cues(segment.ja))
                yield SegmentDelta(index, "zh", subtitle)
                if introduced_name:
                    yield SegmentComplete(index)
        typed = (
            None if in_call is not None
            else Typed(
                hurt(judged),
                judged is not None and judged.out_of_line,
                judged is not None and judged.beyond,
            )
        )
        ends_conversation = typed is not None and ending is not None
        # Once handed in, the turn is recorded whatever becomes of it, and what comes of that
        # is told all the same, should the turn be cancelled meanwhile, the user gone, say:
        # in a task of its own, which carries this one's context, so that a call taking the
        # turn is told it is the one.
        photo.handed_in = True
        keep = self._keep(
            conversation, text, said_at, segments, judged, affinity, typed,
            ends_conversation, photo, her_day,
        )

        def queue_background(reply: Message) -> None:
            memory.write_down(history, text, reply, retrieved.query_vector)
            turn = sum(m.role == "user" for m in messages) + 1
            self._titles.after_turn(conversation, turn, llms.background, llms.hold_background)

        if self._scheduler is not None:
            release = llms.hold_background()

            async def keep_and_queue():
                try:
                    result = await keep
                    queue_background(result[0])
                    return result
                finally:
                    release()

            keeping = self._scheduler.start_handoff(keep_and_queue())
        else:
            keeping = asyncio.create_task(keep)
        try:
            reply, affinity, rewarded, unwell = await asyncio.shield(keeping)
        except ConversationEnded:  # elsewhere, as the turn was under way
            yield TurnRejected(ENDED)
            return
        if self._scheduler is None:
            queue_background(reply)
        ended = await self._store.ended(conversation.id) if ends_conversation else None
        if ended is not None and ending is not None:
            for listener in self._ended_listeners:
                listener(conversation.id, ending)
        if judged is not None and self._affinities is not None:
            yield TurnJudged(
                judged,
                reply.affinity is not None and reply.affinity.cooldown,
                ending if ends_conversation else None,
            )
        if in_call is not None:
            yield CallTurnRecorded(
                judged is not None and judged.out_of_line,
                ending,
                affinity and affinity.cooldown_until,
                hurt(judged),
            )
        if photo_asked and photo_asked.used_up_until is not None:
            yield PhotosUsedUp(photo_asked.used_up_until.isoformat())
        yield TurnDone(
            reply.without_cues(), affinity and affinity.shown(), ended and ended.shown(), rewarded,
            unwell and unwell.shown(),
        )

    async def reach_out(
        self, conversation: Conversation, llm: ChatLLM, voiced_by: FishAudioModel | None = None
    ) -> list[Segment]:
        """What she says first in `conversation`, the user not talking to her (GLOSSARY.md
        「搭话」), on `llm`: its segments, as the model wrote them, delivery cues and all, as
        `voiced_by` reads them, the model it would be read aloud with (None if none). Her
        prompt is laid out as a text turn's (ADR-0020), and opens as the next one's will, but
        for what changes from turn to turn: she is told what time it is and that they are not
        talking and when they last were, how she speaks in her tier, her latest moments, if any
        (`recent_moments`), the letters she wrote them last, if any, the memories she reaches
        out with (`Memories.for_reaching_out`), and how to reach out, about her moments too if
        told of any; then, where the user's words would be, the events and her reach-outs
        since the last turn and that she wants to say something first. Nothing else is retrieved, no tool offered, nothing judged.
        Raises EmptyReply if the model says nothing she could say, and whatever the model
        raises."""
        known = await self._her_now.read(
            conversation.user_id, conversation.character_id, None, "apart"
        )
        read = await self._db.read(self._before_reaching_out, conversation, self._affinity_on)
        character, record, affinity, last_contact, profile = (
            read.character, read.record, read.affinity, read.last_contact, read.profile
        )
        messages = [entry for entry in record if isinstance(entry, Message)]
        timezone = effective_timezone(profile, None)
        now = self._clock()
        known_weather = await self._her_now.weather("apart", profile.city, now, last_contact)
        world_prompt = (
            self._world.prompt(character.name, local_date(now, timezone)) if self._world else None
        )
        her_days = known.her_days
        told = narrations(record, self._gift_catalog, timezone, her_days)
        told[None] = _since_last_turn(record, self._gift_catalog, timezone, her_days)
        memories = await self._memory.for_reaching_out(
            conversation, timezone, last_turn_query(messages)
        )
        moments = _moments_told(known, now, timezone, affinity)
        prompt = self._prompt(
            character, world_prompt, producer_prompt(profile),
            chat_history(messages, self._history_turns()), told,
            [
                self._now_section(
                    known, "apart", now, timezone, profile, last_contact, tier_prompt(affinity),
                    known_weather,
                ),
                *moments,
                *_letters_told(read.letters),
            ],
            [
                *([memories] if memories else []),
                REACH_OUT_RULES_WITH_MOMENTS if moments else REACH_OUT_RULES,
            ],
            WANTS_TO_REACH_OUT, voiced_by,
        )
        parser = ReplyParser()
        stream = llm.stream(prompt)
        try:
            async for item in stream:
                if isinstance(item, str):
                    parser.feed(item)  # a photo tag is dropped: she sends none
        finally:
            if (close := getattr(stream, "aclose", None)) is not None:
                await close()
        parser.finish()
        if not parser.complete:
            raise EmptyReply("대화 모델이 빈 응답을 반환했어요.")
        return parser.complete

    def _before_turn(
        self,
        db: sqlite3.Connection,
        conversation: Conversation,
        in_call: InCall | None,
        own_image: ImageSettings | None,
        affinity_on: bool,
    ) -> _BeforeAsking:
        """What a turn of `conversation` reads before it is asked, through `db`, all in one
        read: `in_call` if it is taken in one, bringing the user's `own_image` generation if
        any, her affinity if `affinity_on`."""
        return self._read_before_asking(
            db, conversation, in_call=in_call is not None, own_image=own_image,
            sends_photo=True, affinity_on=affinity_on,
            connected_at=in_call.connected_at if in_call is not None else None,
        )

    def _before_reaching_out(
        self, db: sqlite3.Connection, conversation: Conversation, affinity_on: bool
    ) -> _BeforeAsking:
        """What her reaching out in `conversation` reads before she is asked, through `db`,
        as a typed turn would, all in one read; she sends no photo."""
        return self._read_before_asking(
            db, conversation, in_call=False, own_image=None, sends_photo=False,
            affinity_on=affinity_on,
        )

    def _read_before_asking(
        self,
        db: sqlite3.Connection,
        conversation: Conversation,
        *,
        in_call: bool,
        own_image: ImageSettings | None,
        sends_photo: bool,
        affinity_on: bool,
        connected_at: datetime | None = None,
    ) -> _BeforeAsking:
        """What a turn or a reach-out in `conversation` reads before she is asked, through
        `db`: what it may send for a photo only if it `sends_photo`, her affinity only if
        `affinity_on`, as told on the event loop as it was handed in; in a call that
        `connected_at` then, when they were last in touch before it."""
        character = self._characters[conversation.character_id]
        user_id, character_id = conversation.user_id, conversation.character_id
        last_contact = None if in_call else read_last_contact(db, user_id, character_id)
        last_apart = (
            read_last_contact(db, user_id, character_id, before=connected_at)
            if in_call and connected_at is not None else last_contact
        )
        return _BeforeAsking(
            read_ended(db, conversation.id) is not None,
            character,
            read_record(db, conversation.id),
            last_contact,
            self._affinity(db, conversation) if affinity_on else None,
            self._photo_eligibility(db, conversation, character, own_image)
            if sends_photo else None,
            read_profile(db, conversation.user_id),
            last_apart,
            read_earlier(db, user_id, character_id),
        )

    def _photo_eligibility(
        self,
        db: sqlite3.Connection,
        conversation: Conversation,
        character: Character,
        own: ImageSettings | None,
    ) -> Eligibility | None:
        """What a turn with her may send, bringing the user's `own` image generation if any,
        if it could have a photo, and so the judge model is asked whether it asks for one:
        there being the judge model to ask, typed or in a call alike; read through `db`."""
        has_judge = self._retrieval is not None or self._affinity_judge is not None
        if not has_judge or self._photos is None:
            return None
        return self._photos.eligibility(db, character, conversation.user_id, own)

    async def photo_came_out(self, photo_id: str, user_id: str) -> Photo | None:
        """The photo a turn of the user's sent (`photo`), once it has come out, sent or not,
        and is kept with her reply; None if it is not kept, its reply never recorded."""
        if self._photos is None:
            return None
        return await self._photos.came_out(photo_id, user_id)

    def _begin_photo(
        self, character: Character, tag: str, user_id: str, photo: _Photo, tier: Tier | None = None
    ) -> PhotoPending:
        """Begin the photo her `tag` says, the turn's one, for the user; her affinity in
        `tier` says whether it is one the intimate tier lifts the line of."""
        assert self._photos is not None
        photo.id, photo.tag = self._photos.begin(character, tag, user_id, photo.own, tier), tag
        return PhotoPending(photo.id)

    @property
    def _affinity_on(self) -> bool:
        """Whether turns go by affinity now: the engine has it, and it is on."""
        return self._affinities is not None and self._affinities.on

    def _affinity(self, db: sqlite3.Connection, conversation: Conversation) -> Status:
        """Her affinity with the user as the turn begins, read through `db`, affinity on."""
        assert self._affinities is not None
        return self._affinities.read_status(db, conversation.user_id, conversation.character_id)

    async def _cools(self, conversation: Conversation, judged: Judged | None) -> bool:
        """Whether the turn, as `judged`, would begin a cooldown; never if not judged."""
        if judged is None or self._affinities is None:
            return False
        return await self._affinities.cools(
            conversation.user_id, conversation.character_id, judged
        )

    async def _keep(
        self,
        conversation: Conversation,
        text: str,
        said_at: str,
        reply: list[Segment],
        judged: Judged | None,
        affinity: Status | None,
        typed: Typed | None,
        ends_conversation: bool,
        photo: _Photo,
        her_day: HerDay,
    ) -> tuple[Message, Status | None, Rewarded | None, ConversationEvent | None]:
        """Record the turn (`_record`), and tell what comes of it: should it begin a
        cooldown, those `on_cooled` has; the photos, whether her reply is recorded with the
        photo, if any; and the activity log, what the turn was rewarded for. The reply, her
        affinity after it, what it was rewarded with, and her being unwell, if recorded
        with it."""
        try:
            message, affinity, rewarded, unwell = await self._db.write(
                self._record,
                conversation, text, said_at, reply, judged, affinity, typed, ends_conversation,
                NewPhoto(photo.id, photo.tag) if photo.id else None,
                self._happenings and self._happenings.open, her_day,
            )
        except Exception:
            if photo.id is not None and self._photos is not None:
                self._photos.dropped(photo.id)
            raise
        until = affinity and affinity.cooldown_until
        if message.affinity is not None and message.affinity.cooldown and until is not None:
            # In the turn's context: her calls with the user hang up there and then, one this
            # turn is taken in after it.
            for cooled in self._cooled_listeners:
                cooled(conversation.user_id, conversation.character_id, until)
        if photo.id is not None and self._photos is not None:
            await self._photos.recorded(photo.id)
        if self._happenings is not None:
            await self._happenings.write_records(conversation.user_id, rewarded)
        return message, affinity, rewarded, unwell

    def _record(
        self,
        db: sqlite3.Connection,
        conversation: Conversation,
        text: str,
        said_at: str,
        reply: list[Segment],
        judged: Judged | None,
        affinity: Status | None,
        typed: Typed | None,
        ends_conversation: bool,
        photo: NewPhoto | None,
        happenings_open: Open | None,
        her_day: HerDay,
    ) -> tuple[Message, Status | None, Rewarded | None, ConversationEvent | None]:
        """Record the turn, as said at `said_at`, through `db`, in one transaction with all
        it changes: her being unwell before it, should `her_day` have her in her period and
        it be the user's first turn with her in it (`add_unwell`), her affinity as `judged`
        says, if judged, with what a typed turn came to, her ending the conversation after
        it if she does, the photo she sends with it if any, and what it counts towards
        (`Happenings.turn_recorded`), with what is `happenings_open` as it was handed in,
        all of it or none.
        The reply, her affinity after it (`affinity`, as the turn began, if not judged),
        what it was rewarded with, and her being unwell, if recorded."""
        unwell = (
            add_unwell(db, conversation, her_day.first_day, her_day.day - 1, said_at)
            if isinstance(her_day, Period) else None
        )
        change = None
        if judged is not None and self._affinities is not None:
            change, affinity = self._affinities.change(
                db, conversation.user_id, conversation.character_id, judged
            )
        message = add_turn(
            db, conversation.id, text, reply, change, said_at, typed, ends_conversation, photo
        )
        rewarded = (
            self._happenings.turn_recorded(
                db, conversation.user_id, conversation.character_id,
                affinity and affinity.tier, happenings_open,
            )
            if self._happenings is not None and happenings_open is not None else None
        )
        return message, affinity, rewarded, unwell

    async def _call_tool(self, character: Character, call: ToolCall) -> str:
        """The tool's result, or what went wrong, for the model to read."""
        if call.name != RECALL_STORY_TOOL.name or self._retrieval is None:
            return f"{call.name} 도구를 찾을 수 없습니다."
        query = (call.arguments or {}).get("query")
        if not isinstance(query, str) or not query.strip():
            return "query에는 회상할 일을 한 문장으로 전달해야 합니다."
        return await self._retrieval.recall_story(character, query.strip())

    def _now_section(
        self,
        known: KnownNow,
        occasion: Occasion,
        now: datetime,
        timezone: str,
        profile: ProducerProfile,
        last_contact: datetime | None,
        affinity_lines: Sequence[str],
        known_weather: KnownWeather | None = None,
    ) -> str:
        """The prompt section of what she knows of now on `occasion` (`HerNow.lines`)."""
        return "\n".join(self._her_now.lines(
            known, occasion, now, timezone, profile, last_contact, affinity_lines,
            known_weather=known_weather,
        ))

    def _prompt(
        self,
        character: Character,
        world_prompt: str | None,
        about_producer: str,
        history: list[Message],
        narration: dict[int | None, str],
        about_turn: list[str],
        closing: list[str],
        text: str,
        voiced_by: FishAudioModel | None,
        *,
        in_call: bool = False,
        local_facts: str | None = None,
    ) -> list[ChatMessage]:
        """The prompt (ADR-0020): what changes from turn to turn tells first `about_turn`, then,
        should any photo of the history not have been sent, what that means, then `closing`:
        what retrieval found, or how she is to reach out."""
        # Keep the same opening across turns using the same subtitle language.
        korean = in_call or _uses_korean_subtitles(text, history)
        reply_format = format_instructions(voiced_by)
        if korean:
            reply_format = reply_format.replace("<zh>", "<ko>").replace("</zh>", "</ko>")
        shared = [
            *always_known(character, world_prompt),
            reply_format,
        ]
        prompt = [
            ChatMessage("system", "\n\n".join(shared), cache_breakpoint=True),
            ChatMessage("system", about_producer),
        ]
        for message in history:
            if message.role == "user":
                told = narration.get(message.id, "")
                prompt.append(ChatMessage("user", f"{told}{message.text or ''}"))
            else:
                prompt.append(ChatMessage("assistant", format_reply(
                    message.segments,
                    message.photo.tag if message.photo else None,
                    message.photo_failed,
                    normalize_pauses=True,
                )))
        if history:  # what the next turn opens with too, for a service to cache
            prompt[-1] = replace(prompt[-1], cache_breakpoint=True)
        context = [*about_turn]
        if any(m.photo_failed for m in history):
            context.append(NOT_RECEIVED)
        context += closing
        # The subtitle language belongs to this turn, even when the history used another.
        if korean:
            if history and history[-1].role == "character" and _SHORT_RESPONSE.fullmatch(text.strip()):
                context.append(
                    "짧은 대답은 바로 앞 네 말에 대한 반응이다. 직전 질문에 답했다면 그 내용을 "
                    "이어 간다. 이번에는 질문 없이 그 답에 대한 감상 한마디로 끝낸다. "
                    "直前の質問への返事だよ。聞き返さず、短い感想を一言だけ。"
                )
            names = ", ".join(
                f"{c.short_name or c.name}: {c.name_ko}"
                for c in self._characters.values() if c.name_ko
            )
            context.append(f"{_KOREAN_SUBTITLES}\n등장인물 이름: {names}" if names else _KOREAN_SUBTITLES)
        current = f"{narration.get(None, '')}{text}"
        if local_facts:
            if korean:
                # Keep the evidence near the question even with a long character sheet.
                current += (
                    f"\n[기억 자료]\n{local_facts}\n"
                    "<ko> 태그 안은 한국어로 쓰고, 기억에 있는 한국어 고유명사는 "
                    "번역하거나 발음을 바꾸지 말고 그대로 옮긴다. "
                    "출처는 앱에서 표시하므로 누구에게 들었는지는 일본어 대사와 자막에서 언급하지 않는다."
                )
            else:
                context.append(
                    f"# 확인된 기억 (참고 자료)\n{local_facts}\n"
                    "현재 대화와 관련된 사실만 참고하세요. 전해 들은 내용은 출처를 밝혀 말하고, 최신 정정을 우선하며 모르는 사실은 추측하지 마세요."
                )
        prompt.append(ChatMessage("system", "\n\n".join(context)))
        prompt.append(ChatMessage("user", current))
        return prompt

