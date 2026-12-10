"""The photos she sends with her replies (GLOSSARY.md「照片」): whether a turn could have one,
what she is told of it, and each photo from her tag to the picture kept with her reply.

A turn could have a photo where she has her photo tags (`characters`) and either it brings
the user's own image generation, or the deployer has image generation and the user's limit
on photos is not 0 (`usage`); only then is the judge
model asked whether the user asks for one, and only where it says so is she told she can
send one, in the system message that changes from turn to turn (ADR-0020), or, in the
coldest tier of her affinity, that she does not want to. In a turn that could not have one,
she is told she cannot send photos (`CANNOT_SEND`), the judge model never asked, so that she
never says she sent one that never comes.

The user's photos are limited an hour, text turns' and calls' alike. A turn only checks
there is one left (`eligibility`), taking none; with none left, she is told she cannot send
one now (`USED_UP`), and the user when they may ask again. A photo is counted as it begins
generating, before it waits its turn; with none left by then, used elsewhere meanwhile, it
is never sent (`used_up`). One not sent is given back; one that came out but is not kept,
its reply gone, is not, nor one still being generated as the server stopped, whose use
nothing tells any more. A photo on the user's own image generation counts towards nothing,
whatever their limit: its use is recorded as exempt, and a turn bringing it checks nothing.
It is generated on theirs alone, in the deployment's art style; where it fails, it was their
key that did (`own_key_failed`), told with the key masked, never then generated on the
deployer's.

A photo begins as her tag closes (`begin`), generating while she goes on speaking; its id is
the browser's to wait on. It is kept with her reply as the reply is recorded (`recorded`),
being generated, and once generated its picture is, or why there is none (`PhotoFailure`);
one generated before the reply is recorded is kept as it is. A reply that is never recorded
has its photo dropped once generated (`dropped`), as does one whose conversation, or user,
is deleted meanwhile; one whose conversation is merely no longer her current one is kept.
Nothing stops a photo once begun, not the page closing: what it costs is spent, so it is
never asked for again either. A photo still being generated when the server stopped never
will be: it is kept as having taken too long once the server starts again.

Each key to an image service generates so many photos at a time (the deployer's, as many
as it is set to), the others waiting their turn, first come first served, however many; a
key set to another number from then on generates as many apart from those it had under
way; a user's own, one at a time. A moment's picture (GLOSSARY.md「配图」, `picture`) is
generated on the deployer's key alone, counted towards no one's photos, waiting its turn
with the photos, each photo ahead of every picture still waiting (one being generated goes
on); one no one is in, at GPT Image (`gpt_picture`), one at a time, waiting apart from them. None takes longer than `TIME_LIMIT` from her tag on, waiting its turn included; one
that waited all of it was never sent, and one that comes back later is left. Begun in a
turn, a photo is generated in the turn's context: its request to the image service is a
service call recorded under the turn (`activity`), however long after it the photo comes
out; one never sent is none.

Her later turns carry the tag of a photo not sent marked failed, and tell her what that
means (`NOT_RECEIVED`), so that she knows the user never saw it.
"""

import asyncio
import logging
import sqlite3
import uuid
from collections import deque
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from eidolon.activity import (
    OWN_IMAGE_ORIGIN,
    ActivityLog,
    Recording,
    image_origin,
    recording,
    timed,
)
from eidolon.affinity import NSFW_TIER, TIERS, Tier
from eidolon.characters import Character
from eidolon.config import ImageSettings
from eidolon.gpt_image_prompt import GptPrompt
from eidolon.image_generation import TIME_LIMIT, GptImageGenerator, ImageFailed, ImageGenerator
from eidolon.own_keys import masked_cause
from eidolon.photo_prompt import (
    Crossing, PictureTag, image_prompt, picture_prompt, read_tag, read_tag_adult,
)
from eidolon.store import Photo, PhotoFailure, Store
from eidolon.usage import OverLimit, UsageLimiter

log = logging.getLogger(__name__)

CAN_SEND = """\
# 사진
프로듀서가 사진 한 장을 보내 달라고 합니다. 보내거나, 부끄럽거나 바쁜 등 캐릭터의 성격과 지금 상황에 맞춰 거절할 수 있습니다.
보내려면 첫 <ja>보다 앞에 사진 태그를 쓰세요. 예시처럼 한 줄에 한 항목씩 작성하세요.
<photo>
shot: selfie
framing: upper body
place: cafe, indoors, day, sunlight
outfit: white shirt, cardigan
action: peace sign, smile
note: 카페에서 프로듀서에게 보내는 셀카
</photo>
- shot: 직접 찍으면 selfie, 다른 사람이 찍으면 other를 쓰세요.
- framing: portrait, upper body, cowboy shot, full body 중 하나를 고르세요. 셀카는 portrait 또는 upper body만 가능합니다.
- place: 장소, 실내외, 시간대나 날씨, 빛을 영어 태그 2~4개로 쓰세요.
- outfit: 한 벌의 옷차림에서 화면에 보이는 부분을 영어 태그 1~4개로 쓰세요.
- action: 동작 하나와 표정 한두 가지를 영어 태그 2~4개로 쓰세요. 카메라를 보지 않으면 시선 방향도 쓰세요.
- note: 사진의 내용을 한국어 한 문장으로 적는다. 이 메모는 자신만 본다.
- place, outfit, action을 합쳐 태그 12개 이내로 쓰세요. 사진에는 당신만 나오며, 머리색, 눈 색, 머리 모양, 체형, 그림체, 작가는 쓰지 마세요.
- 지금 시간과 대화에 맞춰 찍으세요. 장소나 옷차림을 지정했다면 전체 이용가 범위에서 따르세요.
- 노출, 반나체, 속옷, 선정적인 의상, 비쳐 보이는 옷, 의도치 않은 노출, 목욕이나 선정적인 자세·표정·구도는 피하세요. 수영복, 잠옷, 침대에 눕는 모습은 가능합니다. 범위를 벗어난 요청은 거절하거나 전체 이용가 모습으로 바꾸세요.
- 답변 하나에는 사진 한 장까지만 넣으세요. 사진 태그 뒤에는 지정된 일본어 대사와 한국어 자막 형식으로 답하세요."""
"""What she is told in a turn the user asks for a photo in, and she can send one."""

CAN_SEND_INTIMATE = """\
# 사진
프로듀서가 사진 한 장을 보내 달라고 합니다. 보내거나, 부끄럽거나 바쁜 등 캐릭터의 성격과 상황에 맞춰 거절할 수 있습니다.
보내려면 첫 <ja> 앞에 사진 태그를 쓰세요. 예시처럼 한 줄에 한 항목씩 작성하세요.
<photo>
shot: selfie
framing: upper body
place: bedroom, indoors, night, dim light
outfit: unbuttoned shirt, underwear
action: blush, looking at viewer, biting lip
note: 늦은 밤 방에서 속옷 차림으로 직접 찍어 보낸 사진
</photo>
- shot: 직접 찍으면 selfie, 다른 사람이 찍으면 other입니다. 이런 관계에서는 대개 직접 찍습니다.
- framing: portrait, upper body, cowboy shot, full body 중 하나를 고르세요. 셀카도 휴대폰을 낮게 놓거나 거울이나 타이머를 사용하면 `full body`, `cowboy shot`으로 찍을 수 있습니다.
- place: 장소, 실내외, 시간대나 날씨, 빛을 영어 태그 2~4개로 쓰세요.
- outfit: 한 벌의 옷차림에서 보이는 부분을 영어 태그 1~4개로 쓰세요. 그가 어떤 뜻으로 요청했는지 살피고, 당신이 동의한 노출 정도를 반영하세요.
  - 속옷이나 노출을 분명히 요청했거나 여러 차례 보고 싶다고 했다면, 동의한 모습에 맞게 `underwear`, `bra`, `open shirt`, `cleavage`, `topless`, `nude` 등으로 구체적으로 쓰세요.
  - 거듭 부탁하거나 마지막이라고 했다면 `topless` 또는 `nude`도 선택할 수 있습니다.
  - 가볍게 얼굴을 보여 달라고 했을 때는 옷을 입은 모습으로 쓰세요. `bare shoulders`처럼 가벼운 노출도 그때 사용하세요.
- action: 동작 하나와 표정 한두 가지를 영어 태그 2~4개로 쓰세요. 카메라를 보지 않으면 시선 방향도 쓰세요. 수줍음, 홍조, 시선 회피 등 상황에 맞는 표정을 쓰세요.
- note: 사진의 내용을 한국어 한 문장으로 적는다. 이 메모는 자신만 본다.
- place, outfit, action을 합쳐 태그 12개 이내로 쓰세요. 사진에는 당신만 나오며, 머리색, 눈 색, 머리 모양, 체형, 그림체, 작가는 쓰지 마세요.
- 현재 시간과 대화 주제에 맞게 찍으세요. 구체적인 요청은 당신이 동의한 범위에서 따르세요.
- 어느 정도 보여 줄지는 당신이 정합니다. 보내기로 했다면 대사와 사진이 같은 모습을 묘사해야 합니다. 원하지 않으면 캐릭터답게 거절하세요.
- 이미 옷을 벗었다고 말했다면 대사와 일치하도록 `outfit`에 반영하세요. 대사에서 아무것도 입지 않았다고 했으면 `underwear`, `bra`, `panties` 대신 `nude`를 쓰세요.
- 전신 노출 사진은 프로듀서가 전신을 명시적으로 요청한 경우에만 찍으세요. 이외에는 상반신 구도, 속옷이나 얇은 의상 등 동의한 범위를 사용하세요.
- 답변 하나에는 사진 한 장까지만 넣으세요. 사진 태그 뒤에는 지정된 일본어 대사와 한국어 자막 형식으로 답하세요."""
"""What she is told in a turn she is asked for a photo in, her affinity in the intimate tier
(`.scratch/nsfw/`): the same as `CAN_SEND` but for how far she may go, which the sheet and her
own answer decide rather than a rule.

The all-ages `CAN_SEND` forbids showing skin at all; kept for this tier, she answered 「穿成这样
对不起哦」 and then wrote `outfit: fluffy pajamas`, the testing found."""

NOT_NOW = """\
# 사진
프로듀서가 사진을 요청했지만 지금은 보내고 싶지 않습니다. 캐릭터답게 거절하고 사진 태그는 쓰지 마세요."""
"""What she is told in a turn the user asks for a photo in, her affinity in its coldest
tier: she does not send one."""

CAN_ORDER = """\
# 사진 (앞서 동의한 요청)
프로듀서가 평소보다 대담한 부탁을 해도 되는지 먼저 물었고, 당신은 동의했습니다.
이번 답변에서는 프로듀서가 지정한 사진을 작성하세요.
- 지정한 구도, 장소, 옷차림, 동작, 표정을 모두 태그에 반영하세요.
- 평소 취향과 달라도 지정한 내용과 일치시키고, 구체적인 요청은 구체적으로 적으세요.
- 이번에는 사진 태그를 반드시 쓰세요.
- 지정하지 않은 내용을 덧붙이지 마세요. 옷을 지정하지 않은 경우 `outfit`은 `nude`로 쓰세요. 요청한 모습과 옷차림이 서로 충돌하지 않는지 확인하세요.
- 화면에는 당신 혼자만 나오며 미성년자로 보이는 모습은 피하세요.
첫 <ja> 앞에 사진 태그를 쓰고 한 줄에 한 항목씩 작성하세요.
<photo>
shot: selfie
framing: full body
place: bedroom, indoors, night, dim light
outfit: nude
action: sitting, legs spread, looking at viewer, blush, biting lip
note: 프로듀서가 지정한 구도로 찍은 사진
</photo>
- shot은 selfie 또는 other, framing은 portrait, upper body, cowboy shot, full body 중 하나를 쓰세요.
- 원하는 모습은 `action`에 명확하게 쓰고, `outfit`과의 충돌을 피하세요.
- place, outfit, action은 영어 태그로만 쓰고 모두 합쳐 12개 이내로 제한하세요.
- note에는 사진 내용을 자연스러운 한국어 한 문장으로 쓰세요.
- 사진 태그 뒤에는 지정된 일본어 대사와 한국어 자막 형식으로 답하세요."""
"""What she is told in the turn after she has let him ask for something past what she would
have offered (`.scratch/nsfw/`): he names the picture, and she takes it.

Asked once and agreed to, the request is no longer hers to weigh turn by turn — the promise
was made before he named it, so this turn she writes what he says. The two lines held are the
ones a photo never crosses: her alone, and no one under age."""

USED_UP = """\
# 사진
프로듀서가 사진을 요청했지만 지금은 보낼 수 없습니다. 캐릭터답게 거절하고 사진 태그는 쓰지 마세요."""
"""What she is told in a turn the user asks for a photo in, their photos this hour used up:
she does not send one."""

CANNOT_SEND = """\
# 사진
지금은 사진을 보낼 수 없습니다. 프로듀서가 사진을 요청하면 캐릭터답게 거절하고 사진 태그는 쓰지 마세요."""
"""What she is told in every turn that could not have a photo, whether or not the user asks
for one: the judge model is not asked."""

NOT_RECEIVED = """\
# 전송하지 못한 사진
이전 대화에서 status="failed"인 사진은 전송되지 않아 프로듀서가 받지 못했습니다."""
"""What she is told in a turn whose history has a photo she sent that was not sent after
all, its tag marked `status="failed"`."""

COLDEST: Tier = TIERS[0][0]

QueuedService = Literal["image", "gpt_image"]
"""The deployer's image generation, or GPT Image: whose queue a picture waits its turn in."""


@dataclass(frozen=True)
class Eligibility:
    """What a turn that could have a photo may send: one, or, the user's photos this hour
    used up, none until `used_up_until`."""

    used_up_until: datetime | None = None


@dataclass(frozen=True)
class PhotoTurn:
    """What a turn the judge model says asks for a photo comes to: what she is told of it,
    whether a photo tag she writes is kept, and, the user's photos used up, when the user
    may ask again."""

    prompt: str
    keeps_tag: bool
    used_up_until: datetime | None = None


def photo_turn(
    asked: bool,
    tier: Tier | None,
    eligibility: Eligibility,
    promised: bool = False,
    bare: bool = False,
    after: bool = False,
    ordered: bool = False,
) -> PhotoTurn | None:
    """What a turn that could have a photo, as `eligibility` says, comes to, the user having
    `asked` for one or not, her affinity in `tier` (None where affinity is off); None if not
    asked. Used up, she cannot send one, whatever her affinity.

    `promised`: she said in her last reply that she would send him one (`.scratch/nsfw/`).
    That counts as being asked: a photo she promised and then could not send left her
    saying 「真的是最后一张了哦」 with no photo at all, which is what the testing found.
    `bare`: what she promised was to be undressed, so the tag has to say so too.
    `after`: the last turns were a scene, so this photo is what is left of it — asked for
    right afterwards, she sent `underwear, bra` and 「被要求拍给他的」, the testing found.
    `ordered`: at her highest affinity she let him ask for something past the usual, so this
    turn he names the picture and she takes it (`CAN_ORDER`) — no weighing it again."""
    if not asked and not promised and not ordered:
        return None
    if eligibility.used_up_until is not None:
        return PhotoTurn(USED_UP, keeps_tag=False, used_up_until=eligibility.used_up_until)
    if ordered:
        return PhotoTurn(CAN_ORDER, keeps_tag=True)
    if tier == COLDEST:
        return PhotoTurn(NOT_NOW, keeps_tag=False)
    if tier == NSFW_TIER:
        prompt = CAN_SEND_INTIMATE
        if after:
            prompt += (
                "\n- 방금 전 상황이 이어지는 사진입니다. 옷을 갈아입지 않은 모습으로 "
                "`outfit`에 `nude` 또는 `nude, sweat`를 쓰세요. "
                "머리가 흐트러졌거나 얼굴이 상기되었거나 땀이 남아 있는 모습처럼 상황에 맞는 세부를 반영하세요. "
                "누워 있거나 옆으로 돌아눕거나 이불을 반쯤 덮는 등 자연스러운 자세를 `action`에 적으세요."
            )
        if bare:
            prompt += (
                "\n- 방금 대사에서 전부 벗었다고 했다면 사진에도 그대로 반영하세요. "
                "`outfit`에 `nude` 또는 `completely nude`를 쓰고, 남은 옷은 태그에 넣지 마세요."
            )
        return PhotoTurn(prompt, keeps_tag=True)
    return PhotoTurn(CAN_SEND, keeps_tag=True)


@dataclass
class _Generating:
    """A photo begun: whether its reply is recorded or never will be, how it came out
    once it has (its picture, or why there is none), and whether it is settled (`settled`):
    kept as it came out, or dropped."""

    recorded: bool = False
    dropped: bool = False
    outcome: tuple[bytes | None, PhotoFailure | None] | None = None
    settled: asyncio.Event = field(default_factory=asyncio.Event)


class _Queue:
    """The pictures generating on one key at most so many at a time, those waiting their
    turn, photos ahead of moments' pictures (`aside`), each first come first served, and how
    many are generating or waiting (`pictures`)."""

    def __init__(self, room: int) -> None:
        self._room = room
        self._photos: deque[asyncio.Future[None]] = deque()
        self._aside: deque[asyncio.Future[None]] = deque()
        self.pictures = 0

    async def take(self, aside: bool) -> None:
        """Wait for room for one more picture, and take it."""
        if self._room:  # none waiting, then
            self._room -= 1
            return
        turn = asyncio.get_running_loop().create_future()
        waiting = self._aside if aside else self._photos
        waiting.append(turn)
        try:
            await turn
        except asyncio.CancelledError:
            if turn.done() and not turn.cancelled():  # its turn came as it stopped waiting
                self.give()
            elif turn in waiting:
                waiting.remove(turn)
            raise

    def give(self) -> None:
        """Give back the room one picture took: to the next waiting, if any."""
        for waiting in (self._photos, self._aside):
            while waiting:
                turn = waiting.popleft()
                if not turn.done():  # one stopped waiting may not have left yet
                    turn.set_result(None)
                    return
        self._room += 1


class Photos:
    """Every photo she sends, from her tag to the picture kept with her reply."""

    def __init__(
        self,
        store: Store,
        generator: Callable[[], ImageGenerator | None],
        activity: ActivityLog,
        usage: UsageLimiter,
        own: Callable[[ImageSettings], ImageGenerator],
        gpt: Callable[[], GptImageGenerator | None] = lambda: None,
    ) -> None:
        """`generator` says, whenever asked, the deployer's image generation in effect;
        None while there is none; `gpt`, GPT Image in effect beside it, likewise. `own`
        generates on the user's own image service its settings name, in the deployment's
        art style. Their requests are recorded in
        `activity`, each photo counted in `usage`. The server starting, any photo still
        being generated when it stopped took too long."""
        self._store = store
        self._generator = generator
        self._own = own
        self._gpt = gpt
        self._activity = activity
        self._usage = usage
        self._queues: dict[tuple[QueuedService, str, int], _Queue] = {}
        self._generating: dict[str, _Generating] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        if given_up := store.give_up_photos("timeout"):
            log.info("%s photos were being generated as the server stopped; not sent", given_up)

    def eligibility(
        self,
        db: sqlite3.Connection,
        character: Character,
        user_id: str,
        own: ImageSettings | None = None,
    ) -> Eligibility | None:
        """What a turn of the user's with her may send, bringing their `own` image
        generation if any; None if it could have no photo: she has no photo tags, or it
        brings none and there is no image generation, or the user's limit is 0. Takes none
        of the user's photos, nor checks any on their own. Read through `db`, in the body of
        a read task of the caller's."""
        if not character.photographed:
            return None
        if own is not None:
            return Eligibility()
        if self._generator() is None:
            return None
        try:
            self._usage.check(db, user_id, "photo")
        except OverLimit as e:
            return None if e.retry_at is None else Eligibility(e.retry_at)
        return Eligibility()

    def begin(
        self,
        character: Character,
        tag: str,
        user_id: str,
        own: ImageSettings | None = None,
        tier: Tier | None = None,
    ) -> str:
        """Begin the photo her `tag` says, for the user, generating on their `own` image
        generation if the turn brings it, else on the deployer's, in the turn it is begun
        in; its id. Her affinity in `tier` (None where affinity is off): in `NSFW_TIER` the
        line is lifted for it (`.scratch/nsfw/`)."""
        photo_id = uuid.uuid4().hex
        self._generating[photo_id] = _Generating()
        until = asyncio.get_running_loop().time() + TIME_LIMIT
        task = asyncio.create_task(
            self._generate(photo_id, character, tag, user_id, own, until, recording(), tier)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return photo_id

    async def recorded(self, photo_id: str) -> None:
        """Her reply is recorded with the photo, being generated: it is kept as it comes out,
        or now, if it has."""
        generating = self._generating[photo_id]
        generating.recorded = True
        if generating.outcome is not None:
            await self._keep(photo_id, *generating.outcome)

    def dropped(self, photo_id: str) -> None:
        """Her reply is never to be recorded: the photo is not kept, however it comes out."""
        generating = self._generating[photo_id]
        if generating.outcome is not None:
            self._forget(photo_id)
        else:
            generating.dropped = True

    async def came_out(self, photo_id: str, user_id: str) -> Photo | None:
        """The photo, sent or not, once it has come out and is kept with her reply, for the
        user whose it is; None if it is not kept, its reply never recorded or its
        conversation deleted meanwhile, or is not theirs."""
        generating = self._generating.get(photo_id)
        if generating is not None:
            await generating.settled.wait()
        return await self._store.photo(photo_id, user_id)

    async def _generate(
        self,
        photo_id: str,
        character: Character,
        tag: str,
        user_id: str,
        own: ImageSettings | None,
        until: float,
        turn: Recording | None,
        tier: Tier | None = None,
    ) -> None:
        """Count the photo against the user's limit, as exempt on their `own` image
        generation, and generate it by `until` (the running loop's time), its request
        recorded under `turn`; given back if not sent."""
        outcome: tuple[bytes | None, PhotoFailure | None]
        try:
            use = await self._usage.take(user_id, "photo", exempt=own is not None)
        except OverLimit:
            log.info("photo %s: the user's photos this hour were used up meanwhile", photo_id)
            outcome = None, "used_up"
        except Exception:  # never left being generated for good
            log.exception("counting photo %s failed", photo_id)
            outcome = None, "service_error"
        else:
            outcome = await self._generated(photo_id, character, tag, own, until, turn, tier)
            if outcome[0] is None:
                await use.give_back()
        generating = self._generating[photo_id]
        if generating.dropped:
            self._forget(photo_id)
        elif generating.recorded:
            await self._keep(photo_id, *outcome)
        else:
            generating.outcome = outcome

    async def _generated(
        self,
        photo_id: str,
        character: Character,
        tag: str,
        own: ImageSettings | None,
        until: float,
        turn: Recording | None,
        tier: Tier | None = None,
    ) -> tuple[bytes | None, PhotoFailure | None]:
        """The photo generated by `until`, on the user's `own` image generation if any,
        or why it was not: on their own, anything but taking too long is their key's
        failing. In `NSFW_TIER` what she wrote is read with the line lifted, and the prompts
        are the tier's own (`.scratch/nsfw/`)."""
        try:
            generator = self._generator() if own is None else self._own(own)
            if generator is None:
                raise ImageFailed("service_error", "image generation is off")
            settings = generator.settings
            adult = tier == NSFW_TIER
            read = read_tag_adult(tag) if adult else read_tag(tag)
            async with self._turn_on(
                "image", settings.api_key, settings.concurrency, until, aside=False
            ):
                with turn.current() if turn is not None else nullcontext():
                    image = await timed(
                        self._activity,
                        image_origin(settings) if own is None else OWN_IMAGE_ORIGIN,
                        generator.generate(
                            image_prompt(character, read, settings.style, adult), until
                        ),
                        read.stripped,
                    )
            return image.webp, None
        except ImageFailed as e:
            if own is None:
                log.warning("photo %s was not generated: %s", photo_id, e)
                return None, e.reason
            log.warning(
                "photo %s was not generated on the user's own key: %s", photo_id,
                masked_cause(str(e), own.api_key),
            )
            return None, "timeout" if e.reason == "timeout" else "own_key_failed"
        except TimeoutError:
            log.warning("photo %s waited its turn longer than it could; never sent", photo_id)
            return None, "timeout"
        except Exception as e:  # never left being generated for good
            if own is None:
                log.exception("generating photo %s failed", photo_id)
                return None, "service_error"
            # Not with its traceback, whose messages may repeat the user's key.
            log.error(
                "generating photo %s on the user's own key failed: %s", photo_id,
                type(e).__name__,
            )
            return None, "own_key_failed"

    async def picture(
        self,
        character: Character,
        tag: PictureTag,
        until: float,
        stripped: Sequence[Crossing] | None = None,
    ) -> bytes:
        """The moment's picture of `character` `tag` says, as kept, generated on the
        deployer's image generation by `until` (the running loop's time), waiting its turn
        behind every photo waiting; its request a service call recorded under the activity
        record current, saying what was `stripped` from it (by default what `tag` says).
        Raises ImageFailed saying why there is none, or TimeoutError if its turn never came
        in time, its request never sent."""
        generator = self._generator()
        if generator is None:
            raise ImageFailed("service_error", "image generation is off")
        settings = generator.settings
        async with self._turn_on(
            "image", settings.api_key, settings.concurrency, until, aside=True
        ):
            image = await timed(
                self._activity, image_origin(settings),
                generator.generate(picture_prompt(character, tag, settings.style), until),
                tag.stripped if stripped is None else stripped,
            )
        return image.webp

    @property
    def gpt_on(self) -> bool:
        """Whether moments' pictures no one is in are generated at GPT Image now."""
        return self._gpt() is not None

    async def gpt_picture(
        self, prompt: GptPrompt, until: float, stripped: Sequence[Crossing] = ()
    ) -> bytes:
        """A moment's picture no one is in, as kept, generated at GPT Image from `prompt` by
        `until` (the running loop's time), one at a time, waiting its turn apart from the
        deployer's image generation, photos and pictures; its request a service call
        recorded under the activity record current, saying what was `stripped` from it.
        Raises ImageFailed saying why there is none, or TimeoutError if its turn never came
        in time, its request never sent."""
        generator = self._gpt()
        if generator is None:
            raise ImageFailed("service_error", "GPT Image is off")
        settings = generator.settings
        async with self._turn_on("gpt_image", settings.api_key, 1, until, aside=True):
            image = await timed(
                self._activity, image_origin(settings), generator.generate(prompt, until),
                stripped,
            )
        return image.webp

    @asynccontextmanager
    async def _turn_on(
        self, service: QueuedService, key: str, at_a_time: int, until: float, aside: bool
    ) -> AsyncIterator[None]:
        """Wait, first come first served, for the image `service` to have room for one more
        picture on `key`, `at_a_time` generating at most, a moment's picture (`aside`)
        behind every photo waiting; raises TimeoutError if there is none by `until` (the
        running loop's time). Those on the key at another number, or at another service,
        wait apart."""
        queue = self._queues.setdefault((service, key, at_a_time), _Queue(at_a_time))
        queue.pictures += 1
        try:
            async with asyncio.timeout_at(until):
                await queue.take(aside)
            try:
                if asyncio.get_running_loop().time() >= until:  # its turn came too late to send
                    raise TimeoutError
                yield
            finally:
                queue.give()
        finally:
            queue.pictures -= 1
            if not queue.pictures:
                del self._queues[service, key, at_a_time]

    async def _keep(
        self, photo_id: str, image: bytes | None, reason: PhotoFailure | None
    ) -> None:
        try:
            if not await self._store.finish_photo(photo_id, image, reason):
                log.info("photo %s came out after its reply was deleted; not kept", photo_id)
        finally:  # kept, or failed to be: none waits on it for good
            self._forget(photo_id)

    def _forget(self, photo_id: str) -> None:
        """The photo is settled: kept, or dropped."""
        self._generating.pop(photo_id).settled.set()

    async def aclose(self) -> None:
        """Stop generating: the server is shutting down."""
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        for generating in self._generating.values():  # none waits on them for good
            generating.settled.set()
