"""The producer profile and what it tells the character about the user, and the prompt
section about now: the time where the user is, and whether they are typing, in a call, or
not talking to her at all, as when she reaches out (GLOSSARY.md「搭话」).

A profile field left unset keeps its default: the character sheet decides how
the character addresses the producer, the producer is the man of the original
story, the time zone is the one the user's device reports (Asia/Shanghai
when it reports none), and the character does not know the producer's birthday
(a month and a day, never a year). On the birthday, counted in the producer's
own time zone, the character is asked to wish them a happy birthday once. The
profile only shapes how the character treats the user now; the stories she
recalls stay as they happened.
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cache
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

from eidolon.weather import Spot, Weather, weather_line

Gender = Literal["male", "female"]
Talking = Literal["typing", "in_call", "apart"]
"""How the user and she are talking now: typing, in a call, or not at all."""

DEFAULT_TIMEZONE = "Asia/Shanghai"
_TOKYO = ZoneInfo("Asia/Tokyo")
MAX_FORM_OF_ADDRESS_LENGTH = 20
MAX_CITY_PART_LENGTH = 40
"""How long each part of a city's name may be, in characters."""

_GENDER_NAMES: dict[Gender, str] = {"male": "남성", "female": "여성"}
_WEEKDAYS = "월화수목금토일"


@dataclass(frozen=True)
class Birthday:
    """A birthday, the producer's or a character's: a month and a day, never a year."""

    month: int
    day: int


def is_day_of_the_year(month: int, day: int) -> bool:
    """Whether some year has this day; February 29 counts."""
    return 1 <= month <= 12 and 1 <= day <= calendar.monthrange(2000, month)[1]


def is_birthday(birthday: Birthday, today: date) -> bool:
    """Whether `today` is `birthday`: the producer's, on their local date, or a character's,
    on the date in Tokyo.

    February 29 falls on February 28 in a year that has no February 29.
    """
    if (birthday.month, birthday.day) == (today.month, today.day):
        return True
    return (
        (birthday.month, birthday.day) == (2, 29)
        and (today.month, today.day) == (2, 28)
        and not calendar.isleap(today.year)
    )


@dataclass(frozen=True)
class City:
    """A city, a district or a county, as QWeather names it in Chinese: its `name`, the city
    it is in (`adm2`), the province or the like (`adm1`), the country, and where it is, in
    WGS-84."""

    name: str
    adm2: str
    adm1: str
    country: str
    latitude: float
    longitude: float

    def parts(self) -> list[str]:
        """Its name, then each of what it is in that is not as good as said already (东城,
        北京, 中国 for 东城 in 北京 in 北京市)."""
        kept: list[str] = []
        for part in (self.name, self.adm2, self.adm1, self.country):
            if part and not any(k.startswith(part) or part.startswith(k) for k in kept):
                kept.append(part)
        return kept

    @property
    def told(self) -> str:
        """How she is told it: 东城（北京，中国）."""
        name, *rest = self.parts()
        return f"{name}（{'，'.join(rest)}）" if rest else name

    @property
    def spot(self) -> Spot:
        return Spot(self.latitude, self.longitude)


@dataclass(frozen=True)
class ProducerProfile:
    form_of_address: str | None = None
    gender: Gender | None = None
    timezone: str | None = None
    birthday: Birthday | None = None
    city: City | None = None
    """Where the producer is, as QWeather found it; she knows of it only while the deployer
    has a QWeather account (`qweather`)."""


@cache
def _known_timezones() -> frozenset[str]:
    # The server's own local time is no place a user lives in.
    return frozenset(available_timezones() - {"localtime", "Factory"})


def is_timezone(name: str) -> bool:
    """Whether `name` is an IANA time zone, such as Asia/Tokyo."""
    return name in _known_timezones()


def effective_timezone(profile: ProducerProfile, device_timezone: str | None) -> str:
    """The profile's time zone if set, else the device's, else Asia/Shanghai.

    Either may name a zone this server does not know (tzdata drops or renames
    zones now and then); such a zone is passed over rather than failing the turn.
    """
    for timezone in (profile.timezone, device_timezone):
        if timezone and is_timezone(timezone):
            return timezone
    return DEFAULT_TIMEZONE


def local_date(now: datetime, timezone: str) -> date:
    """The day it is at `now` where the producer is: the day `now_prompt` tells."""
    return now.astimezone(ZoneInfo(timezone)).date()


def producer_prompt(profile: ProducerProfile) -> str:
    """The prompt section about the user: who they are, the same from turn to turn."""
    lines = ["# 프로듀서", "대화 상대는 당신을 담당하는 283 프로덕션의 프로듀서입니다."]
    if profile.form_of_address:
        lines.append(
            f"프로듀서는 「{profile.form_of_address}」라고 불러 주기를 원합니다. "
            "상대는 여전히 당신의 프로듀서입니다. 캐릭터의 성격과 습관에 맞춰 적절할 때 이 호칭을 쓰세요."
        )
    if profile.gender:
        lines.append(
            f"프로듀서는 {_GENDER_NAMES[profile.gender]}입니다. 지금 상대를 대하는 방식에만 반영하세요. "
            "원작을 회상할 때에는 원작에서 일어난 일을 그대로 유지하세요."
        )
    else:
        lines.append("프로듀서는 원작과 같이 남성입니다.")
    if profile.birthday:
        lines.append(
            f"프로듀서의 생일은 {profile.birthday.month}월 {profile.birthday.day}일입니다. "
            "프로듀서가 직접 입력한 정보이므로 기억에 다른 날짜가 있어도 이 날짜를 기준으로 삼으세요. "
            "질문을 받으면 답하고 평소에는 먼저 꺼내지 마세요."
        )
    return "\n".join(lines)


_TYPING = "프로듀서와 지금 문자로 대화하고 있습니다. 대화를 그만하고 싶으면 그렇게 말하세요. 전화를 끊는다는 말은 하지 마세요."
_IN_A_CALL = "프로듀서와 지금 통화하고 있습니다."
_APART = "지금은 서로 대화하고 있지 않습니다."
_TALKING: dict[Talking, str] = {"typing": _TYPING, "in_call": _IN_A_CALL, "apart": _APART}
_BIRTHDAY = (
    "오늘은 프로듀서의 생일입니다. 프로듀서의 말에 먼저 답한 뒤 알맞은 때에 당신다운 방식으로 한 번 축하해 주세요."
)
_BIRTHDAY_APART = "오늘은 프로듀서의 생일입니다. 오늘 아직 축하하지 않았다면 당신다운 방식으로 한 번 축하해 주세요."
_POSTING = "지금 피드에 게시물을 쓰고 있습니다. 프로듀서와 대화 중인 상황은 아닙니다."
_BIRTHDAY_POSTING = "프로듀서의 현지 날짜로 오늘은 프로듀서의 생일입니다. 원하면 이 게시물에서 생일을 축하해도 됩니다."
_REPLYING = "지금 당신의 피드 게시물에 달린 댓글을 보고 있습니다. 프로듀서와 대화 중인 상황은 아닙니다."
_BIRTHDAY_REPLYING = "프로듀서의 현지 날짜로 오늘은 프로듀서의 생일입니다."


def _how_long(gap: timedelta) -> str:
    """`gap` as she is told it: in minutes under an hour, in hours under two days, else days."""
    minutes = int(gap.total_seconds() // 60)
    if minutes < 1:
        return "1분 미만"
    if minutes < 60:
        return f"{minutes}분"
    if minutes < 48 * 60:
        return f"{minutes // 60}시간"
    return f"{gap.days}일"


def now_prompt(
    profile: ProducerProfile,
    now: datetime,
    timezone: str,
    talking: Talking,
    affinity_lines: Sequence[str] = (),
    last_contact: datetime | None = None,
) -> str:
    """The prompt section about now: the time where the user is, how they are `talking` with
    the character, when they were `last_contact` in touch, if ever, and how long ago, and
    whether it is their birthday; then `affinity_lines`, how the character feels toward them
    now (`affinity.affinity_prompt`)."""
    zone = ZoneInfo(timezone)
    local = now.astimezone(zone)
    lines = [
        "# 현재 상황",
        f"지금은 {local.year}년 {local.month}월 {local.day}일 "
        f"{_WEEKDAYS[local.weekday()]}요일 {local:%H:%M}입니다 (프로듀서의 시간대 {timezone}).",
        _TALKING[talking],
    ]
    if last_contact is not None:
        then = last_contact.astimezone(zone)
        year = f"{then.year}년 " if then.year != local.year else ""
        lines.append(
            f"프로듀서와 마지막으로 대화한 시각은 {year}{then.month}월 {then.day}일 {then:%H:%M}입니다. "
            f"그때부터 {_how_long(now - last_contact)} 지났습니다."
        )
    if profile.birthday and is_birthday(profile.birthday, local.date()):
        lines.append(_BIRTHDAY_APART if talking == "apart" else _BIRTHDAY)
    lines += affinity_lines
    return "\n".join(lines)


def posting_now_prompt(
    profile: ProducerProfile,
    now: datetime,
    timezone: str,
    affinity_lines: Sequence[str] = (),
    weather: Weather | None = None,
    replying: bool = False,
) -> str:
    """The prompt section about now as she posts a moment (GLOSSARY.md「朋友圈」), or is
    `replying` to the producer's comment on one: the time in Tokyo, where she lives and posts,
    never when they were last in touch; Tokyo's `weather`, if known; whether it is the
    producer's birthday, in their own `timezone`; then `affinity_lines`."""
    local = now.astimezone(_TOKYO)
    lines = [
        "# 현재 상황",
        f"지금은 {local.year}년 {local.month}월 {local.day}일 "
        f"{_WEEKDAYS[local.weekday()]}요일 {local:%H:%M}입니다 (도쿄 시간).",
        _REPLYING if replying else _POSTING,
    ]
    if weather is not None:
        lines.append(weather_line(weather))
    if profile.birthday and is_birthday(profile.birthday, local_date(now, timezone)):
        lines.append(_BIRTHDAY_REPLYING if replying else _BIRTHDAY_POSTING)
    lines += affinity_lines
    return "\n".join(lines)
