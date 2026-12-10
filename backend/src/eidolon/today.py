"""What she is told of the day it is in Tokyo, where she lives (GLOSSARY.md「日历」): whether
it is her birthday, whose of the others' it is (to bring up only her unit mates'), which of Japan's holidays it is, and which
of the live days she stood on fell on it in years before, told as past. Each
line is told only on its day, in what she is told of now (GLOSSARY.md「此刻」, `HerNow`), on
every occasion; none on a day that is none of them. The producer's own birthday goes by their
day, and is told by `producer.now_prompt`."""

from collections.abc import Iterable, Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

from eidolon.characters import Character, in_idol_order
from eidolon.japan_holidays import holiday_on
from eidolon.producer import is_birthday
from eidolon.world import Live, LiveDay, World

TOKYO = ZoneInfo("Asia/Tokyo")

_HER_BIRTHDAY = (
    "오늘은 당신의 생일입니다. 자연스럽게 한두 번만 언급하고 매 문장마다 꺼내지 마세요. 프로듀서에게 선물을 요구하지 말고, 축하해 주면 받아들이세요."
)


def tokyo_date(now: datetime) -> date:
    """The day it is in Tokyo at `now`."""
    return now.astimezone(TOKYO).date()


def today_lines(
    now: datetime, character: Character, characters: Iterable[Character], world: World | None
) -> list[str]:
    """What `character` is told of the day it is in Tokyo at `now`: her birthday, the
    birthdays of the others among `characters`, in idol order, those of her unit mates in
    `world` apart from the rest, which she is only to know of, the holiday, each if it is the
    day; then each of the days of the lives she stood on in `world` on this day in a year
    before, earliest first. Without `world`, only the birthdays and the holiday."""
    today = tokyo_date(now)
    unit_mates = world.unit_mates(character.name) if world else []
    her_lives = world.lives_of(character.name) if world else []
    lines: list[str] = []
    if is_birthday(character.birthday, today):
        lines.append(_HER_BIRTHDAY)
    others = [
        c.name for c in in_idol_order(characters)
        if c.id != character.id and is_birthday(c.birthday, today)
    ]
    if mates := [name for name in others if name in unit_mates]:
        lines.append(
            f"오늘은 같은 유닛 멤버 {', '.join(mates)}의 생일입니다. 자연스럽게 한마디 꺼내도 됩니다. "
            "멤버를 대신해 프로듀서에게 축하를 부탁하거나 뭔가 하라고 재촉하지 마세요."
        )
    if rest := [name for name in others if name not in unit_mates]:
        lines.append(
            f"오늘은 {', '.join(rest)}의 생일입니다. 알고 있다가 프로듀서가 이야기하면 답하세요. 먼저 꺼낼 필요는 없습니다."
        )
    if holiday := holiday_on(today):
        lines.append(f"오늘은 일본의 공휴일인 {holiday}입니다. 프로듀서가 먼저 이야기할 때 답하세요.")
    lines += _lives_on_this_day(today, her_lives)
    return lines


def venues_on_this_day(now: datetime, character: Character, world: World | None) -> list[str]:
    """Where the days of the lives `character` stood on in `world` that fell on the day it
    is in Tokyo at `now`, in a year before, were, earliest first: as `today_lines` tells
    them."""
    her_lives = world.lives_of(character.name) if world else []
    return [day.venue for _, day in _days_on_this_day(tokyo_date(now), her_lives)]


def _days_on_this_day(
    today: date, her_lives: Sequence[tuple[Live, Sequence[LiveDay]]]
) -> list[tuple[Live, LiveDay]]:
    """The days she stood on that fell on `today`'s month and day in a year before, earliest
    first."""
    found = [
        (live, day) for live, days in her_lives for day in days
        if day.date.year < today.year and (day.date.month, day.date.day) == (today.month, today.day)
    ]
    return sorted(found, key=lambda f: f[1].date)


def _lives_on_this_day(
    today: date, her_lives: Sequence[tuple[Live, Sequence[LiveDay]]]
) -> list[str]:
    """A line for each of the days she stood on that fell on `today`'s month and day in a
    year before: told as past, the date with its year matching today's otherwise, so that
    she is not to take it for today."""
    lines = []
    for live, day in _days_on_this_day(today, her_lives):
        when = day.date
        which = f" {live.days.index(day) + 1}일차" if len(live.days) > 1 else ""
        lines.append(
            f"오늘은 {today.year - when.year}년 전 당신이 「{live.name}」{which} 무대에 선 날입니다"
            f"({when.year}년 {when.month}월 {when.day}일, {day.venue}). 이미 지난 공연으로, 오늘은 열리지 않습니다. "
            "추억으로 가볍게 한마디 꺼내도 되지만, 오늘 일처럼 말하지 마세요."
        )
    return lines


def her_birthday(character: Character) -> str:
    """Her birthday as she always knows it, the same for every user."""
    return f"당신의 생일은 {character.birthday.month}월 {character.birthday.day}일입니다."


def always_known(character: Character, world_prompt: str | None) -> list[str]:
    """What every prompt of hers opens with, the same for every user that day, for a service
    to cache (ADR-0020): her character sheet, her birthday, then the world setting
    (`World.prompt`), if any. The conversations and the bar each go on from it their own way."""
    return [character.sheet, her_birthday(character), *([world_prompt] if world_prompt else [])]
