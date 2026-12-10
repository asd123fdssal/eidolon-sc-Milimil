"""What she is asked as she posts a moment (GLOSSARY.md「朋友圈」「动态」), and what is read of
what she writes: from material put together beforehand, reading nothing, so that the
background loop, which reads it from the database, and the eval, which has it written,
take the same prompt and the same parser.

The prompt is laid out as a turn's (ADR-0020): her character sheet and the world setting as
every turn has them, word for word, the turn's format replaced with how to post
(`POST_RULES`); who the producer is; no history; then, in a system message of its own, what
she is to know as she posts (`PostMaterial`); and where the user's words would be, that she
wants to post (`WANTS_TO_POST`).

She writes the whole of it before it is read, not streamed: her post, in Japanese with its
Korean subtitle, `<post><ja>…</ja><zh>…</zh></post>`. Either missing, it fails. Delivery
cues are left out of both, but for what else is in brackets: her kaomoji are hers to post.
Then where she is, `<place>…</place>`: one of the places she was given (`PostMaterial.places`)
by its identifier, or none. One she was not given, or none written where she was given any,
is made do without: the moment has no place, none drawn in its stead, and it is told
(`Post.degraded`, `PLACE`).

She is told of her circle (`PostMaterial.circle`), those who may like and comment on her
moment: each by identifier and name, what her facts say of her, and how she speaks (her
sheet's sections in `SPEAKS`). She writes who likes it, `<likes>…</likes>`, and each comment,
in the order they show, `<comment from="…"><ja>…</ja><zh>…</zh></comment>`, naming them by
identifier, though their names and short names will do. Each part is made do without on its
own, and told: a list of likes not written is no one's (`NO_LIKES`); one not in her circle
is left out (`OUTSIDE_LIKER`), as is a comment by one, or without its Japanese or its subtitle
(`BROKEN_COMMENT`); those over as many as `LIKES` and `COMMENTS`, or on her birthday
`BIRTHDAY_LIKES` and `BIRTHDAY_COMMENTS`, are left out, the last first (`LIKES_OVER`,
`COMMENTS_OVER`).

Where her moment may have a picture (GLOSSARY.md「配图」), she is told last in what compositions
(`PostMaterial.compositions`, `COMPOSITIONS_OPENING`), and writes it as a photo tag is written,
`<image>…</image>`, its composition among its fields, and a note in Korean of what is in it,
never sent to NovelAI (GPT Image is sent it, `gpt_image_prompt`): kept with the moment, what her latest moments are recalled by (`recalled`). One
not written, in a composition she was not given, of an object with nothing in it, or that
cannot be read, is made do without: the moment is posted without a picture, and it is told
(`IMAGE`). One she writes where she was not told she may is not read. A framing not of its
composition is not made do without: it is from the waist up.

Where it may be a group photo, she is told which of her circle may be in it with her (those
with photo tags, `GROUP_MARK`), and names them in `with`. One with no one named, or one not of
them, is a posed photo of her alone instead, and it is told (`WITH`). Whoever is in it with her
likes her moment, written so or not, and is never one of those over as many as are kept.

Her reply to the producer's comment on her moment is asked as her reaching out is
(`reply_prompt`): her character sheet and the world setting; who the producer is; the latest
turns of her current conversation; then, in a system message of its own, what she knows of
now on the `moments` occasion, replying, the memories she replies with, her moment, the likes
and comments of her circle that have shown, whether he has liked it, and how to reply
(`REPLY_RULES`); and where the user's words would be, his comment, as he wrote it
(`COMMENTED`): they are his words. She writes one Japanese line with its subtitle,
`<ja>…</ja><zh>…</zh>`, delivery cues left out (`parse_reply`); either missing, it fails."""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from eidolon.characters import Character, parse_facts
from eidolon.delivery_cues import without_written_cues
from eidolon.llm import ChatMessage
from eidolon.photo_prompt import Composition, PictureTag, read_picture, tag_fields
from eidolon.place_pool import Place
from eidolon.producer import ProducerProfile, producer_prompt
from eidolon.today import always_known

POST_RULES = """# 피드 게시물 쓰기
사무소 동료와 친구, 프로듀서가 볼 수 있는 피드에 글을 올립니다.
- 일상을 가볍게 알리듯 일본어 한두 문장이나 세 문장으로 쓰되 약 100자 이내로 쓰고 한국어 자막을 붙이세요.
- 이모지와 이모티콘은 평소 캐릭터가 쓰는 방식대로 사용하세요.
- 해시태그, 멘션(@), 음성 연기 지시는 쓰지 마세요.
- 「오늘 마친 일」이 있으면 여러 일을 게시물 하나에 엮으세요. 「일상 소재」는 필요할 때만 쓰세요.
- 「최근 올린 게시물」과 다른 이야기를 쓰세요.
- 프로듀서에 관한 기억은 은근히 드러내는 정도로만 쓰세요. 그가 사적으로 말해 준 일은 공개하지 마세요.
- 「プロデューサーさん」을 언급해도 되지만 사이가 아무리 가까워도 연인처럼 쓰지 마세요.
- 현재 상황에 날씨 정보가 없으면 본문에서 날씨나 기온을 언급하지 마세요.
- 「장소 후보」에서 한 곳만 골라 ID를 쓰세요. 집이나 기숙사에 있거나 적절한 후보가 없으면 none을 쓰세요.
- 본문의 지명은 생략할 수 있습니다. 쓴다면 자연스러운 일본어로 쓰세요.
- 「당신의 카드 일러스트 배경」으로 표시된 장소는 풍경만 참고하고, 카드 촬영지라고 언급하지 마세요.
- 좋아요와 댓글은 「피드 참여자」에서 정해진 인원수만 고르세요. 목록에는 ID만 쓰세요.
- 댓글마다 작성자의 일인칭, 호칭, 말버릇을 살려 일본어 한두 문장, 약 40자 이내로 쓰고 한국어 자막을 붙이세요.
- 본문과 댓글의 <zh>에는 자연스러운 한국어 자막을 쓰세요. 한자와 가나는 쓰지 마세요.
- 댓글은 본문, 사진의 note, 게시자와 댓글 작성자의 관계만 바탕으로 쓰세요. 프로듀서에게 직접 말을 걸지 마세요.
- 댓글은 게시 순서대로 쓰세요. 뒤의 댓글이 앞의 댓글을 이어받아도 됩니다.
- 「이번에 허용된 구도」가 있으면 사진 한 장을 첨부하세요. 사진 없이도 본문이 자연스러워야 합니다.
- 일에 관한 게시물의 사진은 마친 일 중 한 가지를 골라 구성하세요.
- 거리 풍경은 지상에서 볼 수 있는 sidewalk, power lines, vending machine, storefront, crosswalk 등을 쓰세요. street, dusk만 쓰면 높은 곳에서 내려다보는 구도가 됩니다.
- 풍경, 음식, 사물 구도의 action에는 보이는 대상을 쓰고 outfit과 framing은 생략하세요.
- 포즈 사진과 스냅 사진은 wide shot 구도를 골라도 됩니다. 인물은 작고 배경은 넓게 담겨 명소나 거리 풍경에 어울립니다.
- 단체 사진을 셀카로 찍으려면 action에 selfie를 쓰세요. 생략하면 다른 사람이 찍는 사진입니다.
- 아래 형식으로만 출력하세요.
<post><ja>일본어 본문</ja><zh>한국어 자막</zh></post>
<image>첨부 이미지 태그</image> (「이번에 허용된 구도」가 있을 때만)
<place>후보 ID 또는 none</place>
<likes>좋아요를 누른 사람의 ID를 쉼표로 구분</likes>
<comment from="댓글 작성자 ID"><ja>일본어</ja><zh>한국어 자막</zh></comment> (댓글 하나당 한 쌍. 댓글이 없으면 생략)"""
"""How she is to post, in place of the turn's format."""

WANTS_TO_POST = "(피드에 게시물을 하나 올리고 싶습니다.)"
"""Where the user's words would be as she posts."""

REPLY_RULES = """# 댓글에 답하기
프로듀서가 당신의 피드 게시물에 댓글을 달았습니다. 댓글로 답하세요.
- 댓글에 가볍게 답하듯 일본어로 한두 문장을 쓰고 한국어 자막을 붙이세요.
- <zh> 태그 안에는 자연스러운 한국어 자막을 쓰세요. 한자와 가나는 쓰지 마세요.
- 다른 사람이 이미 댓글에서 한 말을 반복하지 마세요.
- 댓글은 누구나 볼 수 있습니다. 아무리 가까워도 연인처럼 말하거나 그가 사적으로 알려 준 일을 공개하지 마세요.
- 사진을 보내거나 보내겠다고 말하지 마세요.
- 음성 연기 지시는 쓰지 마세요.
- 아래 형식으로만 출력하세요.
<ja>일본어</ja><zh>한국어 자막</zh>"""
"""How she is to reply to the producer's comment on her moment, told her last."""

COMMENTED = "(프로듀서가 이 게시물에 남긴 댓글)\n"
"""Where the user's words would be as she replies to his comment, before them."""

REPLIED_MOMENT = "# 당신의 게시물"
REPLIED_CIRCLE = "# 좋아요와 댓글"
NO_ONE_YET = "아직 다른 사람의 좋아요나 댓글이 없습니다."
LIKED_BY = "좋아요: "
PRODUCER_LIKED = "프로듀서가 이 게시물에 좋아요를 눌렀습니다."
PRODUCER_NOT_LIKED = "프로듀서가 이 게시물에 좋아요를 누르지 않았습니다."

HER_BIRTHDAY = "오늘은 당신의 생일입니다. 이 게시물은 생일에 관한 내용으로 쓰세요."
"""What she is told on her birthday, in Tokyo, beside what the day tells her."""

JOBS_OPENING = "# 오늘 마친 일\n프로듀서가 오늘 잡아 준 다음 일정을 모두 마쳤습니다."
SEEDS_OPENING = "# 일상 소재\n당신의 설정에서 가져온 소재입니다. 필요할 때만 참고하세요."
RECENT_OPENING = "# 최근 올린 게시물\n최신 글부터 나열했습니다."
CIRCLE_OPENING = "# 피드 참여자\n이 게시물을 볼 사람들입니다. 좋아요를 누를 사람은 1~{likes}명, 댓글을 달 사람은 0~{comments}명을 고르세요."
NO_CIRCLE = "# 피드 참여자\n이번에는 해당하는 사람이 없습니다. <likes>는 비워 두고 <comment>는 생략하세요."
PLACES_OPENING = "# 장소 후보\n지금 아래 장소 중 한 곳에 있을 수도, 어디에도 가지 않았을 수도 있습니다."
NO_PLACES = "# 장소 후보\n이번에는 후보가 없습니다. none을 쓰세요."
COMPOSITIONS_OPENING = """\
# 이번에 허용된 구도
사진 한 장을 첨부하세요. <post> 뒤에 예시처럼 한 줄에 한 항목씩 씁니다.
<image>
composition: posed
framing: upper body
place: park, autumn leaves, outdoors, day
outfit: coat, scarf
action: peace sign, smile
note: 공원 은행나무 아래에서 찍은 사진
</image>
- composition: 아래 구도 중 하나를 고르세요."""
_FRAMING = "- framing: 인물이 있는 구도에서만 씁니다. selfie는 portrait 또는 upper body, posed와 candid는 portrait, upper body, cowboy shot, full body, wide shot 중에서 고르세요{group}."
_FIELDS = """\
- place: 장소, 실내외, 시간대나 날씨, 빛을 영어 태그 1~4개로 쓰세요.
- outfit: 한 벌의 옷차림에서 화면에 보이는 부분을 영어 태그 1~4개로 쓰세요{group}.
- action: 인물이 있으면 동작 하나와 표정 한두 가지를 영어 태그 2~4개로 쓰세요. 스냅 사진은 하고 있던 일을, 인물이 없는 구도는 풍경·음식·사물 1~3개를 쓰세요."""
_LAST = """\
- note: 사진 내용을 자연스러운 한국어 한 문장으로 요약하세요. 사진 설명에 사용됩니다.
- 화면에 당신 혼자 나오거나 아무도 나오지 않게 하세요{group}. 머리색, 눈 색, 머리 모양, 체형, 그림체, 작가는 쓰지 마세요. 사진은 전체 이용가 기준을 따릅니다."""
COMPOSITIONS_CLOSING = "\n".join(
    (_FRAMING.format(group=""), _FIELDS.format(group=""), _LAST.format(group=""))
)
GROUP_CLOSING = "\n".join((
    _FRAMING.format(group=". group에서 셀카는 portrait 또는 upper body, 다른 사람이 찍으면 upper body 또는 cowboy shot을 고르세요"),
    _FIELDS.format(group=". group에서는 모두 같은 옷차림입니다"),
    '- with: group에서만 씁니다. 「피드 참여자」 중 「함께 사진 가능」으로 표시된 1~2명의 ID를 쉼표로 구분하세요.',
    _LAST.format(group=". group에는 당신과 with에 지정된 사람이 나옵니다"),
))
"""What she is told of the picture her moment may have, after its compositions: without a
group photo among them, and with one."""

COMPOSITION_NAMES: dict[Composition, str] = {
    "scenery": "사람 없는 풍경",
    "food": "사람 없이 담은 음식",
    "object": "사람 없이 담은 사물",
    "selfie": "당신이 직접 찍은 셀카",
    "posed": "다른 사람이 찍으며 당신은 카메라를 봄",
    "candid": "다른 사람이 몰래 찍으며 당신은 카메라를 보지 않음",
    "group": "다른 참여자 한두 명과 찍은 단체 사진. 직접 찍거나 다른 사람이 찍어 줌",
}
"""What each composition is, as she is told."""

GROUP_MARK = " (함께 사진 가능)"
"""What marks one of her circle she may be in a group photo with."""

RELATION = "당신의 설정에 적힌 이 인물과의 관계:"
"""What opens what her facts say of one of her circle."""

SPEAKS = (
    (("일인칭", "자칭", "自称"), "일인칭:"),
    (("다른 인물을 부르는 호칭", "타인을 부르는 호칭", "对他人的称呼"), "다른 인물을 부르는 호칭:"),
    (("말버릇", "口癖"), "말버릇:"),
)
"""The sections of the sheet of one of her circle she is told, by heading, and what opens
each."""

LIKES, COMMENTS = 6, 3
"""How many likes and comments are kept at most."""

BIRTHDAY_LIKES, BIRTHDAY_COMMENTS = 10, 6
"""How many likes and comments are kept at most on her birthday."""

HOLY_SITE = " (당신의 카드 일러스트 배경)"
"""What marks a place she is given that is her holy site."""

NONE = "none"
"""What she writes for being at none of the places."""

PLACE = "place"
"""What `Post.degraded` names a place made do without by."""

IMAGE = "image"
"""What `Post.degraded` names a picture made do without by."""

WITH = "with"
"""What `Post.degraded` names a group photo made a photo of her alone by."""

NO_LIKES = "likes"
"""What `Post.degraded` names a list of likes not written by."""

OUTSIDE_LIKER = "liker"
"""What `Post.degraded` names one liking it who is not in her circle by."""

BROKEN_COMMENT = "comment"
"""What `Post.degraded` names a comment by one not in her circle, or broken, by."""

LIKES_OVER, COMMENTS_OVER = "likes_over", "comments_over"
"""What `Post.degraded` names likes and comments over as many as are kept by."""

PICTURE_FALLBACK = "picture_fallback"
"""What a moment's record names, beside `Post.degraded`, a picture no one is in that GPT
Image did not generate by, image generation tried instead (`moments`)."""


@dataclass(frozen=True)
class Member:
    """One of her circle, and what her facts say of her, the section on her without its
    heading (None for none)."""

    character: Character
    relation: str | None = None


@dataclass(frozen=True)
class PostMaterial:
    """What she posts a moment with: her sheet and the world setting (`world_prompt`, None
    without one); the producer's profile; what she knows of now (`HerNow.lines`, on the
    `moments` occasion); whether it is her birthday; the entries of her facts drawn for her
    everyday (`seeds`); the memories she posts with, as their prompt section
    (`Memories.for_reaching_out`, None for none); her latest moments, the latest first,
    as she recalls them (`recalled`); the places she may be at; of her work moment, her
    jobs done that day, each its name and what it is, in the order done, in place of seeds;
    her circle; and the compositions her moment's picture may be in, none for no picture."""

    character: Character
    world_prompt: str | None
    profile: ProducerProfile
    now: Sequence[str]
    birthday: bool
    seeds: Sequence[str]
    memories: str | None
    recent: Sequence[str]
    places: Sequence[Place] = ()
    jobs: Sequence[str] = ()
    circle: Sequence[Member] = ()
    compositions: Sequence[Composition] = ()


@dataclass(frozen=True)
class ReplyMaterial:
    """What she replies to the producer's comment on her moment with: her sheet and the world
    setting (`world_prompt`, None without one); the producer's profile; the latest turns of her
    current conversation, as the chat model reads them; what she knows of now (`HerNow.lines`,
    on the `moments` occasion, replying); the memories she replies with, as their prompt
    section (None for none); her moment, as she recalls it (`recalled`); who of her circle has
    liked it so far, by name, in the order they showed, and their comments, each its name and
    Japanese; whether he has liked it; and his comment, as he wrote it."""

    character: Character
    world_prompt: str | None
    profile: ProducerProfile
    history: Sequence[ChatMessage]
    now: Sequence[str]
    memories: str | None
    moment: str
    likes: Sequence[str]
    comments: Sequence[tuple[str, str]]
    liked: bool
    comment: str


@dataclass(frozen=True)
class Picture:
    """The picture she wrote for her moment: as read, the fields she wrote it in, as she
    wrote them, its composition among them as read, and its note."""

    tag: PictureTag
    written: Mapping[str, str]
    note: str


@dataclass(frozen=True)
class Comment:
    """A comment on her moment by one of her circle, delivery cues left out: in Japanese,
    and its subtitle."""

    character_id: str
    ja: str
    zh: str


@dataclass(frozen=True)
class Post:
    """What she wrote to post, delivery cues left out: in Japanese, and its subtitle; the
    place she was at, of those given, None for none; who of her circle likes it, by
    identifier; the comments on it, in the order they show; its picture, None for none; and
    which parts of what she wrote were made do without, and how many of each."""

    ja: str
    zh: str
    place: Place | None = None
    likes: Sequence[str] = ()
    comments: Sequence[Comment] = ()
    picture: Picture | None = None
    degraded: Mapping[str, int] = field(default_factory=dict)


def recalled(ja: str, note: str | None) -> str:
    """One of her latest moments, as she recalls it: her Japanese, and what its picture is,
    if it had one with a note."""
    return f"{ja} (첨부 사진: {note})" if note else ja


def post_prompt(material: PostMaterial) -> list[ChatMessage]:
    """The prompt she posts a moment with, from `material`."""
    shared = [*always_known(material.character, material.world_prompt), POST_RULES]
    told = ["\n".join(material.now)]
    if material.birthday:
        told.append(HER_BIRTHDAY)
    if material.jobs:
        told.append("\n".join([JOBS_OPENING, *(f"- {job}" for job in material.jobs)]))
    if material.seeds:
        told.append("\n".join([SEEDS_OPENING, *(f"- {seed}" for seed in material.seeds)]))
    if material.memories:
        told.append(material.memories)
    if material.recent:
        told.append("\n".join([RECENT_OPENING, *(f"- {ja}" for ja in material.recent)]))
    group = "group" in material.compositions
    told.append(_circle(material.circle, material.birthday, group))
    told.append(
        "\n".join([PLACES_OPENING, *(_candidate(p, material.character.id) for p in material.places)])
        if material.places else NO_PLACES
    )
    if material.compositions:
        told.append("\n".join([
            COMPOSITIONS_OPENING,
            *(f"  - {c}：{COMPOSITION_NAMES[c]}" for c in material.compositions),
            GROUP_CLOSING if group else COMPOSITIONS_CLOSING,
        ]))
    return [
        ChatMessage("system", "\n\n".join(shared), cache_breakpoint=True),
        ChatMessage("system", producer_prompt(material.profile)),
        ChatMessage("system", "\n\n".join(told)),
        ChatMessage("user", WANTS_TO_POST),
    ]


def reply_prompt(material: ReplyMaterial) -> list[ChatMessage]:
    """The prompt she replies to the producer's comment on her moment with, from `material`."""
    shown = [REPLIED_CIRCLE]
    if material.likes:
        shown.append(LIKED_BY + "、".join(material.likes))
    shown += [f"- {name}：{ja}" for name, ja in material.comments]
    if len(shown) == 1:
        shown.append(NO_ONE_YET)
    told = [
        "\n".join(material.now),
        *([material.memories] if material.memories else []),
        "\n".join([REPLIED_MOMENT, material.moment]),
        "\n".join(shown),
        PRODUCER_LIKED if material.liked else PRODUCER_NOT_LIKED,
        REPLY_RULES,
    ]
    return [
        ChatMessage(
            "system", "\n\n".join(always_known(material.character, material.world_prompt)),
            cache_breakpoint=True,
        ),
        ChatMessage("system", producer_prompt(material.profile)),
        *material.history,
        ChatMessage("system", "\n\n".join(told)),
        ChatMessage("user", COMMENTED + material.comment),
    ]


_REPLY = re.compile(r"<ja>(.*?)</ja>\s*<zh>(.*?)</zh>", re.DOTALL)


def parse_reply(written: str) -> tuple[str, str] | None:
    """Her reply, read from the whole of `written`: the first Japanese line with its subtitle,
    delivery cues left out; None if either is missing."""
    found = _REPLY.search(written)
    if found is None:
        return None
    ja, zh = (without_written_cues(part) for part in found.groups())
    return (ja, zh) if ja and zh else None


def _circle(circle: Sequence[Member], birthday: bool, group: bool) -> str:
    """Her circle as she is told it, and how many of them may like and comment; where her
    picture may be a `group` photo, those who may be in it with her marked."""
    if not circle:
        return NO_CIRCLE
    likes, comments = _most(birthday)
    lines = [CIRCLE_OPENING.format(likes=likes, comments=comments)]
    for member in circle:
        mark = GROUP_MARK if group and member.character.photographed else ""
        lines.append(f"## {member.character.id}：{member.character.name}{mark}")
        if member.relation:
            lines += [RELATION, member.relation]
        sections = sheet_sections(member.character.sheet)
        for headings, opening in SPEAKS:
            body = next((sections[heading] for heading in headings if heading in sections), None)
            if body:
                lines += [opening, body]
    return "\n".join(lines)


def sheet_sections(sheet: str) -> dict[str, str]:
    """What is under each heading of `sheet`, by the heading alone."""
    return {fact.headings[-1]: fact.body for fact in parse_facts(sheet) if fact.headings}


def _candidate(place: Place, character_id: str) -> str:
    """A place she may be at, as she is told it: marked if it is her holy site."""
    holy = HOLY_SITE if place.source is not None and character_id in place.idols else ""
    return f"- {place.id}：{place.name}（{place.area}）{place.note}{holy}"


def _most(birthday: bool) -> tuple[int, int]:
    """How many likes and comments are kept at most, on her birthday or not."""
    return (BIRTHDAY_LIKES, BIRTHDAY_COMMENTS) if birthday else (LIKES, COMMENTS)


_POST = re.compile(r"<post>\s*<ja>(.*?)</ja>\s*<zh>(.*?)</zh>\s*</post>", re.DOTALL)
_PLACE = re.compile(r"<place>(.*?)</place>", re.DOTALL)
_LIKES = re.compile(r"<likes>(.*?)</likes>", re.DOTALL)
_BETWEEN_NAMES = re.compile(r"[\s,，、`]+")
_COMMENT = re.compile(
    r"""<comment\s+from\s*=\s*["']?([^"'>]*?)["']?\s*>(.*?)</comment>""", re.DOTALL
)
_JA = re.compile(r"<ja>(.*?)</ja>", re.DOTALL)
_ZH = re.compile(r"<zh>(.*?)</zh>", re.DOTALL)
_IMAGE = re.compile(r"<image>(.*?)</image>", re.DOTALL)
_WRITTEN = ("composition", "framing", "place", "outfit", "action", "with", "note")
"""The fields of her picture that are kept as she wrote them."""


def parse_post(written: str, material: PostMaterial) -> Post | None:
    """What she wrote to post, read from the whole of `written`, as she was told `material`:
    the places she was given, her circle, whether it is her birthday, the compositions her
    picture may be in. None if it has no post, in Japanese and its subtitle both."""
    found = _POST.search(written)
    if found is None:
        return None
    ja, zh = (without_written_cues(part) for part in found.groups())
    if not ja or not zh:
        return None
    degraded: Counter[str] = Counter()
    at = _PLACE.search(written)
    chosen = at[1].strip() if at else None
    place = next((p for p in material.places if p.id == chosen), None)
    if place is None and chosen != NONE and (chosen is not None or bool(material.places)):
        degraded[PLACE] += 1
    known = {
        name: m.character.id
        for m in material.circle
        for name in (m.character.id, m.character.name, m.character.short_name) if name
    }
    likes: list[str] = []
    listed = _LIKES.search(written)
    if listed is None:
        degraded[NO_LIKES] += 1
    else:
        for name in _BETWEEN_NAMES.split(listed[1]):
            if name in known:
                if known[name] not in likes:
                    likes.append(known[name])
            elif name and name != NONE:
                degraded[OUTSIDE_LIKER] += 1
    comments: list[Comment] = []
    for by, body in _COMMENT.findall(written):
        said = [without_written_cues(f[1]) if (f := tag.search(body)) else "" for tag in (_JA, _ZH)]
        if by.strip() in known and all(said):
            comments.append(Comment(known[by.strip()], *said))
        else:
            degraded[BROKEN_COMMENT] += 1
    picture = None
    if material.compositions:
        idols = [
            m.character.photo_tag for m in (Member(material.character), *material.circle)
            if m.character.photo_tag
        ]
        pictured = [m.character for m in material.circle if m.character.photographed]
        picture = _picture(written, material.compositions, idols, pictured)
        if picture is None:
            degraded[IMAGE] += 1
        elif picture.tag.alone_instead:
            degraded[WITH] += 1
    with_her = [each.id for each in picture.tag.others] if picture is not None else []
    likes += [id for id in with_her if id not in likes]
    most_likes, most_comments = _most(material.birthday)
    if len(likes) > most_likes:
        over = len(likes) - most_likes
        degraded[LIKES_OVER] = over
        cut = [id for id in likes if id not in with_her][-over:]
        likes = [id for id in likes if id not in cut]
    if len(comments) > most_comments:
        degraded[COMMENTS_OVER] = len(comments) - most_comments
    return Post(ja, zh, place, likes, comments[:most_comments], picture, dict(degraded))


def _picture(
    written: str,
    compositions: Sequence[Composition],
    idols: Sequence[str],
    pictured: Sequence[Character],
) -> Picture | None:
    """The picture `written` has, in one of `compositions`, `idols` the character tags of
    those who may be in it, `pictured` those who may be in a group photo with her; None for
    none."""
    found = _IMAGE.search(written)
    if found is None:
        return None
    fields = tag_fields(found[1])
    tag = read_picture(fields, compositions, idols, pictured)
    if tag is None:
        return None
    kept = {name: fields[name] for name in _WRITTEN if name in fields}
    return Picture(tag, {**kept, "composition": tag.composition}, fields.get("note", ""))
